#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""A.4, the comparison half: which ring each counter reads for every
challenge, what clocks it, and what each output pin races. Read from the
published netlist with the published cell views. Names are only used after,
in a labelled step."""

import argparse
import collections
import hashlib
import json
import os
import random
import re
import shutil
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cell_library as cl  # noqa: E402
import ring_topology as rt  # noqa: E402

ARCHIVE = os.path.join(HERE, "RESPONSE_PATHS.json")
MANIFEST = os.path.join(HERE, "INPUT_MANIFEST.json")
SHUTTLE = os.path.join(HERE, "inputs", "tt07_shuttle", "projects")
SCHEMA = "phaseA-response-paths/1"
TARGETS = ("tt_um_litneet64_ro_puf", "tt_um_PUF")
CONTEXTS = 6
SEED = 20261221
CHALLENGE_BITS = 8
ACTIVE_LOW = {"RESET_B": 0, "SET_B": 1}
LOW_SUPPLIES = ("VGND", "VNB")

sys.setrecursionlimit(20000)


def _and(a, m):
    v = m
    for x in a:
        v &= x
    return v


def _or(a, m):
    v = 0
    for x in a:
        v |= x
    return v


def _xor(a, m):
    v = 0
    for x in a:
        v ^= x
    return v


# Every primitive on a whole set of scenarios at once, one bit each.
OPS = {
    "not": lambda a, m: ~a[0] & m,
    "buf": lambda a, m: a[0],
    "and": _and,
    "nand": lambda a, m: ~_and(a, m) & m,
    "or": _or,
    "nor": lambda a, m: ~_or(a, m) & m,
    "xor": _xor,
    "xnor": lambda a, m: ~_xor(a, m) & m,
}


class Undriven(Exception):
    pass


def compile_cell(cell):
    """The cell's primitives, ordered so each one's inputs come first."""
    driver = {}
    for kind, _, terms in cell.instances:
        driver[terms[0]] = (kind, terms[1:])
    ready = set(cell.inputs) | set(cell.supplies)
    order = []

    def visit(sig):
        if sig in ready:
            return
        if sig not in driver:
            raise cl.CellError("%s: %s is not driven" % (cell.name, sig))
        kind, args = driver[sig]
        if kind.startswith(cl.UDP_PREFIX):
            raise cl.CellError("%s: %s goes through a UDP" % (cell.name, sig))
        if kind not in cl.CONSTANTS:
            for a in args:
                visit(a)
        order.append((sig, kind, [] if kind in cl.CONSTANTS else args))
        ready.add(sig)

    for out in cell.outputs:
        visit(out)
    return order


class Evaluator(object):
    """The netlist as logic, each ring cut once, each flop output free."""

    def __init__(self, netlist, library, graph, loops):
        self.driver, self.flops, compiled = {}, [], {}
        for master, iname, pins in netlist.instances:
            cell = library.get(master)
            if cell is None:
                continue
            if cell.sequential:
                self.flops.append((iname, cell, pins))
                continue
            if cell.name not in compiled:
                compiled[cell.name] = compile_cell(cell)
            for out in cell.outputs:
                if out in pins:
                    self.driver[pins[out]] = (compiled[cell.name], pins,
                                              out, cell, iname)
        for lhs, rhs in netlist.assigns:
            self.driver[lhs] = ("=", rhs)
        self.q = [self.q_net(f) for f in self.flops]
        self.cuts = []
        for loop in loops:
            members = sorted(loop["members"])
            leaving = [n for n in members
                       if any(t not in loop["members"]
                              for t, _, _ in graph.succ[n])]
            self.cuts.append((leaving or members)[0])

    @staticmethod
    def q_net(flop):
        _, cell, pins = flop
        outs = [pins[o] for o in cell.outputs if o in pins]
        return outs[0] if outs else None

    def run(self, leaves, mask, wanted, memo_out=None):
        memo = dict(leaves)

        def val(net):
            if net in memo:
                return memo[net]
            if net in ("1'b0", "1'h0"):
                return 0
            if net in ("1'b1", "1'h1"):
                return mask
            d = self.driver.get(net)
            if d is None:
                raise Undriven(net)
            if d[0] == "=":
                v = val(d[1])
            else:
                order, pins, out, cell, _ = d
                env = {}
                for pin in cell.inputs:
                    if pin not in pins:
                        raise Undriven("%s.%s" % (cell.name, pin))
                    env[pin] = val(pins[pin])
                for s in cell.supplies:
                    env[s] = 0 if s in LOW_SUPPLIES else mask
                for sig, kind, args in order:
                    if kind in cl.CONSTANTS:
                        env[sig] = mask if cl.CONSTANTS[kind] else 0
                    else:
                        env[sig] = OPS[kind]([env[a] for a in args], mask)
                v = env[out]
            memo[net] = v
            return v

        got = dict((n, val(n)) for n in wanted)
        if memo_out is not None:
            memo_out.update(memo)
        return got


def ports(challenge, mask):
    out = {"clk": 0, "ena": mask, "rst_n": mask}
    for b in range(CHALLENGE_BITS):
        out["ui_in[%d]" % b] = mask if (challenge >> b) & 1 else 0
        out["uio_in[%d]" % b] = 0
    return out


def flips(n, contexts, base):
    """One leaf per variable: context k is a block of n+1 scenarios, the
    first as drawn, then variable i flipped alone."""
    width = n + 1
    blocks = [((1 << width) - 1) << (k * width) for k in range(contexts)]
    leaves = []
    for i in range(n):
        v = 0
        for k in range(contexts):
            if base[k][i]:
                v |= blocks[k]
            v ^= 1 << (k * width + i + 1)
        leaves.append(v)
    return leaves, blocks, width


def held(base_rows, contexts, blocks):
    """A variable that does not flip: its value per context, all scenarios."""
    out = []
    for i in range(len(base_rows[0]) if base_rows else 0):
        v = 0
        for k in range(contexts):
            if base_rows[k][i]:
                v |= blocks[k]
        out.append(v)
    return out


def who_moved(v, contexts, width):
    """Which flipped variables changed a net, in any context."""
    moved = set()
    for k in range(contexts):
        chunk = (v >> (k * width)) & ((1 << width) - 1)
        ref = ((1 << width) - 1) if chunk & 1 else 0
        diff = (chunk ^ ref) >> 1
        while diff:
            low = diff & -diff
            moved.add(low.bit_length() - 1)
            diff ^= low
    return moved


def states(n, contexts, rng):
    rows = []
    for k in range(contexts):
        if k == 0:
            rows.append([0] * n)
        elif k == 1:
            rows.append([1] * n)
        else:
            rows.append([rng.randint(0, 1) for _ in range(n)])
    return rows


def observed_pins(ev):
    """Every flop input pin, by flop."""
    out = []
    for iname, cell, pins in ev.flops:
        for pin in cell.inputs:
            if pin in pins:
                out.append((iname, pin, pins[pin]))
    return out


def ring_scan(ev, outputs, rng, contexts=CONTEXTS):
    """For every challenge, which rings each flop pin and output depends on."""
    rings = len(ev.cuts)
    ring_base = [[rng.randint(0, 1) for _ in range(rings)]
                 for _ in range(contexts)]
    ring_leaves, blocks, width = flips(rings, contexts, ring_base)
    mask = (1 << (contexts * width)) - 1
    q_leaves = held(states(len(ev.q), contexts, rng), contexts, blocks)
    pins = observed_pins(ev)
    wanted = sorted(set([n for _, _, n in pins] + outputs))
    deps, values = {}, {}
    for c in range(1 << CHALLENGE_BITS):
        leaves = ports(c, mask)
        leaves.update(zip(ev.cuts, ring_leaves))
        leaves.update((q, v) for q, v in zip(ev.q, q_leaves) if q)
        got = ev.run(leaves, mask, wanted)
        for net, v in got.items():
            deps[(c, net)] = who_moved(v, contexts, width)
            values[(c, net)] = v
    return deps, values, mask


def q_cone(ev, net, q_index):
    """Flops whose outputs reach a net through logic, by structure alone."""
    stack, seen, found = [net], set(), set()
    while stack:
        n = stack.pop()
        if n in seen or n is None:
            continue
        seen.add(n)
        if n in q_index:
            found.add(q_index[n])
            continue
        d = ev.driver.get(n)
        if d is None:
            continue
        if d[0] == "=":
            stack.append(d[1])
            continue
        _, pins, _, cell, _ = d
        stack.extend(pins[p] for p in cell.inputs if p in pins)
    return found


def trace_clock(ev, net, loop_nets, seen=None):
    """Walk back through one-input cells to where a clock comes from."""
    seen = seen or set()
    while net not in seen:
        seen.add(net)
        if net in loop_nets:
            return "ring"
        d = ev.driver.get(net)
        if d is None:
            return "port " + net
        if d[0] == "=":
            net = d[1]
            continue
        _, pins, _, cell, _ = d
        if len(cell.inputs) != 1:
            return "logic"
        net = pins[cell.inputs[0]]
    return "loop"


def analyse(netlist, library, rng):
    graph, loops = rt.recover(netlist, library)
    ev = Evaluator(netlist, library, graph, loops)
    out_ports = sorted(n for n in set(ev.driver) | set(ev.q)
                       if n and re.match(r"^uo_out\[\d+\]$", n))
    loop_nets = set()
    for loop in loops:
        loop_nets |= loop["members"]
    res = {"rings": len(loops), "flops": len(ev.flops), "ev": ev,
           "loops": loops, "outputs": out_ports, "error": None}
    try:
        rdeps, rvals, mask = ring_scan(ev, out_ports, rng)
    except Undriven as e:
        res["error"] = "undriven net %s" % e
        return res
    nchal = 1 << CHALLENGE_BITS
    pins = observed_pins(ev)
    by_flop = collections.defaultdict(dict)
    for iname, pin, net in pins:
        by_flop[iname][pin] = net
    index = dict((f[0], i) for i, f in enumerate(ev.flops))

    # Held: an active-low reset or set pin that sits active in normal use.
    forced = {}
    for iname, pin_map in by_flop.items():
        for pin, value in ACTIVE_LOW.items():
            net = pin_map.get(pin)
            if net and all(rvals[(c, net)] == 0 for c in range(nchal)):
                forced[iname] = value

    # Counters: flops a ring reaches, grouped by the ring they read.
    reads = {}
    for iname, pin_map in by_flop.items():
        for pin in ("D", "CLK"):
            net = pin_map.get(pin)
            if net is None:
                continue
            seq = [rdeps[(c, net)] for c in range(nchal)]
            if any(seq):
                reads[iname] = (pin, seq)
    def clock_of(iname):
        net = by_flop[iname].get("CLK")
        if net is None:
            return None
        where = trace_clock(ev, net, loop_nets)
        if where == "logic" and reads.get(iname, ("",))[0] == "CLK":
            return "ring through select"
        return where

    groups = collections.OrderedDict()
    for iname in sorted(reads, key=lambda n: index[n]):
        pin, seq = reads[iname]
        key = (pin, tuple(tuple(sorted(s)) for s in seq))
        groups.setdefault(key, []).append(iname)
    counters, flop_counter, bad_reads = [], {}, []
    for k, ((pin, seq), members) in enumerate(groups.items()):
        cid = "K%02d" % k
        one = all(len(s) == 1 for s in seq)
        if not one:
            bad_reads.append(cid)
        ring_of = [s[0] if len(s) == 1 else None for s in seq]
        bits = [b for b in range(CHALLENGE_BITS)
                if any(ring_of[c] != ring_of[c ^ (1 << b)]
                       for c in range(nchal))]
        by_value, clean = {}, True
        for c in range(nchal):
            v = sum(((c >> b) & 1) << i for i, b in enumerate(bits))
            if by_value.setdefault(v, ring_of[c]) != ring_of[c]:
                clean = False
        values = [by_value.get(v) for v in range(1 << len(bits))]
        clocks = sorted(set(clock_of(m) for m in members) - {None})
        counters.append({
            "id": cid, "flops": len(members), "ring_reaches": pin,
            "clock": clocks, "select_bits": bits,
            "rings_by_value": values,
            "one_ring_per_challenge": one,
            "select_bits_alone": clean,
            "distinct": len(set(values)) == len(values) and None not in values,
            "held": sorted(set(forced.get(m) for m in members
                               if m in forced)),
            "members": members,
        })
        for m in members:
            flop_counter[m] = cid

    # What each output pin reads, and which counters it ends up racing.
    # By structure: a race through a 16-bit equality is invisible to random
    # states, it only shows when every bit but one is already set.
    q_index = dict((q, i) for i, q in enumerate(ev.q) if q)
    responses = []
    for net in out_ports:
        flops = sorted(ev.flops[i][0] for i in q_cone(ev, net, q_index))
        reached, frontier, seen = set(), list(flops), set()
        for _ in range(4):
            nxt = []
            for f in frontier:
                if f in seen:
                    continue
                seen.add(f)
                if f in flop_counter:
                    reached.add(flop_counter[f])
                    continue
                for i in q_cone(ev, by_flop[f].get("D"), q_index):
                    nxt.append(ev.flops[i][0])
            frontier = nxt
        responses.append({"pin": net, "flops": flops,
                          "counters": sorted(reached)})

    # Outputs with every flop they read held: evaluate them with the flops
    # at their held value, every challenge, rings and other state free.
    constant = None
    if forced and out_ports:
        width = 1
        rows = states(len(ev.q), CONTEXTS, rng)
        for i, f in enumerate(ev.flops):
            if f[0] in forced:
                for row in rows:
                    row[i] = forced[f[0]]
        blocks = [1 << k for k in range(CONTEXTS)]
        q_leaves = held(rows, CONTEXTS, blocks)
        r_leaves = held([[rng.randint(0, 1) for _ in ev.cuts]
                         for _ in range(CONTEXTS)], CONTEXTS, blocks)
        mask = (1 << CONTEXTS) - 1
        seen_values = set()
        for c in range(nchal):
            leaves = ports(c, mask)
            leaves.update(zip(ev.cuts, r_leaves))
            leaves.update((q, v) for q, v in zip(ev.q, q_leaves) if q)
            got = ev.run(leaves, mask, out_ports)
            for k in range(CONTEXTS):
                seen_values.add(tuple((got[n] >> k) & width
                                      for n in out_ports))
        if len(seen_values) == 1:
            bits = seen_values.pop()
            constant = "0x%02x" % sum(b << i for i, b in enumerate(bits))

    clocks = collections.Counter(clock_of(f[0]) for f in ev.flops
                                 if by_flop[f[0]].get("CLK"))
    res.update({"counters": counters, "responses": responses,
                "constant_output": constant, "forced": forced,
                "bad_reads": bad_reads, "flop_clocks": dict(clocks),
                "loop_nets": loop_nets})
    return res


def blind_checks(res, report):
    report.check("P01 every ring cut once and the netlist evaluates with no "
                 "undriven net", res["error"] is None and res["rings"] > 0,
                 res["error"] or "%d rings, %d flops"
                 % (res["rings"], res["flops"]))
    if res["error"]:
        return
    odd = [c for c in res["flop_clocks"]
           if c not in ("port clk", "ring", "ring through select")]
    report.check("P02 every flop is clocked from the clk pin or by a ring "
                 "through the select logic", not odd,
                 ", ".join("%s %d" % kv for kv in
                           sorted(res["flop_clocks"].items())))
    report.check("P03 every counter reads exactly one ring for every "
                 "challenge", res["counters"] and not res["bad_reads"],
                 "%d counters%s" % (len(res["counters"]),
                                    "" if not res["bad_reads"] else
                                    ", not one ring: %s"
                                    % ", ".join(res["bad_reads"])))
    loose = [k["id"] for k in res["counters"]
             if k["id"] not in res["bad_reads"]
             and not (k["select_bits"] and k["select_bits_alone"]
                      and k["distinct"])]
    report.check("P04 each counter's ring is set by its select bits alone, "
                 "a different ring for every value", res["counters"]
                 and not loose, ", ".join(loose) or "%s"
                 % sorted(set(len(k["select_bits"])
                              for k in res["counters"])))
    lost = [r["pin"] for r in res["responses"]
            if not r["counters"] and res["constant_output"] is None]
    report.check("P05 every output pin races counters, or the outputs are "
                 "constant", res["responses"] and not lost,
                 ", ".join(lost) or ("constant %s" % res["constant_output"]
                                     if res["constant_output"] else
                                     "%d pins" % len(res["responses"])))


def name_of(net):
    return net.lstrip("\\").strip()


def common_parent(names):
    paths = [name_of(n).split(".") for n in names if rt.is_path_name(n)]
    if not paths:
        return None
    if len(paths) == 1:
        return ".".join(paths[0][:-1])
    head = []
    for parts in zip(*paths):
        if len(set(parts)) != 1:
            break
        head.append(parts[0])
    return ".".join(head) or None


def labels(res):
    """The author's names, read only now: rings, counters, response flops."""
    ev = res["ev"]
    ring = []
    for loop in res["loops"]:
        ring.append(common_parent(sorted(loop["members"]))
                    or common_parent(loop["cells"]))
    counter = {}
    q_of = dict((f[0], ev.q_net(f)) for f in ev.flops)
    for k in res["counters"]:
        counter[k["id"]] = common_parent([q_of[m] for m in k["members"]])
    resp = {}
    for r in res["responses"]:
        resp[r["pin"]] = [name_of(q_of[f]) for f in r["flops"]]
    return ring, counter, resp


