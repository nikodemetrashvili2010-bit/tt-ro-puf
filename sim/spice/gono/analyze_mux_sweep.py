#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Acceptance test for the 32-to-1 selection path, hardware item 2."""

import argparse
import csv
import glob
import os
import re
import sys

T_START_NS = 8.0
TOGGLE_SLACK = 1

MAX_EROSION_PCT = 50.0


def read_raw(path):
    rows, names = [], None
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            try:
                rows.append([float(x) for x in parts])
            except ValueError:
                if names is None:
                    names = parts
    if not rows:
        raise ValueError("no numeric rows in %s" % path)
    ncol = len(rows[0])
    cols = list(zip(*[r for r in rows if len(r) == ncol]))
    t = list(cols[0])
    vectors = [list(cols[i]) for i in range(1, ncol, 2)]
    return t, vectors


def crossings(t, v, level, t0):
    out = []
    for i in range(1, len(v)):
        if t[i] < t0:
            continue
        a, b = v[i - 1], v[i]
        if (a < level <= b) or (a > level >= b):
            span = b - a
            frac = 0.0 if span == 0 else (level - a) / span
            out.append((t[i - 1] + frac * (t[i] - t[i - 1]), 1 if b > a else -1))
    return out


def deck_chain(directory, tag):
    path = os.path.join(directory, "mux_%s.spice" % tag)
    cells, chain = 0, ""
    if not os.path.isfile(path):
        return cells, chain
    for line in open(path, encoding="utf-8", errors="replace"):
        m = re.search(r'(\d+) cells', line)
        if m and not cells:
            cells = int(m.group(1))
        if line.startswith("* chain:"):
            chain = line.split(":", 1)[1].strip()
        if chain and cells:
            break
    return cells, chain


