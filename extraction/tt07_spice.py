#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""What the first TT07 PUF's counters see of their rings, in SPICE. Every
ring as built, the gates that lead from it to its counter's shared input,
and the published SPEF on every net between."""

import argparse
import concurrent.futures as cf
import json
import os
import random
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cell_library as cl  # noqa: E402
import ring_topology as rt  # noqa: E402
import response_paths as rp  # noqa: E402
import timing_model as tm  # noqa: E402

TARGET = "tt_um_litneet64_ro_puf"
SUPPLY_HIGH = ("VPWR", "VPB")
ARCHIVE = os.path.join(HERE, "TT07_SPICE.json")
SCHEMA = "phaseA-tt07-spice/1"
STEP_NS = 0.002
ROOT_NS, BITS_NS = (8.0, 4.0), (6.0, 3.0)      # stop, start of the window
CORNERS = ("tt", "sf", "fs", "ss", "ff")
BIT_CORNERS = ("tt", "sf", "fs")
# Rings seen at every corner that settle the race one way at tt. The others
# get no call at tt, so the skewed corners cannot change anything for them.
SETTLED = ("K00/0", "K02/0", "K04/0", "K05/0", "K08/0")
CLOCKED = (("K15", 0, 0x07fd, 24, 7.17), ("K00", 0, 0x0ffd, 24, 8.02))
VDD, TEMP = 1.8, 25.0
SEEN, STUCK = 0.40, 0.65        # lowest level at the root, of the supply


def pdk_paths():
    root = os.environ.get("PDK_ROOT")
    if not root:
        raise SystemExit("set PDK_ROOT to the folder that holds sky130A")
    base = os.path.join(root, os.environ.get("PDK", "sky130A"))
    lib = os.path.join(base, "libs.tech", "ngspice", "sky130.lib.spice")
    cells = os.path.join(base, "libs.ref", "sky130_fd_sc_hd", "spice",
                         "sky130_fd_sc_hd.spice")
    for p in (lib, cells):
        if not os.path.exists(p):
            raise SystemExit("missing %s" % p)
    return lib, cells


def cell_ports(path):
    ports = {}
    with open(path) as fh:
        for line in fh:
            m = re.match(r"^\.subckt\s+(\S+)\s+(.*)$", line, re.I)
            if m:
                ports[m.group(1)] = m.group(2).split()
    return ports


class Design(object):
    """The target read once: netlist, rings, counters, SPEF, pin caps."""

    def __init__(self, target=TARGET):
        base = os.path.join(rp.SHUTTLE, target, target)
        self.library = cl.read_libraries()
        self.netlist = rt.read_netlist(base + ".v")
        self.spef = tm.read_spef(base + ".spef")
        self.cells, wrong = tm.load_timing()
        if wrong:
            raise SystemExit("timing views differ: %s" % wrong[:3])
        self.graph, self.loops = rt.recover(self.netlist, self.library)
        self.timer = tm.Timer(self.netlist, self.spef, self.cells)
        self.ev = rp.Evaluator(self.netlist, self.library, self.graph,
                               self.loops)
        self.res = rp.analyse(self.netlist, self.library,
                              random.Random(rp.SEED))
        self.flop = dict((f[0], f) for f in self.ev.flops)
        self.inst = dict((i, (m, p)) for m, i, p in self.netlist.instances)

    def bits(self, counter):
        """The counter's flops from bit 0 up, by the author's bit index."""
        def index(m):
            name = tm.norm(self.ev.q_net(self.flop[m]))
            return int(re.search(r"\[(\d+)\]$", name).group(1))
        return sorted(counter["members"], key=index)

    def moving(self, counter, value, state=0xffff):
        """Nets that follow the ring under this select value and counter
        state, and the logic values with the ring low and high."""
        ring = counter["rings_by_value"][value]
        cut = self.ev.cuts[ring]
        c = sum(((value >> i) & 1) << b
                for i, b in enumerate(counter["select_bits"]))
        leaves = rp.ports(c, 1)
        leaves.update((x, 0) for x in self.ev.cuts)
        order = self.bits(counter)
        own = dict((self.ev.q_net(self.flop[m]), (state >> i) & 1)
                   for i, m in enumerate(order))
        leaves.update((q, own.get(q, 0)) for q in self.ev.q if q)
        targets = [self.flop[m][2]["D"] for m in order]
        low, high = {}, {}
        leaves[cut] = 0
        self.ev.run(leaves, 1, targets, low)
        leaves[cut] = 1
        self.ev.run(leaves, 1, targets, high)
        moved = set(n for n in high if n in low and low[n] != high[n])
        return ring, cut, moved, low, high, targets

    def cone(self, net, cut, moved):
        """Moving nets a net depends on, the ring's exit included."""
        seen, stack = set(), [net]
        while stack:
            n = stack.pop()
            if n in seen:
                continue
            seen.add(n)
            if n == cut:
                continue
            d = self.ev.driver.get(n)
            if d is None:
                continue
            if d[0] == "=":
                stack.append(d[1])
                continue
            stack.extend(d[1][p] for p in d[3].inputs if d[1][p] in moved)
        return seen

    def after(self, root, targets, sources=()):
        """Every net between the root and the D pins that has the root, or
        one of the sources, anywhere behind it, moving or not, so a gate
        that should hold still is in the deck too and can glitch if it
        wants to."""
        memo = dict((n, True) for n in [root] + list(sources))

        def behind(net):
            if net in memo:
                return memo[net]
            memo[net] = False
            d = self.ev.driver.get(net)
            if d is None:
                return False
            ins = [d[1]] if d[0] == "=" else [d[1][p] for p in d[3].inputs]
            memo[net] = any([behind(n) for n in ins])
            return memo[net]

        for t in targets:
            behind(t)
        return set(n for n, y in memo.items() if y)

    def shared(self, counter, value):
        """The nets every bit's D goes through, ring exit first, root last."""
        ring, cut, moved, low, high, targets = self.moving(counter, value)
        cones = [self.cone(t, cut, moved) for t in targets]
        nets = set.intersection(*cones)
        order = sorted(nets, key=lambda n: len(self.cone(n, cut, moved)))
        return ring, cut, order, low, high, moved, targets


