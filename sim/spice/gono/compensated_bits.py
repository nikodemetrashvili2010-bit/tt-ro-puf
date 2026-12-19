#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""If the layout term can be subtracted, do the bits come back?"""

import csv
import math
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)

import compensation as cp  # noqa: E402  (SPEF features and the solver, reused)

PAIRS = [(i, i + 1) for i in range(0, 16, 2)]
NRO = 16
SIGMA_RING = 0.345
SIGMA_LO, SIGMA_HI = 0.237, 0.438

WANT_BASE = 1.739
WANT_LOO = 0.183


def phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def hbin(p):
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def rms(v):
    return math.sqrt(sum(x * x for x in v) / len(v))


def loo_residuals(cols, y):
    out = []
    for h in range(len(y)):
        b = cp.ols(cols, y, [i for i in range(len(y)) if i != h])
        out.append(y[h] - (b[0] + sum(bi * c[h] for bi, c in zip(b[1:], cols))))
    return out


def full_residuals(cols, y):
    b = cp.ols(cols, y)
    return [y[i] - (b[0] + sum(bi * c[i] for bi, c in zip(b[1:], cols)))
            for i in range(len(y))]


def score(resid, sigma):
    sp = sigma * math.sqrt(2.0)
    rows = []
    for a, b in PAIRS:
        d = resid[a] - resid[b]
        p = phi(d / sp)
        rows.append((d, abs(d) / sp, hbin(p), max(p, 1 - p)))
    return rows


def totals(rows):
    return (sum(r[2] for r in rows),
            sum(r[3] for r in rows),
            sum(1 for r in rows if r[2] < 0.01))


def main():
    feats = cp.spef_features(cp.CUR_SPEF, NRO)
    C = [f[0] for f in feats]
    R = [f[1] for f in feats]
    _, _, f_rc = cp.read_rc()
    y = cp.centred(f_rc)

    base = st.pstdev(y)
    loo = loo_residuals([C, R], y)
    full = full_residuals([C, R], y)

    if abs(base - WANT_BASE) > 0.001 or abs(rms(loo) - WANT_LOO) > 0.001:
        raise SystemExit("inputs moved: uncorrected %.4f%% (want %.3f), "
                         "leave-one-out %.4f%% (want %.3f)"
                         % (base, WANT_BASE, rms(loo), WANT_LOO))

    print("Predicted layout term taken out, mismatch %.3f%% a ring.\n" % SIGMA_RING)

    un = score(y, SIGMA_RING)
    lo = score(loo, SIGMA_RING)

    print("  pair    uncompensated   compensated    sigma    entropy     called")
    for (a, b), u, c in zip(PAIRS, un, lo):
        print("  %2d/%-2d    %+8.3f%%      %+8.3f%%   %6.2f   %7.3f    %5.1f%%%s"
              % (a, b, u[0], c[0], c[1], c[2], c[3] * 100,
                 "   sign flips" if (u[0] > 0) != (c[0] > 0) else ""))

    flips = sum(1 for u, c in zip(un, lo) if (u[0] > 0) != (c[0] > 0))
    e_un, a_un, f_un = totals(un)
    e_lo, a_lo, f_lo = totals(lo)
    e_fu, a_fu, f_fu = totals(score(full, SIGMA_RING))

    print("\n  signs that flip: %d of 8\n" % flips)
    print("                                 residual   entropy    called   fixed")
    print("  uncompensated                   %6.3f%%   %4.2f/8   %5.2f/8   %d of 8"
          % (base, e_un, a_un, f_un))
    print("  compensated, leave-one-out      %6.3f%%   %4.2f/8   %5.2f/8   %d of 8"
          % (rms(loo), e_lo, a_lo, f_lo))
    print("  compensated, full 16-ring fit   %6.3f%%   %4.2f/8   %5.2f/8   %d of 8"
          % (rms(full), e_fu, a_fu, f_fu))
    print("  a coin flip                          --   8.00/8    4.00/8   0 of 8")

    print("\n  mismatch a ring  uncompensated      compensated")
    print("                   entropy  called    entropy  called")
    for s in (SIGMA_LO, SIGMA_RING, SIGMA_HI, 2 * SIGMA_RING):
        eu, au, _ = totals(score(y, s))
        ec, ac, _ = totals(score(loo, s))
        print("     %.3f%%        %4.2f/8   %4.2f/8    %4.2f/8   %4.2f/8"
              % (s, eu, au, ec, ac))

    print("\n  corrector                  residual   entropy    called")
    for label, cols in (("ring capacitance", [C]),
                        ("capacitance and resistance", [C, R])):
        r = loo_residuals(cols, y)
        e, a, _ = totals(score(r, SIGMA_RING))
        print("  %-26s  %6.3f%%   %4.2f/8   %5.2f/8" % (label, rms(r), e, a))


if __name__ == "__main__":
    main()
