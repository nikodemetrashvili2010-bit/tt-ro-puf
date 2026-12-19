#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Does the attacker have to fit the model on the victim?"""

import argparse
import csv
import math
import os
import random
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)

import compensation as cp   # noqa: E402  (SPEF features, solver, scoring)

CUR = os.path.join(PROJ, "dualarm", "build_current")
FIRST_SPEF = os.path.join(HERE, "first_build",
                          "tt_um_nikodemetrashvili20_ro_puf.nom.spef")
CUR_SPEF = os.path.join(CUR, "tt_um_nikodemetrashvili20_ro_puf.nom.spef")
FIRST_CSV = os.path.join(HERE, "gono_results.csv")
RC_CSV = os.path.join(HERE, "rc_validation.csv")
CUR_PAR = os.path.join(CUR, "dualarm_par_out.txt")

PAIRS = [(i, i + 1) for i in range(0, 16, 2)]
SIGMA_RING = 0.345
SIGMA_PAIR = SIGMA_RING * math.sqrt(2.0)
SEED = 20260814

WANT_C_SD = 1.739
WANT_C_LOO = 0.183
WANT_SLOPE_A = -4.93
WANT_SLOPE_B = -4.94
SLOPE_TOL = 0.02


def phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def demean(v):
    m = st.mean(v)
    return [x - m for x in v]


def predict(beta, cols, n):
    return demean([beta[0] + sum(b * col[i] for b, col in zip(beta[1:], cols))
                   for i in range(n)])


def resid_sd(pred, truth):
    return st.pstdev([t - p for t, p in zip(truth, pred)])


def pair_deltas(centred):
    return [centred[a] - centred[b] for a, b in PAIRS]


def guessed(d_hat, d_true):
    return sum(phi((1.0 if x > 0 else -1.0) * t / SIGMA_PAIR)
               for x, t in zip(d_hat, d_true))


def signs_agree(d_hat, d_true):
    return sum(1 for x, t in zip(d_hat, d_true) if (x > 0) == (t > 0))


def load():
    rows_a = list(csv.DictReader(open(FIRST_CSV)))
    fa = cp.spef_features(FIRST_SPEF, 32)
    fc = cp.spef_features(CUR_SPEF, 16)
    cur_rows = list(csv.DictReader(open(os.path.join(CUR,
                                                     "dualarm_positions.csv"))))
    for lbl, mine, want in (("A", [v[0] for v in fa],
                             [float(r["ring_cap_fF"]) for r in rows_a]),
                            ("C", [v[0] for v in fc],
                             [float(r["ring_cap_fF"]) for r in cur_rows])):
        bad = max(abs(m - w) for m, w in zip(mine, want))
        if bad > 0.011:
            raise SystemExit("build %s: recomputed ring capacitance is off by "
                             "%.4f fF, refusing to continue" % (lbl, bad))
    af = [float(r["freq_MHz"]) for r in rows_a]
    rc = {int(r["ro"]): float(r["rc_MHz"]) for r in csv.DictReader(open(RC_CSV))}
    cf = [rc[i] for i in range(16)]
    lump = {int(m.group(1)): float(m.group(2)) / 1e6 for m in
            re.finditer(r"^f(\d+)\s*=\s*([0-9.eE+-]+)", open(CUR_PAR).read(),
                        re.M)}
    bf = [lump[i] for i in range(16)]
    return dict(acap=[v[0] for v in fa], ares=[v[1] for v in fa], af=af,
                ccap=[v[0] for v in fc], cres=[v[1] for v in fc],
                bf=bf, cf=cf)


