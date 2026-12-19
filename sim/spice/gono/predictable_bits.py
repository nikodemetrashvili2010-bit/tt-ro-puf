#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""How many response bits does the design database already decide?"""

import argparse
import csv
import math
import os
import re
import statistics as st

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
PAR = os.path.join(PROJ, "dualarm", "build_current", "dualarm_par_out.txt")
RC = os.path.join(HERE, "rc_validation.csv")

PAIRS = [(i, i + 1) for i in range(0, 16, 2)]
SIGMA_RING = 0.345
SIGMA_LO, SIGMA_HI = 0.237, 0.438


def phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def hbin(p):
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def lumped(path=PAR):
    d = {int(m.group(1)): float(m.group(2)) / 1e6 for m in
         re.finditer(r"^f(\d+)\s*=\s*([0-9.eE+-]+)", open(path).read(), re.M)}
    return [d[i] for i in sorted(d)]


def rc(path=RC):
    rows = {int(r["ro"]): float(r["rc_MHz"]) for r in csv.DictReader(open(path))}
    return [rows[i] for i in sorted(rows)]


def deltas(f):
    m = st.mean(f)
    return [(f[a] - f[b]) / m * 100.0 for a, b in PAIRS]


def score(dl, sigma_ring):
    sp = sigma_ring * math.sqrt(2.0)
    out = []
    for d in dl:
        p = phi(d / sp)
        out.append((d, p, hbin(p), max(p, 1 - p)))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--par", default=PAR, help="lumped ngspice log, f0..f15")
    ap.add_argument("--rc", default=RC,
                    help="distributed-RC table, rc_MHz column")
    args = ap.parse_args(argv)
    fl, fr = lumped(args.par), rc(args.rc)
    dl, dr = deltas(fl), deltas(fr)

    print("Eight adjacent pairs, separation in percent of the arm mean.\n")
    print("  pair    lumped     full RC    |delta|/sigma   entropy   called")
    agree = 0
    for (a, b), d1, d2, (_, _, h, acc) in zip(PAIRS, dl, dr, score(dr, SIGMA_RING)):
        same = (d1 > 0) == (d2 > 0)
        agree += same
        print("  %2d/%-2d %+8.3f%%  %+8.3f%%   %10.1f   %7.3f   %6.1f%%%s"
              % (a, b, d1, d2, abs(d2) / (SIGMA_RING * math.sqrt(2)), h,
                 acc * 100, "" if same else "   sign differs"))

    rows = score(dr, SIGMA_RING)
    print("\n  same sign from both models: %d of 8" % agree)
    print("\nAt %.3f%% mismatch a ring:" % SIGMA_RING)
    print("  entropy across dies        %.2f bits of 8" % sum(r[2] for r in rows))
    print("  bits under 0.01            %d of 8" % sum(1 for r in rows if r[2] < 0.01))
    print("  called from public files   %.2f of 8" % sum(r[3] for r in rows))

    hi, lo = score(dr, SIGMA_HI), score(dr, SIGMA_LO)
    print("  from %.3f%% to %.3f%%: %.2f to %.2f bits, %.2f to %.2f called"
          % (SIGMA_LO, SIGMA_HI, sum(r[2] for r in lo), sum(r[2] for r in hi),
             sum(r[3] for r in lo), sum(r[3] for r in hi)))


if __name__ == "__main__":
    main()