class Deck(object):
    def __init__(self, design, ports):
        self.d, self.ports = design, ports
        self.lines, self.ids, self.placed = [], {}, set()
        self.count = 0

    def node(self, name):
        name = tm.norm(name)
        if name not in self.ids:
            self.ids[name] = "n%d" % len(self.ids)
        return self.ids[name]

    def cell(self, iname, moving, static):
        """One instance. Pins on a moving net get their own SPEF node, the
        rest are tied to the value in static, or to EN for the enable."""
        if iname in self.placed:
            return
        self.placed.add(iname)
        master, pins = self.d.inst[iname]
        cell = self.d.library.get(master)
        terms = []
        for port in self.ports[master]:
            if port in SUPPLY_HIGH:
                terms.append("VPWR")
            elif port in rp.LOW_SUPPLIES:
                terms.append("0")
            elif port in cell.outputs or pins[port] in moving:
                terms.append(self.node(tm.norm(iname) + ":" + port))
            else:
                terms.append(static(iname, port, pins[port]))
        self.lines.append("X%d %s %s" % (self.count, " ".join(terms), master))
        self.count += 1

    def net(self, name):
        """A net's SPEF as an RC tree, coupling caps to ground. A sink whose
        cell is not in the deck is its pin capacitance."""
        net = self.d.spef[tm.norm(name)]
        drv = [n for n, way, _ in net.conns if way == "O"][0]
        near = {drv}
        grown = True
        while grown:
            grown = False
            for a, b, _ in net.res:
                if (a in near) != (b in near):
                    near.update((a, b))
                    grown = True
        for a, b, r in net.res:
            self.lines.append("R%d %s %s %.6g" % (
                self.count, self.node(a), self.node(b), max(r, 0.01)))
            self.count += 1
        for n, c in sorted(net.cap.items()):
            if c > 0:
                self.lines.append("C%d %s 0 %.6gp" % (
                    self.count, self.node(n), c))
                self.count += 1
        for n, way, _ in net.conns:
            if way != "I":
                continue
            if n not in near:
                self.lines.append("R%d %s %s 0.01" % (
                    self.count, self.node(drv), self.node(n)))
                self.count += 1
            inst = n.partition(":")[0]
            if inst not in set(tm.norm(i) for i in self.placed):
                self.lines.append("C%d %s 0 %.6gp" % (
                    self.count, self.node(n), self.d.timer.pin_cap(n)))
                self.count += 1
        return self.node(drv)