def expect_litneet64(res, ring, counter, report):
    """Checked against the published RTL: block b, counter j, value v reads
    ro_array_j[v], cnt_1 on ui_in[3:0], cnt_2 on ui_in[7:4], uo_out[b]
    races block b's two counters."""
    wrong = []
    for k in res["counters"]:
        m = re.match(r"^genblk1\[(\d+)\]\.puf_buffer\.cnt_([12])$",
                     counter.get(k["id"]) or "")
        if not m:
            wrong.append("%s is %s" % (k["id"], counter.get(k["id"])))
            continue
        b, j = m.group(1), m.group(2)
        bits = [0, 1, 2, 3] if j == "1" else [4, 5, 6, 7]
        if k["select_bits"] != bits:
            wrong.append("%s selects on %s" % (k["id"], k["select_bits"]))
        for v, r in enumerate(k["rings_by_value"]):
            want = "genblk1[%s].puf_buffer.ro_array_%s[%d]" % (b, j, v)
            if r is None or ring[r] != want:
                wrong.append("%s value %d reads %s"
                             % (k["id"], v, None if r is None else ring[r]))
    for r in res["responses"]:
        b = re.match(r"^uo_out\[(\d+)\]$", r["pin"]).group(1)
        names = sorted(counter.get(c) for c in r["counters"])
        want = ["genblk1[%s].puf_buffer.cnt_1" % b,
                "genblk1[%s].puf_buffer.cnt_2" % b]
        if names != want:
            wrong.append("%s races %s" % (r["pin"], names))
    report.check("L01 the counters, their rings and the races are what the "
                 "published RTL says", not wrong and len(res["counters"])
                 == 16 and len(res["responses"]) == 8,
                 "; ".join(wrong[:4]) or "16 counters, 8 races")


