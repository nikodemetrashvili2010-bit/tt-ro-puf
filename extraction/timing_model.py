#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""A small timing model: the published sky130 timing tables on a shuttle's
published SPEF. Cell delays from the tables, wire delays by Elmore."""

import hashlib
import json
import math
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
TIMING_DIR = os.path.join(HERE, "inputs", "sky130_fd_sc_hd_timing")
TIMING_SOURCES = os.path.join(HERE, "library_timing.json")
CORNER = "tt_025C_1v80"
LN9 = math.log(9.0)
RISE, FALL = "rise", "fall"


def norm(name):
    """One spelling for a name from the netlist or the SPEF."""
    return name.replace("\\", "").strip()


def flip(t):
    return FALL if t == RISE else RISE


def _row(r):
    if isinstance(r, str):
        return [float(x) for x in r.replace('"', "").split(",")]
    return [float(x) for x in r]


class Table(object):
    def __init__(self, d):
        self.i1 = [float(x) for x in d["index_1"]]
        self.i2 = [float(x) for x in d.get("index_2", [])] or None
        vals = d["values"]
        if self.i2 is None:
            self.v = [_row(vals)[0] if len(vals) == 1 else float(vals[0])
                      for _ in [0]]
            self.v = _row(vals) if not isinstance(vals[0], (list, str)) \
                else _row(vals[0])
        else:
            self.v = [_row(r) for r in vals]

    @staticmethod
    def _seg(axis, x):
        if len(axis) == 1:
            return 0, 0, 0.0
        j = 0
        while j < len(axis) - 2 and x > axis[j + 1]:
            j += 1
        span = axis[j + 1] - axis[j]
        return j, j + 1, (x - axis[j]) / span if span else 0.0

    def __call__(self, x, y=None):
        a, b, fx = self._seg(self.i1, x)
        if self.i2 is None:
            return self.v[a] + (self.v[b] - self.v[a]) * fx
        c, d, fy = self._seg(self.i2, y)
        v00, v01 = self.v[a][c], self.v[a][d]
        v10, v11 = self.v[b][c], self.v[b][d]
        lo = v00 + (v01 - v00) * fy
        hi = v10 + (v11 - v10) * fy
        return lo + (hi - lo) * fx


class CellTiming(object):
    def __init__(self, name, doc):
        self.name = name
        self.caps, self.arcs, self.checks = {}, {}, {}
        for key, pd in doc.items():
            if not key.startswith("pin,"):
                continue
            pin = key.split(",", 1)[1]
            if "capacitance" in pd:
                self.caps[pin] = float(pd["capacitance"])
            entries = pd.get("timing", [])
            if isinstance(entries, dict):
                entries = [entries]
            for t in entries:
                tables = dict((k.split(",")[0], Table(v))
                              for k, v in t.items()
                              if "," in k and isinstance(v, dict)
                              and "values" in v)
                kind = t.get("timing_type", "combinational")
                rel = t.get("related_pin")
                if kind in ("setup_rising", "hold_rising"):
                    self.checks[(pin, kind)] = tables
                else:
                    self.arcs.setdefault((rel, pin), []).append(
                        (t.get("timing_sense"), tables))

    def delay(self, rel, pin, out, slew, load):
        """Worst arc from rel to pin for an output edge, as (delay, slew)."""
        best = None
        for _, tables in self.arcs.get((rel, pin), []):
            dt = tables.get("cell_" + out)
            st = tables.get(out + "_transition")
            if dt is None or st is None:
                continue
            got = (dt(slew, load), st(slew, load))
            if best is None or got[0] > best[0]:
                best = got
        return best

    def sense(self, rel, pin):
        s = set(x for x, _ in self.arcs.get((rel, pin), []))
        return s.pop() if len(s) == 1 else None


def load_timing(directory=TIMING_DIR, sources=TIMING_SOURCES):
    """Every declared timing view, after checking it is the declared bytes."""
    with open(sources) as fh:
        declared = json.load(fh)
    cells, wrong = {}, []
    for f in declared["files"]:
        path = os.path.join(directory, f["local"])
        with open(path, "rb") as fh:
            blob = fh.read()
        if hashlib.sha256(blob).hexdigest() != f["sha256"]:
            wrong.append(f["local"])
            continue
        m = re.match(r"^(sky130_fd_sc_hd__\w+?)__%s\.lib\.json$" % CORNER,
                     f["local"])
        if m:
            cells[m.group(1)] = CellTiming(m.group(1), json.loads(blob))
    return cells, wrong


class Net(object):
    def __init__(self, name, total):
        self.name, self.total = name, total
        self.cap, self.res, self.conns = {}, [], []


def read_spef(path):
    """Every net's capacitance, resistors and pins, names resolved."""
    nets, name_map, units = {}, {}, {"c": 1.0, "r": 1.0}
    cur, section = None, None

    def res(tok):
        if tok.startswith("*"):
            head, _, pin = tok[1:].partition(":")
            base = name_map.get(head, head)
            return norm(base + (":" + pin if pin else ""))
        return norm(tok)

    with open(path) as fh:
        for raw in fh:
            line = raw.strip()
            if not line:
                continue
            if line.startswith("*C_UNIT"):
                v, u = line.split()[1:3]
                units["c"] = float(v) * {"PF": 1.0, "FF": 1e-3}[u.upper()]
                continue
            if line.startswith("*R_UNIT"):
                v, u = line.split()[1:3]
                units["r"] = float(v) * {"OHM": 1.0, "KOHM": 1e3}[u.upper()]
                continue
            if line == "*NAME_MAP":
                section = "map"
                continue
            if line.startswith("*D_NET"):
                _, tok, total = line.split()[:3]
                cur = Net(res(tok), float(total) * units["c"])
                nets[cur.name] = cur
                section = None
                continue
            if line in ("*CONN", "*CAP", "*RES"):
                section = line[1:].lower()
                continue
            if line == "*END":
                cur, section = None, None
                continue
            if section == "map":
                key, _, val = line.partition(" ")
                if key.startswith("*"):
                    name_map[key[1:]] = val.strip()
                    continue
                section = None
            if cur is None:
                continue
            parts = line.split()
            if section == "conn" and parts[0] in ("*P", "*I"):
                cur.conns.append((res(parts[1]), parts[2],
                                  parts[4] if len(parts) > 4 and
                                  parts[3] == "*D" else None))
            elif section == "cap":
                if len(parts) == 3:
                    n = res(parts[1])
                    cur.cap[n] = cur.cap.get(n, 0.0) + float(parts[2]) \
                        * units["c"]
                elif len(parts) == 4:
                    a, b = res(parts[1]), res(parts[2])
                    c = float(parts[3]) * units["c"]
                    for n in (a, b):
                        if n.split(":")[0] == cur.name or n in cur.cap \
                                or any(n == x[0] for x in cur.conns):
                            cur.cap[n] = cur.cap.get(n, 0.0) + c
            elif section == "res" and len(parts) >= 4:
                cur.res.append((res(parts[1]), res(parts[2]),
                                float(parts[3]) * units["r"]))
    return nets