def build(design, ports, counter, value, state=None):
    """Deck body and the nodes to watch for one counter and select value.
    With a state, the counter's own logic is in the deck as well and every D
    pin is watched, bit 0 first."""
    ring, cut, order, low, high, moved, targets = design.shared(counter,
                                                                value)
    loop = design.loops[ring]
    deck = Deck(design, ports)
    root = order[-1]
    nets = set(order) | set(loop["members"])
    if state is not None:
        _, _, _, low, high, _ = design.moving(counter, value, state)
        nets |= design.after(root, targets)
    moving = set(nets)

    def static(iname, port, net):
        if iname in loop["cells"]:
            return "EN"
        return "VPWR" if low[net] else "0"

    for iname in loop["cells"]:
        deck.cell(iname, moving, static)
    for n in sorted(nets - set(loop["members"])):
        d = design.ev.driver[n]
        deck.cell(d[4], moving, static)
    probes = {}
    for n in sorted(nets):
        probes[n] = deck.net(n)
    watch = [("ring", probes[cut]), ("root", probes[root])]
    if state is not None:
        for i, m in enumerate(design.bits(counter)):
            watch.append(("D%02d" % i, deck.node(tm.norm(m) + ":D")))
    return deck.lines, watch, ring


def pack(design, ports, items):
    """Several paths side by side in one deck. They share nothing but the
    supply, it only saves loading the models once each. An item is a counter
    and a select value, and a counter state if its own logic is wanted."""
    lines, watch = [], []
    for j, item in enumerate(items):
        counter, value = item[:2]
        body, probes, _ = build(design, ports, *item)
        for line in body:
            toks = line.split()
            lines.append(" ".join(
                [toks[0] + "_%d" % j]
                + [t + "_%d" % j if re.match(r"^n\d+$", t) else t
                   for t in toks[1:]]))
        tag = "%s/%d/" % (counter["id"], value) if len(item) == 2 \
            else "%d/" % j
        watch.extend((tag + name, node + "_%d" % j) for name, node in probes)
    return lines, watch


def write_deck(path, lines, watch, corner, vdd, temp, out, stop):
    lib, cells = pdk_paths()
    text = ["* %s, generated by tt07_spice.py" % TARGET,
            ".lib \"%s\" %s" % (lib, corner), ".include \"%s\"" % cells,
            ".temp %g" % temp, "Vdd VPWR 0 %g" % vdd,
            "Ven EN 0 PWL(0 0 0.3n 0 0.35n %g)" % vdd] + lines + [
            ".save " + " ".join("v(%s)" % n for _, n in watch),
            ".tran %gn %gn" % (STEP_NS, stop), ".control", "run",
            "linearize " + " ".join("v(%s)" % n for _, n in watch),
            "set wr_singlescale", "set numdgt=5",
            "wrdata %s %s" % (out, " ".join("v(%s)" % n for _, n in watch)),
            "quit", ".endc", ".end", ""]
    with open(path, "w") as fh:
        fh.write("\n".join(text))


