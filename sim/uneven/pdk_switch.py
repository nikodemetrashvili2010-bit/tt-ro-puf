#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""What the PDK's own mismatch switch does in ngspice."""
import math
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MC = os.path.join(HERE, "..", "spice", "mc", "mc_matched.spice")
ROOT = os.environ.get("PDK_ROOT", "")
N = "sky130_fd_pr__nfet_01v8"
P = "sky130_fd_pr__pfet_01v8_hvt"


def ngspice(text):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "d.spice")
        open(p, "w").write(text)
        return subprocess.run(["ngspice", "-b", p], capture_output=True,
                              text=True, cwd=d).stdout


def mc_deck():
    return open(MC).read().replace("/home/pc/pdks", ROOT)


def sd(xs):
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def op():
    head = [l for l in mc_deck().splitlines()
            if l.startswith((".lib", ".param MC_", ".include"))]
    assert len(head) == 4, head
    deck = ["* mismatch switch on, 200 inverters"] + head + [
        "Vdd VPWR 0 1.8", "Vin a 0 0.9"]
    deck += ["Xi%d a 0 0 VPWR VPWR y%d sky130_fd_sc_hd__inv_1" % (i, i)
             for i in range(200)]
    deck += [".control", "set rndseed=3", "op"]
    deck += ["print @m.xi%d.x0.m%s[vth] @m.xi%d.x1.m%s[vth]" % (i, N, i, P)
             for i in range(200)]
    out = ngspice("\n".join(deck + [".endc", ".end"]) + "\n")
    n = [float(x) for x in re.findall(r"%s\[vth\] = (\S+)" % N, out)]
    p = [float(x) for x in re.findall(r"%s\[vth\] = (\S+)" % P, out)]
    assert len(n) == 200 and len(p) == 200, (len(n), len(p))
    print("op: 200 inverters in one deck, one run")
    print("  nfet thresholds %d different values, sd %.1f mV"
          % (len(set(n)), 1e3 * sd(n)))
    print("  pfet thresholds %d different values, sd %.1f mV"
          % (len(set(p)), 1e3 * sd(p)))


def two():
    src = mc_deck().splitlines()
    ring = [l for l in src if l.startswith(("X0_", "C0_"))]
    deck = []
    for l in src:
        if l.startswith(".save"):
            deck += [x.replace("X0_", "X1_").replace("C0_", "C1_")
                     .replace("m0_", "m1_") for x in ring]
            deck.append(".save v(m0_out) v(m1_out)")
        elif "meas tran tp0" in l:
            deck += [l, l.replace("tp0", "tp1").replace("m0_", "m1_")]
        elif l.strip() == "print f0":
            deck += ["  let f1 = 20 / tp1", "  print f0 f1"]
        else:
            deck.append(re.sub(r"mc_i < \d+", "mc_i < 3", l))
    out = ngspice("\n".join(deck) + "\n")
    f0 = [float(x) for x in re.findall(r"^f0 = (\S+)", out, re.M)]
    f1 = [float(x) for x in re.findall(r"^f1 = (\S+)", out, re.M)]
    assert len(f0) == 3 and len(f1) == 3, out[-1500:]
    print("two: the same ring twice in one deck, MHz")
    for a, b in zip(f0, f1):
        print("  %.3f  %.3f  apart %.3f%%" % (a / 1e6, b / 1e6,
                                             100 * (a - b) / b))


def full():
    out = ngspice(mc_deck())
    f = [float(x) for x in re.findall(r"^f0 = (\S+)", out, re.M)]
    assert len(f) == 40, len(f)
    m = sum(f) / len(f)
    print("full: sim/spice/mc/mc_matched.spice, %d runs" % len(f))
    print("  mean %.2f MHz, run to run sd %.3f%%" % (m / 1e6,
                                                   100 * sd(f) / m))
    print("  " + " ".join("%.2f" % (x / 1e6) for x in f))


if __name__ == "__main__":
    todo = sys.argv[1:] or ["op", "two", "full"]
    for name in todo:
        {"op": op, "two": two, "full": full}[name]()
