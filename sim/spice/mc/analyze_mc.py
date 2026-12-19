#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Mismatch of one ring from the 40-run Monte Carlo log."""
import math
import os
import re
import sys
from statistics import NormalDist, fmean, pstdev, stdev

HERE = os.path.dirname(os.path.abspath(__file__))
GONO = os.path.abspath(os.path.join(HERE, "..", "gono"))
DECK = os.path.join(HERE, "mc_matched.spice")


def read(path, name):
    return [float(v) for v in re.findall(
        r"^%s = ([0-9.eE+-]+)" % name, open(path).read(), re.M)]


def chi2_q(p, df):
    """Wilson-Hilferty"""
    a = 2.0 / (9.0 * df)
    return df * (1.0 - a + NormalDist().inv_cdf(p) * math.sqrt(a)) ** 3


def main(path):
    f = read(path, "f0")
    want = int(re.search(r"dowhile\s+mc_i\s*<\s*(\d+)", open(DECK).read()).group(1))
    if len(f) != want:
        print("ERROR: %d runs in %s, the deck asks for %d" % (len(f), path, want),
              file=sys.stderr)
        return 1
    df = len(f) - 1
    sd = stdev(f) / fmean(f) * 100
    lo = sd * math.sqrt(df / chi2_q(0.975, df))
    hi = sd * math.sqrt(df / chi2_q(0.025, df))
    nom = read(os.path.join(GONO, "macro_out.txt"), "f_b")[0]
    arm = read(os.path.join(HERE, "..", "..", "..", "dualarm", "build_current",
                            "dualarm_par_out.txt"), r"f\d+")
    layout = pstdev(arm) / fmean(arm) * 100

    print("runs                 %d" % len(f))
    print("mean                 %.2f MHz, nominal %.2f" % (fmean(f) / 1e6, nom / 1e6))
    print("mismatch of a ring   %.3f%%, 95%% interval %.3f%% to %.3f%%" % (sd, lo, hi))
    print("Arm A layout spread  %.3f%%, %.1f times that" % (layout, layout / sd))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else
                          os.path.join(HERE, "mc_out.txt")))