def report(d, out=print, seed=SEED):
    fail = []
    acap, ares, af = d["acap"], d["ares"], d["af"]
    ccap, cres = d["ccap"], d["cres"]
    ca, cb, cc = cp.centred(af), cp.centred(d["bf"]), cp.centred(d["cf"])

    out("Slopes.\n")
    out("  %-34s %12s %12s" % ("", "MHz/fF", "%/fF"))
    slopes = {}
    for lbl, cap, f, cen in (("A  first build, 32, lumped", acap, af, ca),
                             ("B  shipped build, 16, lumped", ccap, d["bf"], cb),
                             ("C  shipped build, 16, full RC", ccap, d["cf"], cc)):
        mhz = cp.ols([cap], f)[1]
        pct = cp.ols([cap], cen)[1]
        slopes[lbl[0]] = mhz
        out("  %-34s %12.4f %12.4f" % (lbl, mhz, pct))
    for who, want in (("A", WANT_SLOPE_A), ("B", WANT_SLOPE_B)):
        if abs(slopes[who] - want) > SLOPE_TOL:
            fail.append("build %s reads %.4f MHz/fF where Section 5 quotes %.2f"
                        % (who, slopes[who], want))
    out("\n  A and B agree to %.2f%%, the full RC build is %.1f%% steeper"
        % (abs(slopes["A"] - slopes["B"]) / abs(slopes["A"]) * 100,
           abs(slopes["C"] - slopes["A"]) / abs(slopes["A"]) * 100))

    bA = cp.ols([acap], ca)
    bAr = cp.ols([acap, ares], ca)
    bB = cp.ols([ccap], cb)
    bC = cp.ols([ccap], cc)
    bCr = cp.ols([ccap, cres], cc)

    out("\nTransfer onto C, the full RC frequencies of the shipped build.")
    out("Residual spread, how much of C's spread it removes, and the residual as")
    out("a multiple of the %.3f%% mismatch scale.\n" % SIGMA_RING)
    base_c = st.pstdev(cc)
    if abs(base_c - WANT_C_SD) > 0.002:
        fail.append("C's uncorrected spread reads %.4f%% where Section 6 reports "
                    "%.3f%%" % (base_c, WANT_C_SD))
    out("  %-54s %8s %9s %8s" % ("", "residual", "removed", "vs sigma"))
    out("  %-54s %7.4f%% %8s %7.1fx" % ("uncorrected", base_c, "--",
                                        base_c / SIGMA_RING))

    def line(label, r):
        out("  %-54s %7.4f%% %+8.1f%% %7.2fx"
            % (label, r, (1.0 - r / base_c) * 100.0, r / SIGMA_RING))
        return r

    line("model trained on A, cap only, never refitted",
         resid_sd(predict(bA, [ccap], 16), cc))
    line("model trained on A, cap and res, never refitted",
         resid_sd(predict(bAr, [ccap, cres], 16), cc))
    line("model trained on B, cap only, the victim's cheap model",
         resid_sd(predict(bB, [ccap], 16), cc))
    own = line("C's own leave-one-ring-out, Section 6",
               cp.loo_rms([ccap, cres], cc))
    if abs(own - WANT_C_LOO) > 0.002:
        fail.append("C's own leave-one-out residual reads %.4f%% where Section 6 "
                    "reports %.3f%%" % (own, WANT_C_LOO))

    out("\nTransfer the other way, onto A's 32 rings.\n")
    base_a = st.pstdev(ca)
    out("  %-54s %7.4f%% %8s %7.1fx" % ("uncorrected", base_a, "--",
                                        base_a / SIGMA_RING))
    for label, r in (("model trained on C, cap only, never refitted",
                      resid_sd(predict(bC, [acap], 32), ca)),
                     ("model trained on C, cap and res, never refitted",
                      resid_sd(predict(bCr, [acap, ares], 32), ca)),
                     ("A's own leave-one-ring-out, cap only",
                      cp.loo_rms([acap], ca))):
        out("  %-54s %7.4f%% %+8.1f%% %7.2fx"
            % (label, r, (1.0 - r / base_a) * 100.0, r / SIGMA_RING))

    out("\nResistance coefficient: %+.6f on A, %+.6f on C." % (bAr[2], bCr[2]))

    rnd = random.Random(seed)
    shuffled = ccap[:]
    rnd.shuffle(shuffled)
    r = resid_sd(predict(bA, [shuffled], 16), cc)
    out("\nControl, capacitances shuffled between rings, seed %d: leaves %.4f%%,"
        % (seed, r))
    out("%+.1f%% against doing nothing." % ((1.0 - r / base_c) * 100.0))

    out("\nThe eight bits. d_true is the full RC run, the rest never simulate")
    out("this layout.\n")
    d_true = pair_deltas(cc)
    cands = (("exact extraction and simulation, Section 7", d_true),
             ("model trained on build A, cap only",
              pair_deltas(predict(bA, [ccap], 16))),
             ("model trained on build A, cap and res",
              pair_deltas(predict(bAr, [ccap, cres], 16))),
             ("lumped model of the victim layout", pair_deltas(cb)),
             ("control, shuffled capacitances",
              pair_deltas(predict(bA, [shuffled], 16))))
    out("  pair  " + "".join("%11s" % n for n in
                             ("d_true", "A cap", "A cap+res", "lumped", "shuffled")))
    for i, (a, b) in enumerate(PAIRS):
        out("  %2d/%-2d " % (a, b)
            + "".join("%+10.4f%%" % v[1][i] for v in cands))
    out("")
    for label, dh in cands:
        out("  %-42s signs %d of 8   bits guessed %.2f of 8"
            % (label, signs_agree(dh, d_true), guessed(dh, d_true)))

    out("\nFitted on the first n rings of A, applied to C.\n")
    out("  %6s %10s %12s %8s %10s" % ("rings", "slope", "residual", "signs",
                                      "bits"))
    for n in (2, 3, 4, 8, 16, 32):
        b = cp.ols([acap[:n]], ca[:n])
        p = predict(b, [ccap], 16)
        dh = pair_deltas(p)
        out("  %6d %10.4f %11.4f%% %6d/8 %10.2f"
            % (n, b[1], resid_sd(p, cc), signs_agree(dh, d_true),
               guessed(dh, d_true)))

    removed_own = (1.0 - own / base_c) * 100.0
    removed_tr = (1.0 - resid_sd(predict(bA, [ccap], 16), cc) / base_c) * 100.0
    out("\nTransfer costs %.1f points of %.1f%% and no bits."
        % (removed_own - removed_tr, removed_own))
    return fail