def median(xs):
    ys = sorted(xs)
    n = len(ys)
    if not n:
        return 0.0
    return ys[n // 2] if n % 2 else 0.5 * (ys[n // 2 - 1] + ys[n // 2])


def level_stats(xs):
    if len(xs) < 4:
        return 0.0, 0.0
    highs, lows = [], []
    for i in range(1, len(xs) - 2):
        width = xs[i + 1][0] - xs[i][0]
        (highs if xs[i][1] > 0 else lows).append(width)
    return (min(highs) if highs else 0.0), (min(lows) if lows else 0.0)


def edge_delay(src, dst):
    gaps = []
    for x in src[:-1]:
        later = [y for y in dst if y >= x]
        if later:
            gaps.append(later[0] - x)
    return median(gaps) if gaps else 0.0


def match_edges(rises_in, rises_out, t_end):
    if len(rises_in) < 4 or len(rises_out) < 2:
        return 0, [], 0.0, 0.0
    period = median([rises_in[i + 1] - rises_in[i] for i in range(len(rises_in) - 1)])
    delay = edge_delay(rises_in[:5], rises_out)
    tol = 0.25 * period
    judged, lost = 0, []
    for x in rises_in:
        if x + delay > t_end - 0.5 * period:
            continue
        judged += 1
        if not any(abs(y - (x + delay)) <= tol for y in rises_out):
            lost.append(x)
    return judged, lost, delay, period


def measure(t, vec, directory, tag):
    tap, sel, q = vec
    level = 0.5 * max(max(tap), max(sel))
    t0 = T_START_NS * 1e-9

    x_in, x_out, x_q = (crossings(t, tap, level, t0), crossings(t, sel, level, t0),
                        crossings(t, q, level, t0))
    r_in = [x for x, d in x_in if d > 0]
    r_out = [x for x, d in x_out if d > 0]
    f_in = [x for x, d in x_in if d < 0]
    f_out = [x for x, d in x_out if d < 0]

    hi_in, lo_in = level_stats(x_in)
    hi_out, lo_out = level_stats(x_out)
    judged, lost, delay, period = match_edges(r_in, r_out, t[-1])
    cells, chain = deck_chain(directory, tag)

    return dict(tag=tag, n_in=judged, n_out=judged - len(lost),
                n_tog=len([x for x, d in x_q if d > 0]),
                hi_in=hi_in, lo_in=lo_in, hi_out=hi_out, lo_out=lo_out,
                rise=edge_delay(r_in, r_out), fall=edge_delay(f_in, f_out),
                delay=delay, period=period, lost=lost, raw_out=len(x_out),
                cells=cells, chain=chain)


def deck_corner(decks):
    names = {"ff": "fast", "tt": "typical", "ss": "slow"}
    for deck in decks:
        for line in open(deck, encoding="utf-8", errors="replace"):
            m = re.match(r'\.lib\s+\S+\s+(\w+)\s*$', line)
            if m:
                return names.get(m.group(1), m.group(1))
    return "fast"


def report(opens, controls, csv_path=None, corner="fast"):
    failures = []
    print("selection path, %s corner" % corner)
    print()
    print("  osc   judged  matched  flop rises   rise    fall   asym   high    low")
    for r in opens:
        print("  %-5s %6d %8d %11d  %5.0f  %6.0f %6.0f %6.0f %6.0f"
              % (r["tag"], r["n_in"], r["n_out"], r["n_tog"],
                 r["rise"] * 1e12, r["fall"] * 1e12,
                 (r["fall"] - r["rise"]) * 1e12,
                 r["hi_out"] * 1e12, r["lo_out"] * 1e12))
        if r["lost"]:
            failures.append("%s: the selector lost %d %s, at %s ns"
                            % (r["tag"], len(r["lost"]),
                               "edge" if len(r["lost"]) == 1 else "edges",
                               ", ".join("%.2f" % (x * 1e9) for x in r["lost"])))
        expect = r["n_out"] // 2
        if abs(r["n_tog"] - expect) > TOGGLE_SLACK:
            failures.append("%s: %d edges at sel_ro should give %d flop rises, got %d"
                            % (r["tag"], r["n_out"], expect, r["n_tog"]))
        if r["hi_in"] and 100.0 * (1 - r["hi_out"] / r["hi_in"]) > MAX_EROSION_PCT:
            failures.append("%s: the high level fell from %.0f ps to %.0f ps, %.0f%% gone"
                            % (r["tag"], r["hi_in"] * 1e12, r["hi_out"] * 1e12,
                               100.0 * (1 - r["hi_out"] / r["hi_in"])))

    if opens:
        taps_hi = sorted(set("%.0f" % (r["hi_in"] * 1e12) for r in opens))
        taps_lo = sorted(set("%.0f" % (r["lo_in"] * 1e12) for r in opens))
        print()
        print("at the tap, the same ring in every deck: high %s ps, low %s ps"
              % ("/".join(taps_hi), "/".join(taps_lo)))

        asym = [(r["fall"] - r["rise"]) * 1e12 for r in opens]
        print("rise-to-fall asymmetry across the %d paths: %.0f ps to %.0f ps"
              % (len(opens), min(asym), max(asym)))
        print("so the high level changes by that much and the low by the opposite")

        shrink = [r["tag"] for r in opens if r["fall"] < r["rise"]]
        if shrink:
            print("paths whose fall beats their rise, so the high SHRINKS: %s"
                  % ", ".join(shrink))
            print("  the boundary sweep was run on the largest lengthening, not on "
                  "these; the worst case for a short pulse is here")
        else:
            print("no path has its fall arriving sooner than its rise, so no path "
                  "shortens a high level")

        worst_hi = min(opens, key=lambda r: r["hi_out"])
        worst_lo = min(opens, key=lambda r: r["lo_out"])
        print("narrowest high at sel_ro: %.0f ps on %s. narrowest low: %.0f ps on %s"
              % (worst_hi["hi_out"] * 1e12, worst_hi["tag"],
                 worst_lo["lo_out"] * 1e12, worst_lo["tag"]))
        delays = [r["rise"] * 1e12 for r in opens]
        print("rise delay: %.0f ps to %.0f ps, a spread of %.0f ps"
              % (min(delays), max(delays), max(delays) - min(delays)))

    if controls:
        live = [r["tag"] for r in controls if r["raw_out"] > 0]
        print()
        print("blocked controls: %d of %d silent" % (len(controls) - len(live), len(controls)))
        if live:
            failures.append("controls that should have been silent produced edges: %s"
                            % ", ".join(live))
    else:
        print()
        print("no blocked controls in this directory; rerun the generator with --control")

    if csv_path and opens:
        with open(csv_path, "w", newline="\n", encoding="utf-8") as fh:
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(["osc", "cells", "rise_delay_ps", "fall_delay_ps",
                        "asymmetry_ps", "tap_high_ps", "sel_high_ps",
                        "tap_low_ps", "sel_low_ps", "edges_judged",
                        "edges_matched", "flop_rises", "chain"])
            for r in opens:
                w.writerow([r["tag"], r["cells"],
                            "%.0f" % (r["rise"] * 1e12), "%.0f" % (r["fall"] * 1e12),
                            "%.0f" % ((r["fall"] - r["rise"]) * 1e12),
                            "%.0f" % (r["hi_in"] * 1e12), "%.0f" % (r["hi_out"] * 1e12),
                            "%.0f" % (r["lo_in"] * 1e12), "%.0f" % (r["lo_out"] * 1e12),
                            r["n_in"], r["n_out"], r["n_tog"], r["chain"]])
        print()
        print("wrote %s" % csv_path)

    print()
    if failures:
        print("FAIL, %d problems" % len(failures))
        for f in failures:
            print("  " + f)
        return 1
    print("PASS: every oscillator's edges survive the selector and reach the counter")
    return 0


def _synth_deck(d, tag, vdd, period, rise_d, fall_d, lose=False):
    step = 2e-12
    n = int(24e-9 / step)
    t = [i * step for i in range(n)]
    highs, k = [], 0
    while 2e-9 + k * period < 22e-9:
        r = 2e-9 + k * period
        highs.append((r, r + 0.5 * period))
        k += 1
    sel_highs = [(r + rise_d, f + fall_d) for i, (r, f) in enumerate(highs)
                 if not (lose and i == len(highs) // 2)]

    def sample(hs):
        out, j = [], 0
        for x in t:
            while j < len(hs) and x >= hs[j][1]:
                j += 1
            out.append(vdd if j < len(hs) and hs[j][0] <= x else 0.0)
        return out

    tap, sel = sample(highs), sample(sel_highs)
    q, lvl, j = [], 0.0, 0
    for x in t:
        while j < len(sel_highs) and x >= sel_highs[j][0]:
            lvl = vdd - lvl
            j += 1
        q.append(lvl)

    with open(os.path.join(d, "mux_%s.spice" % tag), "w", newline="\n") as fh:
        fh.write("* --- selector path for oscillator %s, 5 cells, open path ---\n" % tag)
        fh.write("* chain: synthetic\n")
    with open(os.path.join(d, "mux_%s.raw.txt" % tag), "w", newline="\n") as fh:
        fh.write("time v(b_out) time v(sel_ro) time v(q)\n")
        for i in range(n):
            fh.write("%.6e %.6e %.6e %.6e %.6e %.6e\n"
                     % (t[i], tap[i], t[i], sel[i], t[i], q[i]))


def selftest():
    import io
    import shutil
    import tempfile

    vdd, period = 1.95, 1.122e-9
    ok = True

    def run(label, build, expect_fail, check):
        nonlocal ok
        d = tempfile.mkdtemp(prefix="muxselftest.")
        try:
            build(d)
            opens = []
            for p in sorted(glob.glob(os.path.join(d, "mux_*.raw.txt"))):
                tag = os.path.basename(p)[4:-8]
                t, vec = read_raw(p)
                opens.append(measure(t, vec, d, tag))
            buf, keep = io.StringIO(), sys.stdout
            sys.stdout = buf
            try:
                rc = report(opens, [])
            finally:
                sys.stdout = keep
            text = buf.getvalue()
            good = ((rc != 0) == expect_fail) and check(opens, text)
            print("  %-56s %s" % (label, "ok" if good else "MISSED"))
            if not good:
                ok = False
                print(text)
        finally:
            shutil.rmtree(d, ignore_errors=True)

    print("self-test of analyze_mux_sweep")

    def grows(d):
        _synth_deck(d, "B15", vdd, period, 0.360e-9, 0.541e-9)
    run("a path that lengthens its high is not called erosion", grows,
        expect_fail=False,
        check=lambda o, text: (o[0]["hi_out"] > o[0]["hi_in"]
                               and o[0]["lo_out"] < o[0]["lo_in"]
                               and "no path shortens a high level" in text))

    def shrinks(d):
        _synth_deck(d, "X00", vdd, period, 0.360e-9, 0.240e-9)
    run("a path that really does shorten its high is named", shrinks,
        expect_fail=False,
        check=lambda o, text: "the high SHRINKS: X00" in text)

    def dropped(d):
        _synth_deck(d, "X01", vdd, period, 0.360e-9, 0.541e-9, lose=True)
    run("a swallowed edge in mid-run still fails", dropped, expect_fail=True,
        check=lambda o, text: "the selector lost" in text)

    print("self-test %s" % ("passed" if ok else "FAILED"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", nargs="?")
    ap.add_argument("--csv", help="write the derived per-oscillator record here")
    ap.add_argument("--selftest", action="store_true",
                    help="run the planted-fault checks and exit")
    args = ap.parse_args()

    if args.selftest:
        return selftest()
    if not args.directory:
        ap.error("give a sweep directory, or --selftest")

    files = sorted(glob.glob(os.path.join(args.directory, "mux_*.raw.txt")))
    if not files:
        raise SystemExit("no mux_*.raw.txt in %s; run the decks first" % args.directory)

    decks = sorted(glob.glob(os.path.join(args.directory, "mux_*.spice")))
    decks = [d for d in decks if not os.path.basename(d).startswith("portable_")]
    have = {os.path.basename(f)[:-8] for f in files}
    short = [os.path.basename(d)[:-6] for d in decks
             if os.path.basename(d)[:-6] not in have]
    print("paths: %d result file(s), %d deck(s)" % (len(files), len(decks)))
    if short:
        print("FAIL: %d of %d decks have no result: %s"
              % (len(short), len(decks), ", ".join(short)))
        return 1

    opens, controls = [], []
    for path in files:
        tag = os.path.basename(path)[4:-8]
        t, vec = read_raw(path)
        if len(vec) < 3:
            raise SystemExit("%s: expected three saved vectors, found %d"
                             % (tag, len(vec)))
        row = measure(t, vec, args.directory, tag)
        (controls if tag.startswith("ctl") else opens).append(row)

    return report(opens, controls, args.csv, deck_corner(decks))


if __name__ == "__main__":
    sys.exit(main())
