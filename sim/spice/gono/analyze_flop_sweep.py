#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Check the flop-level ring-stop sweep from gen_flop_sweep.py."""

import argparse
import glob
import os
import sys

VDD = 1.8
TH = VDD / 2.0
LO = 0.2 * VDD
HI = 0.8 * VDD


def set_vdd(v):
    global VDD, TH, LO, HI
    VDD, TH, LO, HI = v, v / 2.0, 0.2 * v, 0.8 * v


def load(path):
    t, v = [], []
    for line in open(path):
        p = line.split()
        if len(p) < 2:
            continue
        try:
            a, b = float(p[0]), float(p[1])
        except ValueError:
            continue
        t.append(a)
        v.append(b)
    return t, v


def count_toggles(t, v, t0=1.5e-9):
    n, above = 0, None
    for ti, vi in zip(t, v):
        if ti < t0:
            continue
        a = vi > TH
        if above is None:
            above = a
            continue
        if a != above:
            n += 1
            above = a
    return n


def tail_state(t, v, tail_ns):
    t_end = t[-1]
    start = t_end - tail_ns * 1e-9
    tail = [vi for ti, vi in zip(t, v) if ti >= start]
    if not tail:
        return 1.0, v[-1], min(abs(v[-1]), abs(v[-1] - VDD))
    in_band = sum(1 for vi in tail if LO < vi < HI)
    final = sum(tail[-50:]) / len(tail[-50:])
    rail = min(abs(final - 0.0), abs(final - VDD))
    return in_band / len(tail), final, rail


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("sweep_dir")
    ap.add_argument("--tail-ns", type=float, default=2.0,
                    help="window at the end of the run to test for a settled rail")
    ap.add_argument("--vdd", type=float, default=1.8,
                    help="supply of the swept corner (1.6 for ss, 1.95 for ff)")
    args = ap.parse_args(argv)
    set_vdd(args.vdd)

    files = sorted(glob.glob(os.path.join(args.sweep_dir, "flop_*.raw.txt")))
    if not files:
        print("error: no flop_*.raw.txt in %s" % args.sweep_dir, file=sys.stderr)
        return 2

    decks = [d for d in glob.glob(os.path.join(args.sweep_dir, "flop_*.spice"))
             if not os.path.basename(d).startswith("portable_")]
    expected = len(decks)
    print("phases: %d result file(s), %d deck(s) in %s"
          % (len(files), expected, args.sweep_dir))
    if expected and len(files) != expected:
        missing = sorted(set(os.path.basename(d)[:-6] for d in decks)
                         - set(os.path.basename(f)[:-8] for f in files))
        print("FAIL: %d of %d phases have no result: %s"
              % (expected - len(files), expected, ", ".join(missing[:8])))
        return 1

    counts, unsettled = [], 0
    for path in files:
        t, v = load(path)
        if len(t) < 100:
            print("%s: too little data, skipped" % os.path.basename(path))
            unsettled += 1
            continue
        n = count_toggles(t, v)
        frac_band, final, rail = tail_state(t, v, args.tail_ns)
        settled = frac_band < 0.01 and rail < 0.05 * VDD
        counts.append(n)
        if not settled:
            unsettled += 1
        print("%s: %3d toggles, final q=%.3f V (%s), tail-in-band %.2f%%  %s"
              % (os.path.basename(path), n, final, "HIGH" if final > TH else "LOW",
                 100 * frac_band, "settled" if settled else "NOT-SETTLED"))

    print()
    if not counts:
        print("FAIL: no usable phases")
        return 1

    steps = [b - a for a, b in zip(counts, counts[1:])]
    bad = [(i, d) for i, d in enumerate(steps) if d < 0 or d > 1]
    print("counted toggles across phases: min %d, max %d, spread %d"
          % (min(counts), max(counts), max(counts) - min(counts)))
    print("per-step changes: %s"
          % ", ".join("%+d" % d for d in sorted(set(steps))) if steps else "n/a")
    print("monotonic in unit steps: %s" % ("yes" if not bad else "NO"))

    if unsettled == 0 and not bad:
        print("PASS: every enable-fall phase settled to a clean rail, and the "
              "captured count only ever steps up by one as the fall moves later")
        return 0
    if bad:
        print("FAIL: %d phase transition(s) changed the count by more than one "
              "edge or went backwards: %s"
              % (len(bad), ", ".join("phase %d->%d: %+d" % (i, i + 1, d) for i, d in bad[:6])))
    if unsettled:
        print("FAIL: %d phase(s) did not settle to a rail" % unsettled)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
