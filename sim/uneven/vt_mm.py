#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""One ring with a threshold offset on every transistor, in the middle and
at the corners of the supply and temperature box."""
import csv
import hashlib
import math
import os
import random
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.join(HERE, "..", "spice", "gono", "rc3", "armA",
                    "ro07_lumped.spice")
PDK = os.path.join(os.environ.get("PDK_ROOT", ""), "sky130A")
LIB = PDK + "/libs.tech/ngspice/sky130.lib.spice"
CELLS = PDK + "/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice"
INVARIANT = PDK + "/libs.tech/ngspice/parameters/invariant.spice"

CENTRE = (1.80, 27)
BOX = [(1.62, -40), (1.62, 125), (1.95, -40), (1.95, 125)]
MODELS = ("sky130_fd_pr__nfet_01v8", "sky130_fd_pr__pfet_01v8_hvt")
RISE_FIRST, RISE_LAST = 5, 25
RELTOL, STEP_PS = 1e-4, 0.5
STAGES = 31                  # the NAND and thirty inverters
FIELDS = ["seed", "vdd_v", "temp_c", "f_hz", "devices", "deck_sha256"]
GONO = os.path.join(HERE, "..", "spice", "gono")
ARMS = (("A", "rc_validation_3arm.csv"), ("C", "rc_validation_armc.csv"))
LINE = 0.6179                # percent, extraction/TOLERANCES.json


def slopes():
    txt = open(INVARIANT).read()
    out = {}
    for m in MODELS:
        hit = re.findall(r"\+\s*%s__vth0_slope\s*=\s*(\S+)" % m, txt)
        assert len(hit) == 1, (m, hit)
        out[m] = float(hit[0])
    return out


def cells():
    out, cur = {}, None
    for line in open(CELLS):
        t = line.split()
        if not t:
            continue
        if t[0].lower() == ".subckt":
            cur = (t[2:], [])
            out[t[1]] = cur
        elif t[0].lower() == ".ends":
            cur = None
        elif cur is not None and t[0][0] in "Xx":
            cur[1].append(t)
    return out


def um(tok):
    v = tok.split("=")[1]
    assert v.endswith("u"), v
    return float(v[:-1]) * 1e-6      # '650000u' is 0.65, in um


def build(seed, vdd, temp):
    lib, slope = cells(), slopes()
    rng = random.Random(seed)
    tstop = 75 if vdd < 1.7 else 52
    out = ["* ring 7 of Arm A, a threshold offset on every transistor",
           "* seed %d, k %.2f, %.2f V, %d C" % (seed, 1.0 if seed else 0.0,
                                                vdd, temp),
           '.lib "%s" tt' % LIB, '.include "%s"' % CELLS,
           ".temp %d" % temp, ".option reltol=%g" % RELTOL,
           "Vdd VPWR 0 %.3f" % vdd,
           "Ven EN 0 PULSE(0 %.3f 2n 50p 50p 1 2)" % vdd]
    ndev = 0
    for line in open(BASE):
        t = line.split()
        if not t or t[0][0] not in "XC":
            continue
        if t[0][0] == "C":
            out.append(line.rstrip())
            continue
        inst, nets, cell = t[0][1:], t[1:-1], t[-1]
        ports, devs = lib[cell]
        assert len(ports) == len(nets), line
        pin = dict(zip(ports, nets))
        for d in devs:
            name, dr, g, s, b, model = d[:6]
            par = d[6:]
            w = um([p for p in par if p.startswith("w=")][0])
            ln = um([p for p in par if p.startswith("l=")][0])
            sig = slope[model] / math.sqrt(w * ln)
            draw = rng.gauss(0.0, sig)      # always drawn, a seed is a die
            nfet = "nfet" in model
            if seed > 0:
                dv = draw
            elif seed == -1 and nfet:
                dv = sig                    # gate seen lower, nfet slower
            elif seed == -2 and not nfet:
                dv = -sig                   # gate seen higher, pfet slower
            else:
                dv = 0.0

            def loc(n):
                return pin[n] if n in pin else "%s.%s" % (inst, n)
            gd = "%s.%s.g" % (inst, name)
            out.append("Vmm_%s_%s %s %s dc %.6e" % (inst, name, loc(g), gd,
                                                    dv))
            out.append("X%s_%s %s %s %s %s %s %s" % (
                inst, name, loc(dr), gd, loc(s), loc(b), model,
                " ".join(par)))
            ndev += 1
    half = vdd / 2
    out += [".save v(out)", ".tran %gp %dn" % (STEP_PS, tstop), ".control",
            "run",
            "meas tran tp TRIG v(out) VAL=%.4f RISE=%d TARG v(out) "
            "VAL=%.4f RISE=%d" % (half, RISE_FIRST, half, RISE_LAST),
            "set numdgt=10",
            "let f = %d / tp" % (RISE_LAST - RISE_FIRST), "print f",
            "print temp", ".endc", ".end"]
    return "\n".join(out) + "\n", ndev


def run_deck(text):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "d.spice")
        open(p, "w").write(text)
        r = subprocess.run(["ngspice", "-b", p], capture_output=True,
                           text=True, cwd=d)
    f = re.findall(r"^f = (\S+)", r.stdout, re.M)
    if len(f) != 1:
        raise SystemExit("no frequency:\n" + r.stdout[-2000:] +
                         r.stderr[-800:])
    return float(f[0])


def load(path):
    if not os.path.exists(path):
        return []
    rows = []
    for r in csv.DictReader(open(path, newline="")):
        rows.append({"seed": int(r["seed"]), "vdd": float(r["vdd_v"]),
                     "temp": int(r["temp_c"]), "f": float(r["f_hz"])})
    keys = [(r["seed"], r["vdd"], r["temp"]) for r in rows]
    if len(set(keys)) != len(keys):
        raise SystemExit("the log has a point twice")
    return rows


def seeds_of(arg):
    out = []
    for part in arg.split(","):
        m = re.match(r"^(\d+)-(\d+)$", part)
        out += range(int(m.group(1)), int(m.group(2)) + 1) if m else [
            int(part)]
    return out


def cmd_run(argv):
    log, seeds = argv[0], seeds_of(argv[1])
    centre_only = "--points" in argv
    have = {(r["seed"], r["vdd"], r["temp"]) for r in load(log)}
    new = not os.path.exists(log)
    with open(log, "a", newline="") as h:
        w = csv.writer(h, lineterminator="\n")
        if new:
            w.writerow(FIELDS)
        for seed in seeds:
            for vdd, temp in [CENTRE] + ([] if centre_only or seed < 0
                                         else BOX):
                if (seed, vdd, temp) in have:
                    continue
                text, ndev = build(seed, vdd, temp)
                f = run_deck(text)
                w.writerow([seed, "%.2f" % vdd, temp, "%.2f" % f, ndev,
                            hashlib.sha256(text.encode()).hexdigest()])
                h.flush()
                print(seed, vdd, temp, "%.3f MHz" % (f / 1e6), flush=True)


def sd(xs, mean=None):
    m = sum(xs) / len(xs) if mean is None else mean
    n = len(xs) - (1 if mean is None else 0)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / n)


def chi2(p, n):
    """Wilson-Hilferty quantile of chi-square with n degrees of freedom"""
    z = {0.025: -1.959964, 0.975: 1.959964}[p]
    return n * (1 - 2 / (9 * n) + z * math.sqrt(2 / (9 * n))) ** 3


def summary(rows):
    """offsets in ppm of the zero-offset ring at the same point"""
    nom = {(r["vdd"], r["temp"]): r["f"] for r in rows if r["seed"] == 0}
    if CENTRE not in nom:
        raise SystemExit("no zero-offset ring at the centre")
    off = {}
    for r in rows:
        pt = (r["vdd"], r["temp"])
        if r["seed"] == 0:
            continue
        if pt not in nom:
            raise SystemExit("no zero-offset ring at %s" % (pt,))
        off.setdefault(r["seed"], {})[pt] = (r["f"] / nom[pt] - 1) * 1e6
    dies = {s: o for s, o in off.items() if s > 0 and CENTRE in o}
    c = [o[CENTRE] for o in dies.values()]
    out = {"nom": nom, "n": len(c), "sd": sd(c), "mean": sum(c) / len(c)}
    n1 = len(c) - 1
    out["lo"] = out["sd"] * math.sqrt(n1 / chi2(0.975, n1))
    out["hi"] = out["sd"] * math.sqrt(n1 / chi2(0.025, n1))
    if -1 in off and -2 in off:
        a, b = off[-1][CENTRE], off[-2][CENTRE]
        out["common"] = (a, b, math.hypot(a, b) / math.sqrt(STAGES))
    out["box"] = {}
    for pt in BOX:
        pairs = [(o[CENTRE], o[pt]) for o in dies.values() if pt in o]
        if len(pairs) < 3:
            continue
        sxx = sum(x * x for x, _ in pairs)
        slope = sum(x * y for x, y in pairs) / sxx
        left = [y - slope * x for x, y in pairs]
        syy = sum(y * y for _, y in pairs)
        rho = sum(x * y for x, y in pairs) / math.sqrt(sxx * syy)
        out["box"][pt] = {
            "n": len(pairs), "sd": sd([y for _, y in pairs]),
            "slope": slope, "left": sd(left, 0.0),
            "worst": max(abs(v) for v in left),
            "differ": math.acos(max(-1.0, min(1.0, rho))) / math.pi}
    return out


def cmd_sum(argv):
    s = summary(load(argv[0]))
    for (v, t), f in sorted(s["nom"].items()):
        print("zero offsets  %.2f V %4d C  %8.3f MHz" % (v, t, f / 1e6))
    print("\n%d dies at %.2f V, %d C" % ((s["n"],) + CENTRE))
    print("  offset of a ring: mean %+.0f ppm, sd %.0f ppm = %.3f%%"
          % (s["mean"], s["sd"], s["sd"] / 1e4))
    print("  95%% interval on the sd: %.3f%% to %.3f%%"
          % (s["lo"] / 1e4, s["hi"] / 1e4))
    if "common" in s:
        a, b, pred = s["common"]
        print("  second route: every nfet one sigma slow %+.0f ppm, every "
              "pfet %+.0f ppm," % (a, b))
        print("    so %d equal independent stages give %.3f%%"
              % (STAGES, pred / 1e4))
    print("\ncorners, against the same die in the middle")
    print("  point             n   sd ppm  scales by  leftover sd  worst  "
          "bit differs")
    for pt, b in sorted(s["box"].items()):
        print("  %.2f V %4d C   %3d  %7.0f  %9.2f  %11.0f  %5.0f  %10.1f%%"
              % (pt[0], pt[1], b["n"], b["sd"], b["slope"], b["left"],
                 b["worst"], 100 * b["differ"]))
    print("\n'bit differs' is for a pair that mismatch alone decides: the "
          "chance its\nsign at that corner is not its sign in the middle.")


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def score(gaps, sigma_ring):
    left = called = 0.0
    for g in gaps:
        p = phi(abs(g) / (sigma_ring * math.sqrt(2)))
        called += p
        if 0 < p < 1:
            left -= p * math.log2(p) + (1 - p) * math.log2(1 - p)
    return left, called


def pair_gaps(name):
    f = [float(r["rc_MHz"]) for r in csv.DictReader(
        open(os.path.join(GONO, name), newline=""))]
    assert len(f) == 16, name
    m = sum(f) / 16
    return [100 * (f[i] - f[i + 1]) / m for i in range(0, 16, 2)]


def cmd_bits(argv):
    gaps = [(arm, pair_gaps(name)) for arm, name in ARMS]
    print("release build, full RC at tt, eight pairs an arm")
    print("  mismatch   " + "   ".join("Arm %s left, called" % a
                                       for a, _ in gaps)
          + "   wrong at the %.4f%% line" % LINE)
    for s in [float(x) for x in argv]:
        cells = ["%5.2f   %5.2f     " % score(g, s) for _, g in gaps]
        print("  %.3f%%     %s  %5.1f%%" % (
            s, "  ".join(cells),
            100 * (1 - phi(LINE / (s * math.sqrt(2))))))


def selftest():
    """planted logs, each with a known answer"""
    rng = random.Random(1)
    pts = [CENTRE] + BOX

    def log(scale, noise, drop=None, twice=False):
        rows = [{"seed": 0, "vdd": v, "temp": t, "f": 5e8} for v, t in pts
                if (v, t) != drop]
        for seed in range(1, 41):
            d = rng.gauss(0, 2000)
            for v, t in pts:
                k = 1.0 if (v, t) == CENTRE else scale
                e = 0.0 if (v, t) == CENTRE else rng.gauss(0, noise)
                rows.append({"seed": seed, "vdd": v, "temp": t,
                             "f": 5e8 * (1 + (k * d + e) * 1e-6)})
        return rows
    checks = []
    s = summary(log(1.0, 0.0))
    checks.append(("same offset everywhere", all(
        abs(b["slope"] - 1) < 1e-6 and b["left"] < 1e-3 and b["differ"] < 1e-3
        for b in s["box"].values())))
    s = summary(log(1.7, 0.0))
    checks.append(("pure scaling flips no bit", all(
        abs(b["slope"] - 1.7) < 1e-6 and b["differ"] < 1e-3
        for b in s["box"].values())))
    s = summary(log(0.5, 300.0))
    checks.append(("planted scale and leftover come back", all(
        abs(b["slope"] - 0.5) < 0.05 and 200 < b["left"] < 400
        and b["differ"] > 0.03 for b in s["box"].values())))
    checks.append(("interval on the sd is the 40-die one", abs(
        s["lo"] / s["sd"] - 0.819) < 0.002 and abs(
        s["hi"] / s["sd"] - 1.284) < 0.002))
    try:
        summary(log(1.0, 0.0, drop=BOX[0]))
        checks.append(("a corner with no zero-offset ring is refused", False))
    except SystemExit:
        checks.append(("a corner with no zero-offset ring is refused", True))
    checks.append(("chi-square quantile", abs(chi2(0.975, 39) - 58.12) < 0.1
                   and abs(chi2(0.025, 39) - 23.65) < 0.1))
    left, called = score(pair_gaps(ARMS[0][1]), 0.062)
    checks.append(("0.062% gives the README's Arm A row, 0.07 and 7.99",
                   round(left, 2) == 0.07 and round(called, 2) == 7.99))
    left, called = score([0.0] * 8, 0.062)
    checks.append(("eight ties are eight bits and four called",
                   abs(left - 8) < 1e-9 and abs(called - 4) < 1e-9))
    for name, ok in checks:
        print("%s  %s" % ("ok  " if ok else "FAIL", name))
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    if sys.argv[1] == "--selftest":
        sys.exit(selftest())
    elif sys.argv[1] == "run":
        cmd_run(sys.argv[2:])
    elif sys.argv[1] == "sum":
        cmd_sum(sys.argv[2:])
    elif sys.argv[1] == "bits":
        cmd_bits(sys.argv[2:])
    elif sys.argv[1] == "deck":
        sys.stdout.write(build(int(sys.argv[2]), float(sys.argv[3]),
                               int(sys.argv[4]))[0])
    else:
        raise SystemExit(__doc__)