def crossings(t, v, level):
    out = []
    for i in range(1, len(v)):
        a, b = v[i - 1] - level, v[i] - level
        if a < 0 <= b:
            out.append((t[i - 1] + (t[i] - t[i - 1]) * a / (a - b), 1))
        elif a >= 0 > b:
            out.append((t[i - 1] + (t[i] - t[i - 1]) * a / (a - b), 0))
    return out


def shape(t, v, vdd, start):
    """Lowest and highest level, and high time and period at half supply
    over whole periods after start."""
    i0 = next(i for i, x in enumerate(t) if x >= start)
    t, v = t[i0:], v[i0:]
    out = {"min": round(min(v) / vdd, 4), "max": round(max(v) / vdd, 4)}
    cr = crossings(t, v, vdd / 2.0)
    ups = [x for x, d in cr if d]
    if len(ups) >= 3:
        period = (ups[-1] - ups[0]) / (len(ups) - 1)
        highs = 0.0
        for x, d in cr:
            if not d and ups[0] < x < ups[-1]:
                up = max(u for u in ups if u < x)
                highs += x - up
        out["period_ns"] = round(period, 5)
        out["high_ns"] = round(highs / (len(ups) - 1), 5)
        out["first_up_ns"] = round(ups[0], 5)
    return out


def simulate(lines, watch, corner="tt", vdd=VDD, temp=TEMP, span=ROOT_NS):
    with tempfile.TemporaryDirectory() as tmp:
        deck = os.path.join(tmp, "d.spice")
        out = os.path.join(tmp, "out.txt")
        with open(os.path.join(tmp, ".spiceinit"), "w") as fh:
            fh.write("set ngbehavior=hsa\nset ng_nomodcheck\n"
                     "set num_threads=1\n")
        write_deck(deck, lines, watch, corner, vdd, temp, out, span[0])
        r = subprocess.run(["ngspice", "-b", deck], cwd=tmp, text=True,
                           capture_output=True)
        if not os.path.exists(out):
            raise RuntimeError((r.stdout + r.stderr)[-800:])
        cols = []
        with open(out) as fh:
            for line in fh:
                cols.append([float(x) for x in line.split()])
    t = [c[0] * 1e9 for c in cols]
    got = {}
    for i, (name, _) in enumerate(watch):
        got[name] = shape(t, [c[i + 1] for c in cols], vdd, span[1])
    return got, t, cols


def one_period(t, ring, sig, vdd, start):
    """A signal's edges over the last whole ring period, timed from the
    ring's own rising edge, or its level if it does not cross."""
    half = vdd / 2.0
    ups = [x for x, d in crossings(t, ring, half) if d and x >= start]
    a, b = ups[-2], ups[-1]
    edges = [(x - a, d) for x, d in crossings(t, sig, half) if a <= x < b]
    inside = [v for x, v in zip(t, sig) if a <= x < b]
    return {"edges": [[round(x, 5), d] for x, d in edges],
            "level": int(sum(inside) / len(inside) > half),
            "low": round(min(inside) / vdd, 4),
            "high": round(max(inside) / vdd, 4)}, b - a


