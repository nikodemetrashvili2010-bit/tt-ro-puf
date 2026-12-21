#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""How the first TT07 PUF's counters see their rings in time: each ring's
period and duty, and for every counter bit when a ring edge reaches its D
pin and when the clock reaches the flop. Checked first on this project's
own rings against SPICE."""

import argparse
import csv
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import cell_library as cl  # noqa: E402
import ring_topology as rt  # noqa: E402
import response_paths as rp  # noqa: E402
import timing_model as tm  # noqa: E402

ARCHIVE = os.path.join(HERE, "TT07_TIMING.json")
SCHEMA = "phaseA-tt07-timing/1"
TARGET = "tt_um_litneet64_ro_puf"
OWN = {"netlist": "dualarm/build_armc/tt_um_nikodemetrashvili20_ro_puf.nl.v",
       "spef": "dualarm/build_armc/tt_um_nikodemetrashvili20_ro_puf.nom.spef",
       "arms": {"A": ("sim/spice/gono/rc_validation_3arm.csv",
                      "u_puf.u_core.g_ro_bank[%d].u_ro"),
                "C": ("sim/spice/gono/rc_validation_armc.csv",
                      "u_puf.u_core.g_armc[%d].u_roc")}}


def ranks(x):
    order = sorted(range(len(x)), key=lambda i: x[i])
    r = [0] * len(x)
    for k, i in enumerate(order):
        r[i] = k
    return r


def spearman(a, b):
    ra, rb = ranks(a), ranks(b)
    m = (len(a) - 1) / 2.0
    num = sum((x - m) * (y - m) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - m) ** 2 for x in ra)
                    * sum((y - m) ** 2 for y in rb))
    return num / den


def separations(f):
    mean = sum(f) / len(f)
    return [(f[2 * j] - f[2 * j + 1]) / mean * 100.0
            for j in range(len(f) // 2)]


def rings_of(netlist, library, spef, cells):
    graph, loops = rt.recover(netlist, library)
    timer = tm.Timer(netlist, spef, cells)
    out = []
    for loop in loops:
        cut = tm.cut_of(loop, graph)
        laps = tm.ring_laps(timer, tm.loop_stages(loop, graph, cut, timer))
        label = rp.common_parent(sorted(loop["members"])) or \
            rp.common_parent(loop["cells"])
        out.append((label, cut, laps))
    return graph, loops, timer, out


def own_check(library, cells):
    """The model on this project's rings, beside the SPICE RC decks."""
    nl = rt.read_netlist(os.path.join(ROOT, OWN["netlist"]))
    spef = tm.read_spef(os.path.join(ROOT, OWN["spef"]))
    _, _, _, rings = rings_of(nl, library, spef, cells)
    by_label = dict((lab, laps) for lab, _, laps in rings)
    out = {}
    for arm, (rel, key) in sorted(OWN["arms"].items()):
        with open(os.path.join(ROOT, rel)) as fh:
            spice = dict((int(r["ro"]), float(r["rc_MHz"]))
                         for r in csv.DictReader(fh))
        model = [1e3 / by_label[key % k]["period_ns"] for k in range(16)]
        ref = [spice[k] for k in range(16)]
        sm, ss = separations(model), separations(ref)
        out[arm] = {
            "model_MHz": [round(x, 2) for x in model],
            "spice_MHz": ref,
            "mean_offset_pct": round(sum(m / r - 1 for m, r in
                                         zip(model, ref)) / 16 * 100, 2),
            "spearman": round(spearman(model, ref), 4),
            "pair_signs_agree": sum((a > 0) == (b > 0)
                                    for a, b in zip(sm, ss)),
            "model_sep_pct": [round(x, 3) for x in sm],
            "spice_sep_pct": [round(x, 3) for x in ss],
        }
    return out