def expect_puf(res, ring, counter, report):
    """Checked against the published RTL: uutN.c counts the ring
    uutN.genblk1[v].f0 for ui_in[4:0] = v, clocked by it, and the output
    is held at 0 while rst_n is high."""
    wrong = []
    for k in res["counters"]:
        m = re.match(r"^uut([12])\.c$", counter.get(k["id"]) or "")
        if not m:
            wrong.append("%s is %s" % (k["id"], counter.get(k["id"])))
            continue
        if k["ring_reaches"] != "CLK" or k["select_bits"] != [0, 1, 2, 3, 4]:
            wrong.append("%s %s on %s" % (k["id"], k["ring_reaches"],
                                          k["select_bits"]))
        for v, r in enumerate(k["rings_by_value"]):
            want = "uut%s.genblk1[%d].f0" % (m.group(1), v)
            if r is None or ring[r] != want:
                wrong.append("%s value %d reads %s"
                             % (k["id"], v, None if r is None else ring[r]))
    report.check("L01 the counters and their rings are what the published "
                 "RTL says, clocked by the ring itself",
                 not wrong and len(res["counters"]) == 2,
                 "; ".join(wrong[:4]) or "2 counters, 32 rings each")
    report.check("L02 every counter flop is held in reset while rst_n is "
                 "high, and the output reads 0x00",
                 res["constant_output"] == "0x00"
                 and all(k["held"] == [0] for k in res["counters"]),
                 "output %s" % res["constant_output"])


