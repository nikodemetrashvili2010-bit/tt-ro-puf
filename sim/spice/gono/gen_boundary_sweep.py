#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""The ring-stop boundary measured through the selector."""

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))

import gen_mux_sweep as mux                                  # noqa: E402
from pdk_paths import atomic_write_text, sky130_spice_paths  # noqa: E402

T_BASE_NS = 30.0
STEP_PS = 50
N_STEPS = 38
T_TAIL_NS = 12.0


def patch(text, k, n_steps, t_fall_ns, t_end_ns, supply):
    counts = []

    text, n = re.subn(
        r'(?m)^Ven EN 0 PULSE\(.*\)$',
        "Ven EN 0 PULSE(0 %g 2n 50p 50p %.4fn 1)" % (supply, t_fall_ns - 2.0),
        text)
    counts.append(("enable source", n))

    text, n = re.subn(r'(?m)^\.tran .*$',
                      ".tran %dp %.2fn" % (mux.T_STEP_PS, t_end_ns), text)
    counts.append(("transient command", n))

    text, n = re.subn(r'(?m)^wrdata mux_\S+\.raw\.txt ',
                      "wrdata bnd_%02d.raw.txt " % k, text)
    counts.append(("wrdata line", n))

    text, n = re.subn(
        r'(?m)^(\* chain: .*)$',
        (r"\1" + "\n* boundary sweep: enable falls at %.4f ns, phase %d of %d"
         % (t_fall_ns, k, n_steps - 1)),
        text)
    counts.append(("chain comment", n))

    wrong = ["%s (%d)" % (name, n) for name, n in counts if n != 1]
    if wrong:
        raise SystemExit(
            "gen_boundary_sweep: expected exactly one of each line to rewrite, got "
            + ", ".join(wrong)
            + ". gen_mux_sweep.py's deck format has changed and this script has "
              "not been updated to match.")
    return text


def main():
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--output-dir", default="/tmp/bndsweep")
    ap.add_argument("--corner", default="ff", choices=sorted(mux.CORNERS),
                    help="PVT corner (default ff, where the ring is fastest and "
                         "the boundary pulse is shortest)")
    ap.add_argument("--osc", default="B15",
                    help="which selector path to sweep through (default B15, the "
                         "worst path on both the percentage and the absolute "
                         "shortening)")
    ap.add_argument("--lib", default=None,
                    help="sky130_fd_sc_hd.spice; default is the usual PDK resolution")
    ap.add_argument("--base-ns", type=float, default=T_BASE_NS,
                    help="time of the earliest enable fall (default %g)" % T_BASE_NS)
    ap.add_argument("--step-ps", type=float, default=STEP_PS,
                    help="phase step (default %g). Drop it to walk slowly through "
                         "the width where a pulse stops surviving." % STEP_PS)
    ap.add_argument("--steps", type=int, default=N_STEPS,
                    help="number of phases (default %d)" % N_STEPS)
    ap.add_argument("--build", default=mux.BUILD,
                    help="build directory holding the routed netlist and nominal "
                         "SPEF (default the two-arm archive)")
    args = ap.parse_args()
    if args.steps < 1 or args.step_ps <= 0:
        raise SystemExit("--steps must be at least 1 and --step-ps must be positive")

    corner = mux.CORNERS[args.corner]
    lib = args.lib if args.lib else str(sky130_spice_paths()[1])
    order = mux.read_pin_order(lib)

    build_dir = os.path.abspath(args.build)
    insts, loads = mux.read_netlist(os.path.join(build_dir, os.path.basename(mux.NETLIST)))
    caps = mux.read_spef_caps(os.path.join(build_dir, os.path.basename(mux.SPEF)))
    paths = mux.find_paths(insts, loads)

    picked = [p for p in paths if p[0] == args.osc]
    if not picked:
        raise SystemExit("no oscillator called %s; the tags are %s"
                         % (args.osc, ", ".join(t for t, _, _ in paths)))
    tag, src, path = picked[0]
    if not path:
        raise SystemExit("no selector path was found for %s" % tag)

    os.makedirs(args.output_dir, exist_ok=True)
    t_last_ns = args.base_ns + (args.steps - 1) * args.step_ps * 1e-3
    t_end_ns = t_last_ns + T_TAIL_NS

    absent = []
    for k in range(args.steps):
        text, missing = mux.build(tag, src, path, caps, corner, order)
        absent += missing
        text = patch(text, k, args.steps,
                     args.base_ns + k * args.step_ps * 1e-3, t_end_ns,
                     corner["supply"])
        atomic_write_text(os.path.join(args.output_dir, "bnd_%02d.spice" % k), text)

    chain = " ".join(c.replace("sky130_fd_sc_hd__", "") + "." + pin
                     for _, c, pin, _, _ in path)
    print("corner %s: %g C, %g V" % (args.corner, corner["temp"], corner["supply"]))
    print("oscillator %s through %d cells: %s" % (tag, len(path), chain))
    print("wrote %d decks to %s" % (args.steps, args.output_dir))
    print("enable falls from %.3f ns to %.3f ns in %g ps steps, then %.0f ns to settle"
          % (args.base_ns, t_last_ns, args.step_ps, T_TAIL_NS))
    if absent:
        print("WARNING: %d intermediate net(s) had no SPEF entry and carry no load: %s"
              % (len(set(absent)), ", ".join(sorted(set(absent)))))
    else:
        print("every intermediate net carries its own SPEF capacitance")
    print("pin order for %d cells read from %s" % (len(order), lib))
    print("note: ngspice writes each bnd_XX.raw.txt into the directory it runs in,"
          " so run the decks from the output directory.")


if __name__ == "__main__":
    main()