def summarise(counters):
    """How far apart a counter's bits sample its ring, as a share of the
    ring's period, and how many bit paths stretch one phase past the
    other's length, so the shorter pulse cannot be expected to arrive."""
    spreads, lost, total = [], 0, 0
    for k in counters:
        for row in k["values"]:
            p, h = row["period_ns"], row["high_ns"]
            o_r = [b["clk_ns"] - b["d_rise_ns"] for b in row["bits"]]
            o_f = [b["clk_ns"] - b["d_fall_ns"] for b in row["bits"]]
            spreads.append(max(max(o_r) - min(o_r), max(o_f) - min(o_f)) / p)
            for b in row["bits"]:
                total += 1
                hi = h + b["d_fall_ns"] - b["d_rise_ns"]
                if hi >= p or hi <= 0:
                    lost += 1
    spreads.sort()
    return {"spread_over_period": [round(spreads[0], 4),
                                   round(spreads[len(spreads) // 2], 4),
                                   round(spreads[-1], 4)],
            "bit_paths": total, "bit_paths_one_phase_lost": lost}


def cell_out(order, cell, inputs, out):
    """One output of a cell for one set of input values."""
    env = dict(inputs)
    for sup in cell.supplies:
        env[sup] = 0 if sup in rp.LOW_SUPPLIES else 1
    for sig, kind, args in order:
        if kind in cl.CONSTANTS:
            env[sig] = 1 if cl.CONSTANTS[kind] else 0
        else:
            env[sig] = rp.OPS[kind]([env[a] for a in args], 1)
    return env[out]


def bit_paths(ev, timer, cut, challenge, members, slews):
    """A rising and a falling edge at the ring's exit, to each D pin it
    moves, through the cells it actually moves under this challenge."""
    by_name = dict((f[0], f) for f in ev.flops)
    targets = [by_name[m][2]["D"] for m in members]
    leaves = rp.ports(challenge, 1)
    leaves.update((c, 0) for c in ev.cuts)
    own = set(by_name[m][2]["Q"] for m in members)
    leaves.update((q, 1 if q in own else 0) for q in ev.q if q)
    m0, m1 = {}, {}
    leaves[cut] = 0
    ev.run(leaves, 1, targets, m0)
    leaves[cut] = 1
    ev.run(leaves, 1, targets, m1)
    moved = set(n for n in m1 if n in m0 and m0[n] != m1[n])
    memo = {}

    def arr(net, edge):
        key = (net, edge)
        if key in memo:
            return memo[key]
        if net == cut:
            got = (0.0, slews[edge])
        else:
            d = ev.driver[net]
            if d[0] == "=":
                got = arr(d[1], edge)
            else:
                order, pins, out, cell, iname = d
                inst = tm.norm(iname)
                eo = edge if m1[net] else tm.flip(edge)
                w_out = timer.wires(net)
                load = w_out.load if w_out else 0.0
                # The inputs switch in the order they arrive. The output
                # moves on the one that first gives it its final value,
                # which is the earliest for a controlling edge and the
                # latest for the other, the way the gate itself decides.
                start, end = (m0, m1) if edge == tm.RISE else (m1, m0)
                env = dict((pin, start[pins[pin]]) for pin in cell.inputs)
                final = end[net]
                arriving = []
                for pin in cell.inputs:
                    n_in = pins[pin]
                    if n_in not in moved:
                        continue
                    t, s = arr(n_in, edge)
                    w = timer.wires(n_in)
                    e = w.to(inst + ":" + pin) if w else 0.0
                    arriving.append((t + e, tm.degrade(s, e), pin))
                arriving.sort()
                got = None
                for t, s, pin in arriving:
                    env[pin] = end[pins[pin]]
                    if cell_out(order, cell, env, out) == final:
                        dl = timer.cell(inst).delay(pin, out, eo, s, load)
                        got = (t + dl[0], dl[1])
                        break
        memo[key] = got
        return got

    out = []
    for m, d_net in zip(members, targets):
        row = {"flop": tm.norm(m), "moved": d_net in moved}
        if d_net in moved:
            w = timer.wires(d_net)
            e = w.to(tm.norm(m) + ":D") if w else 0.0
            for edge in (tm.RISE, tm.FALL):
                t, s = arr(d_net, edge)
                row["D_" + edge] = (t + e, tm.degrade(s, e))
            row["same_sense"] = bool(m1[d_net])
        out.append(row)
    return out


def run(json_out=None):
    cells, wrong = tm.load_timing()
    library = cl.read_libraries()
    report = rt.Report("timing")
    report.check("T01 every timing view is the bytes library_timing.json "
                 "pinned", not wrong and len(cells) >= 90,
                 "%d views%s" % (len(cells), "" if not wrong else
                                 ", wrong: %s" % wrong[:3]))
    own = own_check(library, cells)
    agree = sum(own[a]["pair_signs_agree"] for a in own)
    report.check("T02 on this project's rings the model and SPICE call the "
                 "same pair signs", agree == 16,
                 "%d of 16, spearman A %.3f C %.3f, model %+.1f%% A"
                 % (agree, own["A"]["spearman"], own["C"]["spearman"],
                    own["A"]["mean_offset_pct"]))

    base = os.path.join(rp.SHUTTLE, TARGET, TARGET)
    nl = rt.read_netlist(base + ".v")
    spef = tm.read_spef(base + ".spef")
    graph, loops, timer, rings = rings_of(nl, library, spef, cells)
    ev = rp.Evaluator(nl, library, graph, loops)
    res = rp.analyse(nl, library, rp.random.Random(rp.SEED))
    clocks = tm.clock_arrivals(timer)
    report.check("T03 the clock reaches every flop of the first target",
                 len(clocks) == len(ev.flops) == 296,
                 "%d of %d" % (len(clocks), len(ev.flops)))

    counters, unmoved = [], 0
    for k in res["counters"]:
        q_name = dict((f[0], ev.q_net(f)) for f in ev.flops)
        members = sorted(k["members"], key=lambda m: q_name[m])
        rows = []
        for v, ring in enumerate(k["rings_by_value"]):
            c = sum(((v >> i) & 1) << b
                    for i, b in enumerate(k["select_bits"]))
            label, cut, laps = rings[ring]
            bits = bit_paths(ev, timer, cut, c, members, laps["slew"])
            unmoved += sum(1 for b in bits if not b["moved"])
            rows.append({
                "value": v, "ring": ring, "label": label,
                "period_ns": round(laps["period_ns"], 5),
                "high_ns": round(laps["high_ns"], 5),
                "bits": [{"flop": b["flop"],
                          "q": tm.norm(q_name[m]),
                          "clk_ns": round(clocks[b["flop"]][0], 5),
                          "d_rise_ns": round(b["D_rise"][0], 5),
                          "d_fall_ns": round(b["D_fall"][0], 5),
                          "same_sense": b["same_sense"]}
                         for b, m in zip(bits, members) if b["moved"]],
            })
        counters.append({"id": k["id"], "select_bits": k["select_bits"],
                         "values": rows})
    report.check("T04 every ring edge reaches all 16 bits of the counter "
                 "that selects it", unmoved == 0 and len(counters) == 16,
                 "%d bit paths not moved" % unmoved)

    dff = cells["sky130_fd_sc_hd__dfxtp_1"]
    win = {}
    for kind in ("setup_rising", "hold_rising"):
        tabs = dff.checks[("D", kind)]
        win[kind] = dict((e, round(tabs[e + "_constraint"](0.1, 0.1), 5))
                         for e in ("rise", "fall"))
    periods = [r[2]["period_ns"] for r in rings]
    doc = {"schema": SCHEMA, "corner": tm.CORNER, "target": TARGET,
           "clock_port_slew_ns": 0.1, "own_chip_check": own,
           "rings": [{"label": lab, "period_ns": round(l["period_ns"], 5),
                      "high_ns": round(l["high_ns"], 5)}
                     for lab, _, l in rings],
           "flop_window_ns": win, "counters": counters,
           "summary": summarise(counters),
           "checks": report.to_json()}
    for name, ok, detail in report.checks:
        print("  %-4s %s  %s" % ("ok" if ok else "FAIL", name[:60],
                                 detail[:62]))
    print("  rings %.3f to %.3f ns, duty %.4f to %.4f" % (
        min(periods), max(periods),
        min(r[2]["duty"] for r in rings), max(r[2]["duty"] for r in rings)))
    sm = doc["summary"]
    print("  bits of a counter sample its ring %s of a period apart (min, "
          "median, max)" % sm["spread_over_period"])
    print("  %d of %d bit paths lose one phase of the ring"
          % (sm["bit_paths_one_phase_lost"], sm["bit_paths"]))
    if json_out:
        with open(json_out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
            fh.write("\n")
    return 1 if report.failures else 0


def verify_archive(path=ARCHIVE):
    """What CI can check without the inputs: the archive against itself."""
    with open(path) as fh:
        doc = json.load(fh)
    report = rt.Report("archive")
    report.check("V01 schema, target, and every recorded check passed",
                 doc.get("schema") == SCHEMA and doc.get("target") == TARGET
                 and all(c["pass"] for c in doc.get("checks", []))
                 and len(doc.get("checks", [])) == 4,
                 "%d checks" % len(doc.get("checks", [])))
    bad = []
    for arm, v in sorted(doc["own_chip_check"].items()):
        sm, ss = separations(v["model_MHz"]), separations(v["spice_MHz"])
        agree = sum((a > 0) == (b > 0) for a, b in zip(sm, ss))
        if agree != v["pair_signs_agree"] or abs(
                spearman(v["model_MHz"], v["spice_MHz"]) - v["spearman"]) \
                > 1e-4:
            bad.append(arm)
    report.check("V02 the own-chip comparison works out again from its "
                 "recorded frequencies", not bad, ", ".join(bad) or "A, C")
    shape = [len(doc["counters"])] + sorted(set(
        (len(k["values"]), len(r["bits"])) for k in doc["counters"]
        for r in k["values"]))
    report.check("V03 16 counters, 16 values each, 16 bits each",
                 shape == [16, (16, 16)], "%s" % shape)
    again = summarise(doc["counters"])
    report.check("V04 the summary works out again from the bit timings",
                 again == doc["summary"], "%s" % again)
    for name, ok, detail in report.checks:
        print("  %-4s %s  %s" % ("ok" if ok else "FAIL", name[:62],
                                 detail[:50]))
    return 1 if report.failures else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json")
    ap.add_argument("--verify-archive", action="store_true")
    a = ap.parse_args()
    if a.verify_archive:
        return verify_archive()
    return run(a.json)


if __name__ == "__main__":
    sys.exit(main())