EXPECT = {"tt_um_litneet64_ro_puf": expect_litneet64,
          "tt_um_PUF": expect_puf}


def manifest_hash(rel):
    with open(MANIFEST) as fh:
        for row in json.load(fh)["inputs"]:
            if row["local"] == rel:
                return row["sha256"]
    return None


def project(design, library):
    rel = "tt07_shuttle/projects/%s/%s.v" % (design, design)
    path = os.path.join(HERE, "inputs", rel)
    report = rt.Report(design)
    got = cl.sha256_file(path)
    report.check("P00 the netlist is the bytes INPUT_MANIFEST.json pinned",
                 got == manifest_hash(rel), got[:16])
    res = analyse(rt.read_netlist(path), library, random.Random(SEED))
    blind_checks(res, report)
    ring, counter, resp = labels(res)
    if res["error"] is None and design in EXPECT:
        EXPECT[design](res, ring, counter, report)
    row = {
        "design": design, "netlist": rel, "sha256": got,
        "rings": res["rings"], "flops": res["flops"],
        "flop_clocks": res.get("flop_clocks"),
        "constant_output": res.get("constant_output"),
        "counters": [dict((k2, v) for k2, v in k.items() if k2 != "members")
                     for k in res.get("counters", [])],
        "responses": [{"pin": r["pin"], "flops": len(r["flops"]),
                       "counters": r["counters"]}
                      for r in res.get("responses", [])],
        "labels": {"rings": ring, "counters": counter, "responses": resp},
        "checks": report.to_json(),
    }
    return row, report