def bit_states(design, ports, counter, value, corner="tt", hold=(),
               jobs=2):
    """What every bit's flop is offered. All ones: each bit should drop when
    the ring is high. Then bit i at 0 over ones: it should rise. The hold
    states are ones where the listed bits must not move at all."""
    states = [0xffff] + [(1 << i) - 1 for i in range(16)] + list(hold)

    def go(part):
        lines, watch = pack(design, ports,
                            [(counter, value, s) for s in part])
        _, t, cols = simulate(lines, watch, corner, span=BITS_NS)
        names = [n for n, _ in watch]
        done = []
        for j in range(len(part)):
            ring = [c[1 + names.index("%d/ring" % j)] for c in cols]
            out = {}
            for i in range(16):
                sig = [c[1 + names.index("%d/D%02d" % (j, i))] for c in cols]
                out[i], period = one_period(t, ring, sig, VDD, BITS_NS[1])
            done.append((out, period))
        return done

    size = 5
    parts = [states[i:i + size] for i in range(0, len(states), size)]
    with cf.ThreadPoolExecutor(jobs) as ex:
        got = [x for part in ex.map(go, parts) for x in part]
    row = {"period_ns": round(got[0][1], 5),
           "ones": [got[0][0][i] for i in range(16)],
           "zero": [got[1 + i][0][i] for i in range(16)], "held": []}
    for state, (bits, _) in zip(hold, got[17:]):
        ones = 0
        while (state >> ones) & 1:
            ones += 1
        for i in range(ones + 1, 16):
            q = (state >> i) & 1
            row["held"].append({"state": state, "bit": i, "q": q,
                                "low": bits[i]["low"],
                                "high": bits[i]["high"],
                                "ok": not bits[i]["edges"]
                                and bits[i]["level"] == q})
    return row


def root_sweep(design, ports, corner, jobs=2):
    """Every ring as its counter's shared input sees it, at one corner."""
    counters = design.res["counters"]
    parts = [[(k, v) for v in range(a, a + 8)]
             for k in counters for a in (0, 8)]

    def go(part):
        return simulate(*pack(design, ports, part), corner=corner)[0]

    out = {}
    with cf.ThreadPoolExecutor(jobs) as ex:
        for got in ex.map(go, parts):
            out.update(got)
    return dict(("%s/%d" % (k["id"], v), {
        "ring_ns": out["%s/%d/ring" % (k["id"], v)]["period_ns"],
        "ring_high_ns": out["%s/%d/ring" % (k["id"], v)]["high_ns"],
        "low": out["%s/%d/root" % (k["id"], v)]["min"],
        "high_ns": out["%s/%d/root" % (k["id"], v)].get("high_ns")})
        for k in counters for v in range(16))


def aperture(ports, corner="tt", slew_d=0.05, slew_ck=0.05):
    """How long before the clock a D edge still gets in, rising and
    falling: a dfxtp_1 per step of 5 ps, the old value loaded first."""
    lib, cells = pdk_paths()
    offs = [-0.2 + 0.005 * i for i in range(56)]
    lines, names = [], []
    for edge in (1, 0):
        for j, off in enumerate(offs):
            n = "%s%d" % ("r" if edge else "f", j)
            a, b = (0, VDD) if edge else (VDD, 0)
            t = 6.0 + off
            lines.append("V%s d%s 0 PWL(0 %g %.5fn %g %.5fn %g)" % (
                n, n, a, t - slew_d / 2, a, t + slew_d / 2, b))
            term = {"CLK": "ck", "D": "d" + n, "Q": "q" + n, "VPWR": "VPWR",
                    "VPB": "VPWR", "VGND": "0", "VNB": "0"}
            lines.append("X%s %s sky130_fd_sc_hd__dfxtp_1" % (
                n, " ".join(term[p] for p in
                            ports["sky130_fd_sc_hd__dfxtp_1"])))
            lines.append("C%s q%s 0 5f" % (n, n))
            names.append(n)
    h = slew_ck / 2
    lines.append("Vc ck 0 PWL(0 0 %.4fn 0 %.4fn %g 4n %g 4.1n 0 %.4fn 0 "
                 "%.4fn %g)" % (2 - h, 2 + h, VDD, VDD, 6 - h, 6 + h, VDD))
    _, _, cols = simulate(lines, [(n, "q" + n) for n in names], corner,
                          span=(8.0, 7.9))
    last = dict(zip(names, cols[-1][1:]))
    out = {}
    for edge, key in ((1, "rise_ns"), (0, "fall_ns")):
        got = [int(last["%s%d" % ("r" if edge else "f", j)] > VDD / 2)
               == edge for j in range(len(offs))]
        n = got.index(False)
        if any(got[n:]):
            raise ValueError("the flop's capture is not one clean step")
        out[key] = round(-(offs[n] - 0.0025), 4)
    return out