class Wires(object):
    """Load and Elmore delay of one net, from its driver to each pin."""

    def __init__(self, net, pin_cap):
        self.net = net
        adj = {}
        for a, b, r in net.res:
            adj.setdefault(a, []).append((b, r))
            adj.setdefault(b, []).append((a, r))
        self.pin_cap = pin_cap
        driver = [n for n, d, _ in net.conns if d == "O"] or \
                 [n for n, d, _ in net.conns if ":" not in n]
        self.root = driver[0] if driver else None
        self.load = net.total + sum(pin_cap(n) for n, d, _ in net.conns
                                    if d == "I" and ":" in n)
        self.elmore = {}
        if self.root is None:
            return
        parent, order, seen = {self.root: (None, 0.0)}, [self.root], \
            {self.root}
        i = 0
        while i < len(order):
            n = order[i]
            i += 1
            for m, r in adj.get(n, []):
                if m not in seen:
                    seen.add(m)
                    parent[m] = (n, r)
                    order.append(m)
        down = dict((n, net.cap.get(n, 0.0) + pin_cap(n)) for n in order)
        for n in reversed(order):
            p = parent[n][0]
            if p is not None:
                down[p] += down[n]
        for n in order:
            p, r = parent[n]
            self.elmore[n] = 0.0 if p is None else \
                self.elmore[p] + r * down[n] * 1e-3

    def to(self, node):
        return self.elmore.get(node, 0.0)


def degrade(slew, elmore):
    return math.sqrt(slew * slew + (LN9 * elmore) ** 2)