def summary(row):
    lines = ["%s: %d rings, %d flops, clocks %s" % (
        row["design"], row["rings"], row["flops"],
        ", ".join("%s %d" % kv for kv in sorted(row["flop_clocks"].items())))]
    reach = collections.Counter((k["ring_reaches"], len(k["select_bits"]),
                                 k["flops"]) for k in row["counters"])
    for (pin, nbits, nflops), n in sorted(reach.items()):
        lines.append("  %d counters of %d flops, ring on %s, %d select bits"
                     % (n, nflops, pin, nbits))
    if row["constant_output"]:
        lines.append("  output constant %s in normal use"
                     % row["constant_output"])
    for r in row["responses"][:2]:
        lines.append("  %s reads %d flop(s), races %s"
                     % (r["pin"], r["flops"], " ".join(r["counters"])))
    return "\n".join(lines)


def run(json_out=None):
    library = cl.read_libraries()
    rows, bad = [], 0
    for design in TARGETS:
        row, report = project(design, library)
        rows.append(row)
        print(summary(row))
        for name, ok, detail in report.checks:
            print("  %-4s %s  %s" % ("ok" if ok else "FAIL", name[:62],
                                     detail[:60]))
        bad += len(report.failures)
        print()
    doc = {"schema": SCHEMA, "seed": SEED, "contexts": CONTEXTS,
           "challenge_bits": CHALLENGE_BITS, "projects": rows}
    if json_out:
        with open(json_out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
            fh.write("\n")
    print("all checks pass" if not bad else "%d checks FAILED" % bad)
    return 1 if bad else 0


FIX_CELLS = {
    "fixinv": ("Y,A", "output Y; input A;", "not n0 (t, A); buf b0 (Y, t);"),
    "fixbuf": ("X,A", "output X; input A;", "buf b0 (X, A);"),
    "fixand2": ("X,A,B", "output X; input A; input B;",
                "and a0 (t, A, B); buf b0 (X, t);"),
    "fixor2": ("X,A,B", "output X; input A; input B;",
               "or o0 (t, A, B); buf b0 (X, t);"),
    "fixxor2": ("X,A,B", "output X; input A; input B;",
                "xor x0 (t, A, B); buf b0 (X, t);"),
    "fixmux2": ("X,A0,A1,S", "output X; input A0; input A1; input S;",
                "not n0 (sn, S); and a0 (t0, A0, sn); and a1 (t1, A1, S); "
                "or o0 (t, t0, t1); buf b0 (X, t);"),
    "dfxfix": ("Q,CLK,D", "output Q; input CLK; input D;",
               cl.UDP_PREFIX + "dff$P d0 (q0, D, CLK); buf b0 (Q, q0);"),
    "dfrfix": ("Q,CLK,D,RESET_B",
               "output Q; input CLK; input D; input RESET_B;",
               "not n0 (r, RESET_B); " + cl.UDP_PREFIX
               + "dff$PR d0 (q0, D, CLK, r); buf b0 (Q, q0);"),
}


def fixture_library():
    cells = {}
    for name, (port_list, decls, guts) in FIX_CELLS.items():
        body = "\n    ".join(g.strip() + ";" for g in guts.split(";")
                               if g.strip())
        head = "\n    ".join(d.strip() + ";" for d in decls.split(";")
                               if d.strip())
        text = cl.FIX_VIEW_TEXT % (cl.FIX, name, port_list, head, body)
        cell = cl.evaluate_cell(cl.parse_cell(text, name))
        cells[cell.name] = cell
    return cl.Library(cells, {"VPWR", "VGND", "VPB", "VNB"}, {})


def ring(n):
    return ("    sky130_fd_sc_hd__fixand2_1 r%dg (.A(ena), .B(r%dy), "
            ".X(r%da));\n    sky130_fd_sc_hd__fixinv_1 r%di (.A(r%da), "
            ".Y(r%dy));\n" % (n, n, n, n, n, n))


def fixture_sampled(fault=None):
    m0 = ("sky130_fd_sc_hd__fixor2_1 m0 (.A(r0y), .B(r1y), .X(m0x));"
          if fault == "two_rings" else
          "sky130_fd_sc_hd__fixmux2_1 m0 (.A0(r0y), .A1(r1y), "
          ".S(ui_in[0]), .X(m0x));")
    a1 = "r2y" if fault == "same_ring" else "r3y"
    x0b = "ghost" if fault == "undriven" else "q0"
    clk2 = "ui_in[7]" if fault == "stray_clock" else "clk"
    extra = ("    sky130_fd_sc_hd__fixbuf_1 o1 (.A(ui_in[2]), "
             ".X(uo_out[1]));\n" if fault == "dead_output" else "")
    return ("module tt_um_fixa (clk, ena, rst_n, ui_in, uo_out);\n"
            + ring(0) + ring(1) + ring(2) + ring(3) +
            "    " + m0 + "\n"
            "    sky130_fd_sc_hd__fixxor2_1 x0 (.A(m0x), .B(%s), .X(d0));\n"
            "    sky130_fd_sc_hd__dfxfix_1 f0 (.CLK(clk), .D(d0), .Q(q0));\n"
            "    sky130_fd_sc_hd__fixmux2_1 m1 (.A0(r2y), .A1(%s), "
            ".S(ui_in[1]), .X(m1x));\n"
            "    sky130_fd_sc_hd__fixxor2_1 x1 (.A(m1x), .B(q1), .X(d1));\n"
            "    sky130_fd_sc_hd__dfxfix_1 f1 (.CLK(clk), .D(d1), .Q(q1));\n"
            "    sky130_fd_sc_hd__fixinv_1 n1 (.A(q1), .Y(q1n));\n"
            "    sky130_fd_sc_hd__fixand2_1 a2 (.A(q0), .B(q1n), .X(d2));\n"
            "    sky130_fd_sc_hd__dfxfix_1 f2 (.CLK(%s), .D(d2), .Q(q2));\n"
            "    sky130_fd_sc_hd__fixbuf_1 o0 (.A(q2), .X(uo_out[0]));\n"
            % (x0b, a1, clk2) + extra + "endmodule\n")


def fixture_held():
    return ("module tt_um_fixb (clk, ena, rst_n, ui_in, uo_out);\n"
            + ring(0) + ring(1) +
            "    sky130_fd_sc_hd__fixmux2_1 m0 (.A0(r0y), .A1(r1y), "
            ".S(ui_in[0]), .X(ck));\n"
            "    sky130_fd_sc_hd__fixinv_1 rb (.A(rst_n), .Y(rstb));\n"
            "    sky130_fd_sc_hd__fixinv_1 t0 (.A(q0), .Y(d0));\n"
            "    sky130_fd_sc_hd__dfrfix_1 f0 (.CLK(ck), .D(d0), "
            ".RESET_B(rstb), .Q(q0));\n"
            "    sky130_fd_sc_hd__fixbuf_1 o0 (.A(q0), .X(uo_out[0]));\n"
            "endmodule\n")


def fixture_run(text, library):
    tmp = tempfile.mkdtemp()
    try:
        path = os.path.join(tmp, "fix.v")
        with open(path, "w") as fh:
            fh.write(text)
        res = analyse(rt.read_netlist(path), library, random.Random(SEED))
    finally:
        shutil.rmtree(tmp)
    report = rt.Report("fixture")
    blind_checks(res, report)
    return res, report


def selftest():
    lib = fixture_library()
    ok = True

    res, rep = fixture_run(fixture_sampled(), lib)
    got = None if res["error"] else (
        [(k["ring_reaches"], k["select_bits"], k["rings_by_value"])
         for k in res["counters"]],
        [(r["pin"], r["counters"]) for r in res["responses"]],
        res["constant_output"])
    want = ([("D", [0], [0, 1]), ("D", [1], [2, 3])],
            [("uo_out[0]", ["K00", "K01"])], None)
    good = got == want and not rep.failures
    print("  %-5s sampled  two counters on clk, ring on D, uo_out[0] races "
          "both" % ("ok" if good else "FAIL"))
    if not good:
        print("        got %s, failed %s" % (got, rep.failures))
    ok = ok and good

    res, rep = fixture_run(fixture_held(), lib)
    got = None if res["error"] else (
        [(k["ring_reaches"], k["select_bits"], k["rings_by_value"], k["held"],
          k["clock"]) for k in res["counters"]], res["constant_output"])
    want = ([("CLK", [0], [0, 1], [0], ["ring through select"])], "0x00")
    good = got == want and not rep.failures
    print("  %-5s held     clocked by the selected ring, held in reset, "
          "reads 0x00" % ("ok" if good else "FAIL"))
    if not good:
        print("        got %s, failed %s" % (got, rep.failures))
    ok = ok and good

    faults = [("P01", "undriven", "an input nothing drives"),
              ("P02", "stray_clock", "a flop clocked from a challenge pin"),
              ("P03", "two_rings", "a counter that reads two rings at once"),
              ("P04", "same_ring", "a select that picks one ring twice"),
              ("P05", "dead_output", "an output that reads no counter")]
    for want_id, fault, label in faults:
        _, rep = fixture_run(fixture_sampled(fault), lib)
        tripped = sorted(set(n.split()[0] for n, okc, _ in rep.checks
                             if not okc))
        good = tripped == [want_id]
        print("  %-5s %-4s %s%s" % ("ok" if good else "FAIL", want_id, label,
                                    "" if good else " -- tripped %s"
                                    % (tripped or "nothing")))
        ok = ok and good
    print("\n  %s" % ("all faults isolated" if ok else "SELFTEST FAILED"))
    return 0 if ok else 1


def verify_archive(path=ARCHIVE):
    """What CI can check without the inputs: the archive against itself."""
    with open(path) as fh:
        doc = json.load(fh)
    report = rt.Report("archive")
    rows = dict((r["design"], r) for r in doc.get("projects", []))
    report.check("V01 the archive has both targets and its schema",
                 doc.get("schema") == SCHEMA and sorted(rows)
                 == sorted(TARGETS), "%s" % sorted(rows))
    failed = [(d, c["check"]) for d, r in rows.items()
              for c in r.get("checks", []) if not c["pass"]]
    report.check("V02 every check recorded in it passed", not failed,
                 "%s" % failed[:3] if failed else "%d checks" % sum(
                     len(r.get("checks", [])) for r in rows.values()))
    bad = []
    for d, r in rows.items():
        ids = set()
        for k in r["counters"]:
            ids.add(k["id"])
            vals = k["rings_by_value"]
            if (len(vals) != 1 << len(k["select_bits"])
                    or len(set(vals)) != len(vals) or None in vals
                    or any(not 0 <= v < r["rings"] for v in vals)):
                bad.append("%s %s" % (d, k["id"]))
        for resp in r["responses"]:
            if not set(resp["counters"]) <= ids:
                bad.append("%s %s" % (d, resp["pin"]))
        if len(r["labels"]["rings"]) != r["rings"]:
            bad.append("%s labels" % d)
    report.check("V03 every counter maps its select values to distinct "
                 "rings and every race names real counters", not bad,
                 "; ".join(bad[:3]) or "ok")
    lit, puf = rows.get(TARGETS[0], {}), rows.get(TARGETS[1], {})
    report.check("V04 the first target races 16 counters in 8 pairs, the "
                 "second reads a constant",
                 len(lit.get("counters", [])) == 16
                 and all(len(x["counters"]) == 2
                         for x in lit.get("responses", []))
                 and len(lit.get("responses", [])) == 8
                 and puf.get("constant_output") == "0x00",
                 "%d counters, %d races, %s" % (
                     len(lit.get("counters", [])),
                     len(lit.get("responses", [])),
                     puf.get("constant_output")))
    for name, okc, detail in report.checks:
        print("  %-4s %s  %s" % ("ok" if okc else "FAIL", name[:62],
                                 detail[:50]))
    return 1 if report.failures else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--verify-archive", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.verify_archive:
        return verify_archive()
    return run(a.json)


if __name__ == "__main__":
    sys.exit(main())
