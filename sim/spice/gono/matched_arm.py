#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Does matching remove the exploitable structure or only shrink it?"""

import argparse
import csv
import math
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)

import analyze_instance as inst   # noqa: E402  (log reader and Pearson, reused)
import compensation as cp       # noqa: E402  (the solver and the scoring, reused)

NRO = 16
PAIRS = [(i, i + 1) for i in range(0, NRO, 2)]
SIGMA_RING = 0.345
SIGMA_LO, SIGMA_HI = 0.237, 0.438

CORNERS = ("tt", "ss", "ff")
LOGS = {"tt": "armb_instances_out.txt",
        "ss": "armb_instances_ss_out.txt",
        "ff": "armb_instances_ff_out.txt"}
DEF = os.path.join(PROJ, "dualarm", "build_current",
                   "tt_um_nikodemetrashvili20_ro_puf.def")
PARASITICS = os.path.join(HERE, "instance_parasitics.csv")

WANT_PTP = {"tt": 0.0025, "ss": 0.0001, "ff": 0.0009}
PTP_TOL = 0.0002

ARM_A_SD = 1.739
ARM_A_LOO = 0.183
ARM_A_ENTROPY = 2.32
ARM_A_GUESSED = 7.21

REL = os.path.join(PROJ, "dualarm", "build_armc")
BUILDS = {
    "baseline": dict(logs=HERE, defn=DEF, parasitics=PARASITICS,
                     want_ptp=WANT_PTP, entropy=ARM_A_ENTROPY,
                     guessed=ARM_A_GUESSED, fixed=4),
    "release": dict(logs=os.path.join(HERE, "armb3"),
                    defn=os.path.join(REL, os.path.basename(DEF)),
                    parasitics=os.path.join(HERE, "armb3",
                                            "instance_parasitics.csv"),
                    want_ptp={"tt": 0.0033, "ss": 0.0001, "ff": 0.0019},
                    entropy=1.86, guessed=7.39, fixed=4,
                    spef=os.path.join(
                        REL, "tt_um_nikodemetrashvili20_ro_puf.nom.spef"),
                    rc=os.path.join(HERE, "rc_validation_3arm.csv")),
}


def phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def hbin(p):
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def t_two_sided(r, n):
    if abs(r) >= 1.0:
        return 0.0
    df = n - 2
    t = abs(r) * math.sqrt(df / (1.0 - r * r))
    x = df / (df + t * t)
    return betainc(0.5 * df, 0.5, x)


def betainc(a, b, x):
    if x <= 0.0:
        return 0.0
    if x >= 1.0:
        return 1.0
    lbeta = (math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
             + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1.0) / (a + b + 2.0):
        return math.exp(lbeta) * _cf(a, b, x) / a
    return 1.0 - math.exp(
        math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
        + b * math.log1p(-x) + a * math.log(x)) * _cf(b, a, 1.0 - x) / b