class Timer(object):
    """Cells from the tables, nets from the SPEF, instance pins by name."""

    def __init__(self, netlist, spef_nets, cells):
        self.cells = cells
        self.master = {}
        self.pins = {}
        for master, iname, pins in netlist.instances:
            n = norm(iname)
            self.master[n] = re.sub(r"(_\d+)$", r"\1", master)
            self.pins[n] = dict((p, norm(v)) for p, v in pins.items())
        self.nets = spef_nets
        self._wires = {}

    def cell(self, inst):
        return self.cells.get(self.master.get(inst))

    def pin_cap(self, node):
        inst, _, pin = node.partition(":")
        c = self.cell(inst)
        return c.caps.get(pin, 0.0) if c else 0.0

    def wires(self, net):
        net = norm(net)
        if net not in self._wires:
            spef = self.nets.get(net)
            self._wires[net] = Wires(spef, self.pin_cap) if spef else None
        return self._wires[net]

    def stage(self, inst, rel, pin, out, slew_in, sink=None):
        """One cell and the wire after it: (delay to the sink, slew there)."""
        c = self.cell(inst)
        w = self.wires(self.pins[inst][pin])
        load = w.load if w else 0.0
        got = c.delay(rel, pin, out, slew_in, load)
        if got is None:
            raise KeyError("%s %s->%s %s" % (self.master[inst], rel, pin, out))
        d, s = got
        e = w.to(sink) if (w and sink) else 0.0
        return d + e, degrade(s, e)


def loop_stages(loop, graph, cut, timer):
    """The ring in order from the cut net: (inst, in_pin, out_pin, sink)."""
    members = loop["members"]
    order, net = [], cut
    for _ in range(len(members)):
        edge = [e for e in graph.succ[net] if e[0] in members]
        if len(edge) != 1:
            raise ValueError("ring at %s is not a simple loop" % cut)
        target, _, owner = edge[0]
        inst = norm(owner)
        pins = timer.pins[inst]
        cell = timer.cell(inst)
        ins = [p for p, v in pins.items() if v == norm(net)
               and any(k[0] == p for k in cell.arcs)]
        outs = [p for p, v in pins.items() if v == norm(target)]
        order.append([inst, ins[0], outs[0], None])
        net = target
    for i, st in enumerate(order):
        nxt = order[(i + 1) % len(order)]
        st[3] = nxt[0] + ":" + nxt[1]
    return order


def ring_laps(timer, stages, slew=0.05, laps=8):
    """Edges round the ring until the slews settle. Returns the time the cut
    net spends high and low, and the slews it rises and falls with."""
    edge, last = RISE, {}
    for _ in range(laps):
        start, t = edge, 0.0
        for inst, pin_in, pin_out, sink in stages:
            sense = timer.cell(inst).sense(pin_in, pin_out)
            if sense == "negative_unate":
                out = flip(edge)
            elif sense == "positive_unate":
                out = edge
            else:
                raise ValueError("%s %s->%s is %s" % (
                    timer.master[inst], pin_in, pin_out, sense))
            d, slew = timer.stage(inst, pin_in, pin_out, out, slew, sink)
            t += d
            edge = out
        last[start] = (t, slew)
    high, low = last[RISE][0], last[FALL][0]
    return {"high_ns": high, "low_ns": low, "period_ns": high + low,
            "duty": high / (high + low),
            "slew": {FALL: last[RISE][1], RISE: last[FALL][1]}}


def clock_arrivals(timer, port="clk", slew=0.1):
    """A rising edge at the clock pin, to every flop clock pin it reaches."""
    out, stack, seen = {}, [(norm(port), 0.0, slew, RISE)], set()
    while stack:
        net, t, s, edge = stack.pop()
        if net in seen:
            continue
        seen.add(net)
        w = timer.wires(net)
        if w is None:
            continue
        for node, d, _ in w.net.conns:
            if d != "I" or ":" not in node:
                continue
            inst, _, pin = node.partition(":")
            cell = timer.cell(inst)
            if cell is None:
                continue
            te, se = t + w.to(node), degrade(s, w.to(node))
            if (pin, "setup_rising") in cell.checks or \
                    any(k[0] == pin and "CLK" == pin for k in cell.arcs):
                out[inst] = (te, se, edge)
                continue
            for rel, opin in list(cell.arcs):
                if rel != pin:
                    continue
                sense = cell.sense(pin, opin)
                eo = flip(edge) if sense == "negative_unate" else edge
                onet = timer.pins[inst].get(opin)
                ow = timer.wires(onet) if onet else None
                got = cell.delay(pin, opin, eo, se, ow.load if ow else 0.0)
                if got and onet:
                    stack.append((onet, te + got[0], got[1], eo))
    return out