def clocked(design, ports, counter, value, start, clocks, period, skew):
    """The whole counter with its sixteen real flops, run for a few clocks.
    The first edge loads start. Returns, for every edge after it, the state
    before, the ring's phase at the edge and the state after."""
    ring, cut, order, low, high, _, targets = design.shared(counter, value)
    loop, flops = design.loops[ring], design.bits(counter)
    q_nets = [design.ev.q_net(design.flop[m]) for m in flops]
    deck = Deck(design, ports)
    logic = design.after(order[-1], targets, q_nets) - set(q_nets)
    moving = set(order) | set(loop["members"]) | logic | set(q_nets)

    def static(iname, port, net):
        if iname in loop["cells"]:
            return "EN"
        return "VPWR" if low[net] else "0"

    for iname in loop["cells"]:
        deck.cell(iname, moving, static)
    for n in sorted((set(order) | logic) - set(loop["members"])):
        deck.cell(design.ev.driver[n][4], moving, static)
    first, half = 3.0, VDD / 2.0
    for i, m in enumerate(flops):
        d_pin = deck.node(tm.norm(m) + ":D")
        master = design.inst[m][0]
        term = {"CLK": "ck%d" % i, "D": "d%d" % i,
                "Q": deck.node(tm.norm(m) + ":Q"), "VPWR": "VPWR",
                "VPB": "VPWR", "VGND": "0", "VNB": "0"}
        deck.lines += [
            "Xf%d %s %s" % (i, " ".join(term[p] for p in ports[master]),
                            master),
            "Bd%d d%d 0 V = time < %gn ? %g : v(%s)" % (
                i, i, first + 1.0, VDD if (start >> i) & 1 else 0.0, d_pin),
            "Vk%d ck%d 0 PULSE(0 %g %.5fn 0.05n 0.05n %gn %gn)" % (
                i, i, VDD, first - 0.025 + skew[i], period / 2, period)]
    # the flops are not in deck.placed, so their D pins stay as loads
    for n in sorted(moving):
        deck.net(n)
    watch = [("ring", deck.node([
        c for c, way, _ in design.spef[tm.norm(cut)].conns if way == "O"][0]
    ))] + [("Q%02d" % i, deck.node(tm.norm(m) + ":Q"))
           for i, m in enumerate(flops)]
    stop = first + period * (clocks + 1) + 0.2
    _, t, cols = simulate(deck.lines, watch, span=(stop, 1.0))
    ups = [x for x, d in crossings(t, [c[1] for c in cols], half) if d]

    def state(at):
        i = min(range(len(t)), key=lambda j: abs(t[j] - at))
        return sum((cols[i][2 + b] > half) << b for b in range(16))

    steps = []
    for k in range(1, clocks + 1):
        edge = first + k * period
        last = max(u for u in ups if u <= edge)
        steps.append([state(edge - 0.1), round(edge - last, 4),
                      state(edge + period - 0.1)])
    return {"value": value, "start": start, "clock_ns": period,
            "ring_ns": round((ups[-1] - ups[0]) / (len(ups) - 1), 5),
            "steps": steps}


def seen_at(roots, corner):
    """The rings to follow down to the bits: all that are seen at tt, and
    the settled ones at the skewed corners."""
    if corner == "tt":
        return sorted(k for k, r in roots["tt"].items() if r["low"] < SEEN)
    return sorted(k for k in SETTLED
                  if all(r[k]["low"] < SEEN for r in roots.values()))


def hold_states(kid, value):
    rng = random.Random("%s/%d" % (kid, value))
    return [rng.getrandbits(16) for _ in range(3)]