def _cf(a, b, x, itmax=300, eps=3e-16):
    tiny = 1e-300
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c, d = 1.0, 1.0 - qab * x / qap
    if abs(d) < tiny:
        d = tiny
    d = 1.0 / d
    h = d
    for m in range(1, itmax + 1):
        m2 = 2 * m
        for num in (m * (b - m) * x / ((qam + m2) * (a + m2)),
                    -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1.0 + num * d
            if abs(d) < tiny:
                d = tiny
            c = 1.0 + num / c
            if abs(c) < tiny:
                c = tiny
            d = 1.0 / d
            h *= d * c
        if abs(d * c - 1.0) < eps:
            break
    return h


def holm(pairs):
    order = sorted(pairs, key=lambda kv: kv[1])
    out, running = [], 0.0
    for i, (label, p) in enumerate(order):
        adj = min(1.0, max(running, p * (len(order) - i)))
        running = adj
        out.append((label, p, adj))
    return out


def macro_positions(path):
    pos = {}
    for line in open(path):
        t = line.split()
        if len(t) < 8 or t[0] != "-" or not t[1].startswith("u_rob"):
            continue
        if t[2] != "ro_macro_hard":
            continue
        i = t.index("(")
        pos[int(t[1][5:])] = (int(t[i + 1]) / 1000.0, int(t[i + 2]) / 1000.0)
    if sorted(pos) != list(range(NRO)):
        raise SystemExit("the DEF does not hold sixteen hardened instances, "
                         "found %d" % len(pos))
    return pos


def read_corner(corner, logs=HERE):
    vals = inst.read_log(os.path.join(logs, LOGS[corner]))
    missing = [k for k in range(NRO) if "f_k%02d" % k not in vals]
    if missing or "f_r" not in vals:
        raise SystemExit("%s log is missing %d of the eighteen frequencies; a "
                         "ring that did not oscillate is absent from the log "
                         "rather than zero" % (corner, len(missing) + 1))
    f = [vals["f_k%02d" % k] / 1e6 for k in range(NRO)]
    return f, vals["f_r"] / 1e6, vals["f_c"] / 1e6


def by_period(logs, corner):
    vals = inst.read_log(os.path.join(logs, LOGS[corner]))
    return ([20.0 / vals["tp_k%02d" % k] for k in range(NRO)],
            [vals["f_k%02d" % k] for k in range(NRO)])


def arm_a_loo(spef, rc):
    feats = cp.spef_features(spef, NRO)
    rows = list(csv.DictReader(open(rc, newline="")))
    if [int(r["ro"]) for r in rows] != list(range(NRO)):
        raise SystemExit("%s does not list rings 0 to 15 in order" % rc)
    worst = max(abs(f[0] - float(r["ring_cap_fF"]))
                for f, r in zip(feats, rows))
    if worst > 0.011:
        raise SystemExit("the SPEF's loop capacitance is %.4f fF off the RC "
                         "table, so these are not the same nets" % worst)
    c = cp.centred([float(r["rc_MHz"]) for r in rows])
    cols = [[f[0] for f in feats], [f[1] for f in feats]]
    return (1.0 - cp.loo_rms(cols, c) / st.pstdev(c)) * 100.0


def baseline_correlations(ouc, cent, out):
    out("\nOutput route capacitance against frequency.\n")
    raw = []
    for c in CORNERS:
        r = inst.pearson(ouc, cent[c])
        raw.append(("output capacitance against frequency at %s" % c,
                    t_two_sided(r, NRO)))
        out("  %-46s r = %+.3f, p = %.3f"
            % ("output capacitance against frequency at %s" % c, r,
               t_two_sided(r, NRO)))
    out("")
    for label, p, adj in holm(raw):
        out("  %-46s Holm-adjusted = %.3f%s"
            % (label, adj, "" if adj >= 0.05 else "   SIGNIFICANT"))


def release_correlations(enc, ouc, cent, rel, out):
    fail = []
    out("\nRoute capacitance against frequency.\n")
    raw, r_en = [], {}
    for name, xs in (("enable", enc), ("output", ouc)):
        for c in CORNERS:
            r = inst.pearson(xs, cent[c])
            if name == "enable":
                r_en[c] = r
            label = "%s capacitance against frequency at %s" % (name, c)
            raw.append((label, t_two_sided(r, NRO)))
            out("  %-46s r = %+.3f, p = %.4f"
                % (label, r, t_two_sided(r, NRO)))
    out("")
    sig = []
    for label, p, adj in holm(raw):
        out("  %-46s Holm-adjusted = %.4f%s"
            % (label, adj, "" if adj >= 0.05 else "   SIGNIFICANT"))
        if adj < 0.05:
            sig.append(label)
    want = ["enable capacitance against frequency at tt"]
    if sig != want:
        fail.append("the significant correlations are %s, where the text "
                    "below is written for the enable route at tt alone"
                    % (", ".join(sig) or "none"))
    slope = r_en["tt"] * st.pstdev(cent["tt"]) / st.pstdev(enc) * 1e4
    out("\n  enable route at tt: %.1f ppm a fF. The tt deck again, by"
        % abs(slope))
    out("  armb_residual.py:")
    for line in rel.get("tol_lines", []):
        out("  " + line)
    return fail


def tolerance_runs():
    import armb_residual as ar
    sink = []
    res = ar.cmd_report(out=sink.append)
    w, g = res["win"], res["gaps"]
    tight = max((s_, r_) for r_, s_ in g if r_ == "k08")
    lines = [
        "- ten times tighter the same correlation is r = %+.3f, and the"
        % w["rt4"]["r_en"],
        "  sixteen come out in another order, r = %+.3f between the runs"
        % res["carry"],
        "- sixteen copies of instance 0 in their place spread %.1f ppm,"
        % w["null3"]["ptp"],
        "  where the sixteen spread %.1f" % w["rt3"]["ptp"],
        "- alone and solved tightly, the heaviest output route sits %.3f ppm"
        % abs(g[("k08", tight[0])][0]),
        "  under the reference and the heaviest enable route %.3f"
        % abs(g[("k14", "s2")][0]),
        "so it is the solver"]
    s2 = max(abs(v[0]) for (r_, s_), v in g.items() if s_ == "s2")
    return dict(tol_lines=lines, alone=abs(g[("k08", tight[0])][0]),
                bound=(s2, abs(g[("k08", tight[0])][0])))


def sci(x):
    m, e = ("%.1e" % x).split("e")
    return "%se%d" % (m, int(e))


def report(freqs, refs, feats, pos, out=print, build="baseline", rel=None):
    fail = []
    setup = BUILDS[build]
    x = [pos[k][0] for k in range(NRO)]
    y = [pos[k][1] for k in range(NRO)]
    enc = [feats[k]["en_cap"] for k in range(NRO)]
    ouc = [feats[k]["out_cap"] for k in range(NRO)]
    tot = [a + b for a, b in zip(enc, ouc)]
    enr = [feats[k]["en_res"] for k in range(NRO)]
    our = [feats[k]["out_res"] for k in range(NRO)]

    out("Sixteen macros with their own top-level routes, %s build.\n" % build)
    out("  corner   peak to peak   std dev   vs mismatch   faster than the")
    out("                                                  no-route reference")
    cent, deltas, up = {}, {}, {}
    for c in CORNERS:
        f, ref = freqs[c], refs[c]
        m = st.mean(f)
        ptp = 100.0 * (max(f) - min(f)) / m
        cent[c] = cp.centred(f)
        deltas[c] = [cent[c][a] - cent[c][b] for a, b in PAIRS]
        sd = st.pstdev(cent[c])
        faster = sum(1 for v in f if v > ref)
        up[c] = faster
        out("  %-6s   %10.5f%%  %8.5f%%   %9.4fx   %2d of 16"
            % (c, ptp, sd, sd / SIGMA_RING, faster))
        want = setup["want_ptp"][c]
        if abs(ptp - want) > PTP_TOL:
            fail.append("%s spreads %.5f%% where Section 8 reports %.4f%%. The "
                        "log is not the archived run." % (c, ptp, want))
    if not (up["tt"] > NRO // 2 and up["ff"] > NRO // 2):
        fail.append("%d and %d of 16 above the reference at tt and ff"
                    % (up["tt"], up["ff"]))

    out("\nSpread removed by each corrector, leave-one-out.\n")
    fams = (("position, quadratic surface", lambda: cp.quad(x, y)),
            ("position, linear", lambda: [x, y]),
            ("total route capacitance", lambda: [tot]),
            ("output route capacitance", lambda: [ouc]),
            ("enable route capacitance", lambda: [enc]),
            ("route resistance", lambda: [enr, our]),
            ("capacitance and resistance", lambda: [tot, enr, our]))
    out("  %-30s %8s %8s %8s" % ("corrector", "tt", "ss", "ff"))
    grid = {}
    for label, cols in fams:
        cells = []
        for c in CORNERS:
            base = st.pstdev(cent[c])
            v = None if base == 0.0 else (
                1.0 - cp.loo_rms(cols(), cent[c]) / base) * 100.0
            if v is not None:
                grid[(label, c)] = v
            cells.append("     --" if v is None else "%+7.1f%%" % v)
        out("  %-30s %s %s %s" % (label, *cells))
    out("\n  Arm A with the last one: %+.1f%%"
        % (89.5 if build == "baseline" else rel["arm_a_loo"]))
    if not grid:
        out("  Every reading is identical, so there is no spread to score.")
        pos_cells, best_key = [], None
    else:
        pos_cells = [k for k, v in grid.items() if v > 0]
        best_key = max(grid, key=grid.get)
    if best_key is not None:
        out("  positive: %d of %d, best %+.1f%%, at %s"
            % (len(pos_cells), len(grid), grid[best_key],
               ", ".join(sorted({c for _, c in pos_cells})) or "no corner"))

    if build == "baseline":
        baseline_correlations(ouc, cent, out)
    else:
        fail += release_correlations(enc, ouc, cent, rel, out)

    out("\nSigns between corners.\n")
    corr = []
    for a, b in (("tt", "ss"), ("tt", "ff"), ("ss", "ff")):
        agree = sum(1 for u, v in zip(deltas[a], deltas[b]) if (u > 0) == (v > 0))
        r = inst.pearson(cent[a], cent[b])
        p = t_two_sided(r, NRO)
        corr.append(("%s against %s" % (a, b), p))
        out("  %-14s pair signs %d of 8    per-instance r = %+.3f, p = %.3f"
            % ("%s vs %s" % (a, b), agree, r, p))
    out("")
    for label, p, adj in holm(corr):
        out("  %-18s p = %.3f   Holm-adjusted over the three = %.3f%s"
            % (label, p, adj, "" if adj >= 0.05 else "   SIGNIFICANT"))

    out("\nBits.\n")
    out("  corner   entropy of 8   bits called of 8    fixed bits")
    for c in CORNERS:
        sp = SIGMA_RING * math.sqrt(2.0)
        rows = [(hbin(phi(d / sp)), max(phi(d / sp), 1 - phi(d / sp)))
                for d in deltas[c]]
        ent = sum(r[0] for r in rows)
        gue = sum(r[1] for r in rows)
        dead = sum(1 for r in rows if r[0] < 0.01)
        out("  %-6s   %10.4f     %13.4f     %5d" % (c, ent, gue, dead))
        if c == "tt":
            lo = sum(max(phi(d / (SIGMA_LO * math.sqrt(2))),
                         1 - phi(d / (SIGMA_LO * math.sqrt(2))))
                     for d in deltas[c])
            hi = sum(max(phi(d / (SIGMA_HI * math.sqrt(2))),
                         1 - phi(d / (SIGMA_HI * math.sqrt(2))))
                     for d in deltas[c])
            tt_ent, tt_gue, tt_int = ent, gue, (min(lo, hi), max(lo, hi))
    out("  Arm A  %10.2f     %13.2f     %5d"
        % (setup["entropy"], setup["guessed"], setup["fixed"]))
    out("\n  tt over the mismatch range: %.2f to %.2f called" % tt_int)

    return fail


def gather(build="baseline"):
    setup = BUILDS[build]
    freqs, refs = {}, {}
    for c in CORNERS:
        freqs[c], refs[c], _ = read_corner(c, setup["logs"])
    feats = {}
    for row in csv.DictReader(open(setup["parasitics"], newline="")):
        feats[int(row["instance"])] = dict(
            en_cap=float(row["en_cap_fF"]), out_cap=float(row["out_cap_fF"]),
            en_res=float(row["en_res"]), out_res=float(row["out_res"]))
    if sorted(feats) != list(range(NRO)):
        raise SystemExit("instance_parasitics.csv does not describe sixteen "
                         "instances")
    agree = 0.0
    for c in CORNERS:
        per, own = by_period(setup["logs"], c)
        agree = max(agree, max(abs(a - b) / b for a, b in zip(per, own)))
        if c == "ss":
            ss_spread = (max(per) - min(per)) / st.mean(per)
    rel = dict(agree=agree, ss_spread=ss_spread)
    if build == "release":
        rel["arm_a_loo"] = arm_a_loo(setup["spef"], setup["rc"])
        rel.update(tolerance_runs())
    return freqs, refs, feats, macro_positions(setup["defn"]), rel


def selftest():
    ref = 570.6359
    pos = {k: (60.0 * (k % 4), 48.0 * (k // 4)) for k in range(NRO)}
    feats = {k: dict(en_cap=1.0 + 0.8 * k, out_cap=3.0 + 1.7 * k,
                     en_res=1 + k % 3, out_res=1 + k % 4) for k in range(NRO)}
    ok = True

    def run(mk):
        freqs = {c: mk(c) for c in CORNERS}
        lines = []
        report(freqs, {c: ref for c in CORNERS}, feats, pos, out=lines.append)
        return "\n".join(lines)

    def loaded(c):
        return [ref * (1 - 1e-5 * (feats[k]["en_cap"] + feats[k]["out_cap"]))
                for k in range(NRO)]
    txt = run(loaded)
    got = [ln for ln in txt.splitlines() if "total route capacitance" in ln]
    strong = got and all(float(v.rstrip("%")) > 50
                         for v in got[0].split()[-3:])
    print("  %s a real capacitive load is found by the capacitance corrector"
          % ("ok   " if strong else "WRONG"))
    ok &= bool(strong)
    below = "16 of 16" not in txt and " 0 of 16" in txt
    print("  %s a real capacitive load leaves every instance below the reference"
          % ("ok   " if below else "WRONG"))
    ok &= below

    def wide(c):
        return [ref * (1 + 0.0345 * (1 if k % 2 == 0 else -1)) for k in range(NRO)]
    txt = run(wide)
    line = [ln for ln in txt.splitlines() if ln.startswith("  tt  ")][-1]
    ent = float(line.split()[1])
    print("  %s a spread ten times the mismatch scale collapses the entropy "
          "(%.2f of 8)" % ("ok   " if ent < 1.0 else "WRONG", ent))
    ok &= ent < 1.0

    txt = run(lambda c: [ref] * NRO)
    line = [ln for ln in txt.splitlines() if ln.startswith("  tt  ")][-1]
    ent, gue = float(line.split()[1]), float(line.split()[2])
    exact = abs(ent - 8.0) < 1e-9 and abs(gue - 4.0) < 1e-9
    print("  %s sixteen identical instances give exactly 8.00 and 4.00"
          % ("ok   " if exact else "WRONG"))
    ok &= exact

    print("selftest: %s" % ("all four planted cases behaved" if ok
                            else "SOMETHING IS WRONG"))
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true",
                    help="run the planted cases and exit; needs no logs, no "
                         "PDK and no ngspice")
    ap.add_argument("--build", default="baseline", choices=sorted(BUILDS),
                    help="whose routes: the two-arm baseline the paper's "
                         "Section 8.2 table comes from (default), or run 83's "
                         "in armb3/")
    args = ap.parse_args(argv)
    if args.selftest:
        return selftest()

    freqs, refs, feats, pos, rel = gather(args.build)
    fail = report(freqs, refs, feats, pos, build=args.build, rel=rel)
    if fail:
        print()
        for m in fail:
            print("FAIL: " + m)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
