#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Read the mismatch boundary logs and say, per draw, where the count
steps and whether anything other than a clean n or n+1 happened."""
import json, sys, collections

rows = [json.loads(l) for f in sys.argv[1:] for l in open(f) if l.strip()]
runs = [r for r in rows if "count" in r]
by = collections.defaultdict(list)
for r in runs:
    by[(r["corner"], r["k"], r["seed"])].append(r)
print("decks", len(runs), "draws", len(by))
allok = True
fmt = lambda x: "none" if x is None else "%.0f" % x
for key in sorted(by):
    rs = sorted(by[key], key=lambda r: r["en_fall_ns"])
    counts = sorted(set(r["count"] for r in rs))
    lo = max((r for r in rs if r["count"] == counts[0]),
             key=lambda r: r["en_fall_ns"])
    hi = min((r for r in rs if r["count"] == counts[-1]),
             key=lambda r: r["en_fall_ns"])
    mono = all(a["count"] <= b["count"] for a, b in zip(rs, rs[1:]))
    two = len(counts) == 2 and counts[1] - counts[0] == 1
    clean = all(r["settled"] and r["ripple_ok"] and r["final_ok"]
                and r["half_ok"] for r in rs)
    ok = two and mono and clean
    allok &= ok
    width = (hi["en_fall_ns"] - lo["en_fall_ns"]) * 1e3
    print("%s k%g seed %3d: %2d decks, counts %s, step inside %.1f ps at "
          "%.4f ns" % (key[0], key[1], key[2], len(rs), counts, width,
                       lo["en_fall_ns"]))
    print("    last tap high %s -> %s ps, at the flop %s -> %s ps; "
          "largest runt q0 %.3f q1 %.3f of the supply; slowest settle "
          "%.0f ps after the fall; %s" % (
              fmt(lo["tap_last_high_ps"]), fmt(hi["tap_last_high_ps"]),
              fmt(lo["sel_last_high_ps"]), fmt(hi["sel_last_high_ps"]),
              max(r["q0_runt_peak"] for r in rs),
              max(r["q1_runt_peak"] for r in rs),
              max(r["settle_after_fall_ps"] for r in rs),
              "OK" if ok else "LOOK"))
print("ALL OK" if allok else "SOMETHING TO LOOK AT")
errs = [r for r in rows if "error" in r]
if errs:
    print("errors", errs)