def run(json_out, cache=None, jobs=2):
    ports = cell_ports(pdk_paths()[1])
    design = Design()
    counters = dict((k["id"], k) for k in design.res["counters"])

    def cached(name, work):
        path = os.path.join(cache, name + ".json") if cache else None
        if path and os.path.exists(path):
            with open(path) as fh:
                return json.load(fh)
        got = work()
        if path:
            with open(path, "w") as fh:
                json.dump(got, fh)
        return got

    roots = dict((c, cached("root_" + c, lambda c=c: root_sweep(
        design, ports, c, jobs))) for c in CORNERS)
    bits = dict((c, {}) for c in BIT_CORNERS)
    for corner in BIT_CORNERS:
        for key in seen_at(roots, corner):
            kid, v = key.split("/")
            bits[corner][key] = cached(
                "bits_%s_%s_%s" % (corner, kid, v),
                lambda: bit_states(
                    design, ports, counters[kid], int(v), corner,
                    hold=hold_states(kid, int(v)) if corner == "tt" else (),
                    jobs=jobs))
    from race_model import TIMING, skews
    with open(TIMING) as fh:
        timing = json.load(fh)
    clk = dict((kid, cached("clocked_" + kid, lambda: clocked(
        design, ports, counters[kid], v, start, n, period,
        skews(timing, kid)))) for kid, v, start, n, period in CLOCKED)
    ap = cached("aperture", lambda: dict(
        ("%s, D %g, clk %g" % (c, a, b), aperture(ports, c, a, b))
        for c, a, b in (("tt", 0.05, 0.05), ("tt", 0.1, 0.05),
                        ("tt", 0.05, 0.1), ("tt", 0.1, 0.1),
                        ("ss", 0.05, 0.05), ("ff", 0.05, 0.05),
                        ("sf", 0.05, 0.05), ("fs", 0.05, 0.05))))
    ver = subprocess.run(["ngspice", "--version"], capture_output=True,
                         text=True).stdout
    doc = {"schema": SCHEMA, "target": TARGET, "vdd": VDD, "temp_c": TEMP,
           "ngspice": re.search(r"ngspice-(\S+)", ver).group(1),
           "pdk_sha256": dict((os.path.basename(p), tm.hashlib.sha256(
               open(p, "rb").read()).hexdigest()) for p in pdk_paths()),
           "root": roots, "bits": bits, "aperture": ap, "clocked": clk,
           "labels": dict((k["id"], rp.common_parent(
               [design.ev.q_net(design.flop[m]) for m in k["members"]]))
               for k in design.res["counters"]),
           "races": dict((r["pin"], r["counters"])
                         for r in design.res["responses"])}
    if json_out:
        with open(json_out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
            fh.write("\n")
    return report(doc)


def tally(doc):
    """How many of the 256 rings are seen, in between and stuck, by corner,
    and at every corner."""
    out = {}
    for c, r in doc["root"].items():
        lows = [x["low"] for x in r.values()]
        out[c] = [sum(x < SEEN for x in lows),
                  sum(SEEN <= x < STUCK for x in lows),
                  sum(x >= STUCK for x in lows)]
    keys = list(doc["root"]["tt"])
    out["all"] = [
        sum(all(r[k]["low"] < SEEN for r in doc["root"].values())
            for k in keys), None,
        sum(all(r[k]["low"] >= STUCK for r in doc["root"].values())
            for k in keys)]
    return out


def checks(doc):
    rep = rt.Report("tt07 spice")
    keys = ["K%02d/%d" % (k, v) for k in range(16) for v in range(16)]
    rep.check("S01 five corners, 16 counters by 16 select values each",
              sorted(doc["root"]) == sorted(CORNERS)
              and all(sorted(r) == sorted(keys)
                      for r in doc["root"].values()),
              ", ".join(sorted(doc["root"])))
    duty = [r["ring_high_ns"] / r["ring_ns"] for c in doc["root"].values()
            for r in c.values()]
    rep.check("S02 every ring runs, near half high at its own exit",
              0.4 < min(duty) and max(duty) < 0.6,
              "%.3f to %.3f" % (min(duty), max(duty)))
    want = dict((c, seen_at(doc["root"], c)) for c in BIT_CORNERS)
    rep.check("S03 the seen rings were followed down to the bits",
              all(want[c] == sorted(doc["bits"][c]) for c in BIT_CORNERS),
              ", ".join("%s %d" % (c, len(want[c])) for c in BIT_CORNERS))
    held = [h for b in doc["bits"]["tt"].values() for h in b["held"]]
    bad = [h for h in held if not h["ok"]]
    rep.check("S04 a bit whose lower bits are not all 1 never moves",
              held and not bad, "%d cases, %d moved" % (len(held), len(bad)))
    ap = doc["aperture"]
    rep.check("S05 the flop takes a falling D later than a rising one",
              len(ap) == 8 and all(a["fall_ns"] > a["rise_ns"] > 0
                                   for a in ap.values()),
              "%d cases" % len(ap))
    from race_model import TIMING, replay, skews
    with open(TIMING) as fh:
        timing = json.load(fh)
    same = total = 0
    off = []
    for kid, c in sorted(doc["clocked"].items()):
        s, n, o = replay(doc["bits"]["tt"]["%s/%d" % (kid, c["value"])],
                         skews(timing, kid), ap, c)
        same, total, off = same + s, total + n, off + o
    rep.check("S06 the race model steps like whole counters run in SPICE "
              "with their flops, misses only at an edge",
              total == 48 and same >= 40
              and all(x is not None and x < 0.015 for x in off),
              "%d of %d, misses %s ns from an edge" % (same, total, off))
    return rep


def report(doc):
    rep = checks(doc)
    for name, ok, detail in rep.checks:
        print("  %-4s %s  %s" % ("ok" if ok else "FAIL", name[:62],
                                 detail[:44]))
    print("  corner  seen  between  stuck, of 256")
    for c, (a, b, s) in tally(doc).items():
        print("  %-6s %5d %8s %6d" % (c, a, "" if b is None else b, s))
    return 1 if rep.failures else 0


def selftest():
    """The parts that need no simulator."""
    ok = True

    def say(cond, what):
        print("  %-5s %s" % ("ok" if cond else "FAIL", what))
        return bool(cond)

    n = 4000
    t = [i * 0.002 for i in range(n)]
    wave = [1.8 if (x % 1.0) < 0.6 else 0.0 for x in t]
    got = shape(t, wave, 1.8, 2.0)
    ok &= say(abs(got["period_ns"] - 1.0) < 0.003
              and abs(got["high_ns"] - 0.6) < 0.003,
              "a square wave, 1 ns and 60 percent high, reads as that")
    got = shape(t, [1.8 - 0.3 * (x % 1.0) for x in t], 1.8, 2.0)
    ok &= say("period_ns" not in got and got["min"] > 0.8,
              "a ripple that never reaches half supply has no period")
    late = [1.8 if ((x - 0.25) % 1.0) < 0.5 else 0.0 for x in t]
    one, p = one_period(t, wave, late, 1.8, 2.0)
    ok &= say(abs(p - 1.0) < 0.003 and [d for _, d in one["edges"]]
              == [1, 0] and abs(one["edges"][0][0] - 0.25) < 0.003,
              "edges are timed from the ring's own rising edge")
    print("\n  %s" % ("all good" if ok else "SELFTEST FAILED"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json")
    ap.add_argument("--cache", help="keep finished sweeps in this folder")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--verify-archive", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.verify_archive:
        with open(ARCHIVE) as fh:
            return report(json.load(fh))
    return run(a.json, a.cache, a.jobs)


if __name__ == "__main__":
    sys.exit(main())