def cut_of(loop, graph):
    """Where a ring is read: its first net that drives something outside."""
    members = sorted(loop["members"])
    leaving = [n for n in members
               if any(t not in loop["members"] for t, _, _ in graph.succ[n])]
    return (leaving or members)[0]


def fetch(sources=TIMING_SOURCES, directory=TIMING_DIR):
    """Get every declared view again and refuse any byte that differs."""
    import urllib.request
    with open(sources) as fh:
        declared = json.load(fh)
    os.makedirs(directory, exist_ok=True)
    bad = []
    for f in declared["files"]:
        blob = urllib.request.urlopen(f["url"]).read()
        if hashlib.sha256(blob).hexdigest() != f["sha256"]:
            bad.append(f["local"])
            continue
        with open(os.path.join(directory, f["local"]), "wb") as fh:
            fh.write(blob)
    print("%d views, %d refused" % (len(declared["files"]), len(bad)))
    return 1 if bad else 0


def _const(v):
    return {"index_1": [0.01, 1.0], "index_2": [0.001, 0.1],
            "values": [[v, v], [v, v]]}


FIX_SPEF = """*SPEF "ieee 1481-1999"
*C_UNIT 1 FF
*R_UNIT 1 KOHM
*NAME_MAP
*1 n1
*2 u1
*3 u2
*D_NET *1 6.0
*CONN
*I *2:Y O *D INVX
*I *3:A I *D INVX
*CAP
1 *1:1 2.0
2 *3:A 1.0
3 *1:1 other:7 3.0
*RES
1 *2:Y *1:1 1.0
2 *1:1 *3:A 2.0
*END
"""


class _FixTimer(object):
    """Three stages, constant tables, so the answer is known by hand."""

    def __init__(self, rise, fall, senses):
        self.stages = senses
        self.rise, self.fall = rise, fall
        self.master = dict((i, "fix") for i in range(len(senses)))

    def cell(self, inst):
        sense = self.stages[inst]

        class C(object):
            def sense(self_, a, b):
                return sense
        return C()

    def stage(self, inst, rel, pin, out, slew, sink):
        return (self.rise if out == RISE else self.fall), 0.05


def selftest():
    ok = True

    def say(cond, what):
        print("  %-5s %s" % ("ok" if cond else "FAIL", what))
        return cond

    t = Table({"index_1": [0.0, 1.0], "index_2": [0.0, 2.0],
               "values": [[1.0, 3.0], [2.0, 4.0]]})
    ok &= say(abs(t(0.5, 1.0) - 2.5) < 1e-12 and abs(t(2.0, 4.0) - 7.0)
              < 1e-12, "a table interpolates inside and extrapolates "
              "outside, both linear")
    import tempfile
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "fix.spef")
    with open(path, "w") as fh:
        fh.write(FIX_SPEF)
    net = read_spef(path)["n1"]
    os.remove(path)
    os.rmdir(tmp)
    w = Wires(net, lambda node: 0.5e-3 if node == "u2:A" else 0.0)
    want = (1.0e3 * 6.5e-3 + 2.0e3 * 1.5e-3) * 1e-3
    ok &= say(abs(w.load - 6.5e-3) < 1e-12 and abs(w.to("u2:A") - want)
              < 1e-12, "a SPEF in fF and kOhm, coupling to ground, Elmore "
              "to the pin is 9.5 ps")
    timer = _FixTimer(0.1, 0.2, ["negative_unate"] * 3)
    stages = [(i, "A", "Y", None) for i in range(3)]
    r = ring_laps(timer, stages)
    ok &= say(abs(r["period_ns"] - 0.9) < 1e-12
              and abs(r["high_ns"] - 0.5) < 1e-12,
              "three inverters, 0.1 up and 0.2 down: period 0.9, high 0.5")
    timer = _FixTimer(0.1, 0.1, ["negative_unate", "positive_unate",
                                 "non_unate"])
    try:
        ring_laps(timer, stages)
        ok &= say(False, "a ring through a non-unate arc is refused")
    except ValueError:
        ok &= say(True, "a ring through a non-unate arc is refused")
    print("\n  %s" % ("all good" if ok else "SELFTEST FAILED"))
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    if "--fetch" in sys.argv:
        sys.exit(fetch())
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    print("use --selftest, or --fetch to get the timing views again")