def synth(n_a=32, n_c=16, slope=-5.0, drift=0.0, noise=0.0, seed=1):
    rnd = random.Random(seed)
    acap = [10.0 + 6.0 * rnd.random() for _ in range(n_a)]
    ccap = [10.0 + 6.0 * rnd.random() for _ in range(n_c)]
    ares = [20.0 + 40.0 * rnd.random() for _ in range(n_a)]
    cres = [20.0 + 40.0 * rnd.random() for _ in range(n_c)]
    af = [600.0 + slope * c + rnd.gauss(0, noise) for c in acap]
    cf = [600.0 + (slope + drift) * c + rnd.gauss(0, noise) for c in ccap]
    return dict(acap=acap, ares=ares, af=af, ccap=ccap, cres=cres,
                bf=cf[:], cf=cf)


def selftest():
    ok = True

    def bits(d, label):
        lines = []
        try:
            report(d, out=lines.append)
        except SystemExit:
            pass
        txt = "\n".join(lines)
        row = [ln for ln in txt.splitlines()
               if "model trained on build A, cap only" in ln][0]
        return int(row.split("signs")[1].split("of")[0]), float(row.split()[-3])

    s, _ = bits(synth(), "clean")
    print("  %s a shared slope transfers all eight signs (%d of 8)"
          % ("ok   " if s == 8 else "WRONG", s))
    ok &= s == 8

    s, _ = bits(synth(drift=-1.0), "drift")
    print("  %s a 20%% slope error changes no sign (%d of 8)"
          % ("ok   " if s == 8 else "WRONG", s))
    ok &= s == 8

    d = synth()
    rnd = random.Random(7)
    d["cf"] = [600.0 + rnd.gauss(0, 8.0) for _ in range(16)]
    d["bf"] = d["cf"][:]
    s, g = bits(d, "unrelated")
    print("  %s a target unrelated to capacitance falls to chance "
          "(%d of 8, %.2f bits guessed)"
          % ("ok   " if s <= 6 and g < 6.5 else "WRONG", s, g))
    ok &= s <= 6 and g < 6.5

    d = synth()
    d["acap"] = [c + 5.0 for c in d["acap"]]
    s2, _ = bits(d, "offset")
    hit = s2 == 8
    print("  %s a constant capacitance offset changes no sign, as recentring "
          "requires (%d of 8)" % ("ok   " if hit else "WRONG", s2))
    ok &= hit

    print("selftest: %s" % ("all four planted cases behaved" if ok
                            else "SOMETHING IS WRONG"))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true",
                    help="run the planted cases and exit; needs no SPEF, no PDK "
                         "and no ngspice")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()
    fail = report(load())
    if fail:
        print()
        for m in fail:
            print("FAIL: " + m)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
