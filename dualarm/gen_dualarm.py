#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0

import argparse, json, math, os
HERE = os.path.dirname(os.path.abspath(__file__))
N = 16

COLUMNS_ABUTTED = [3.22, 63.22, 123.22, 183.22]
COLUMNS_INTERLEAVED = [3.22, 63.22, 183.22, 243.22]
PITCH_X, PITCH_Y = 60, 48
CORE_X0 = 6 * 0.46          # LEFT_MARGIN_MULT 6 (TT green config)
X0, Y0 = round(CORE_X0 + 0.46, 2), 20   # one site in from core edge
PIN_VPWR_X = 21.84          # VPWR centerline inside the macro (from LEF)
MACRO_W, MACRO_H = 60, 40   # ro_macro_hard.lef SIZE
CORE_X1, CORE_Y1 = 332.12, 223.04   # core far edge (die 334.88 x 225.76)

def build_instances(columns):
    """One instance per macro, filling columns left to right, row by row."""
    insts = {}
    for i in range(N):
        c, r = i % len(columns), i // len(columns)
        insts[f"u_rob{i}"] = {"location": [columns[c], Y0 + r * PITCH_Y],
                              "orientation": "N"}
    return insts


def check_columns(columns):
    """Refuse a layout the power grid cannot serve, or one that leaves the die."""
    for x in columns:
        k = (x - X0) / PITCH_X
        if abs(k - round(k)) > 1e-9:
            raise SystemExit(
                f"column x={x} is off the {PITCH_X} um PDN grid; the met4 stripe "
                f"would miss the macro power pins (x must be {X0} + {PITCH_X}k)")
    right = max(columns) + MACRO_W
    if right > CORE_X1:
        raise SystemExit(f"rightmost macro ends at {right}, past the core edge {CORE_X1}")
    rows = math.ceil(N / len(columns))
    top = Y0 + (rows - 1) * PITCH_Y + MACRO_H
    if top > CORE_Y1:
        raise SystemExit(f"top macro row ends at {top}, past the core edge {CORE_Y1}")


ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--interleaved", action="store_true",
                help="skip the middle PDN column so a standard-cell channel runs "
                     "through the macro field (see COLUMNS_INTERLEAVED)")
ap.add_argument("--columns", help="explicit comma-separated column x positions")
ap.add_argument("--out", help="output path (default: src/config.json)")
ap.add_argument("--pitch-y", type=float, default=PITCH_Y,
                help="macro row pitch (default %(default)s). The gap between rows "
                     "is pitch minus the 40 um macro height, and 2 um of that is "
                     "halo at each side, so pitch 48 leaves a single 2.72 um "
                     "standard-cell row per band. That single row is a trap: with "
                     "the interleaved columns the placer strung one whole "
                     "oscillator along it, 125.6 x 2.7 um, tripling that ring's "
                     "routing load. Pitch 52 gives two rows per band instead.")
args = ap.parse_args()
PITCH_Y = args.pitch_y

if args.columns:
    columns = [float(v) for v in args.columns.split(",")]
elif args.interleaved:
    columns = list(COLUMNS_INTERLEAVED)
else:
    columns = list(COLUMNS_ABUTTED)
check_columns(columns)
insts = build_instances(columns)

config = {
    "//": "TinyTapeout green config + Arm B macro block. Comments: gen_dualarm.py",
    "PL_TARGET_DENSITY_PCT": 60,
    "CLOCK_PERIOD": 20,
    "PL_RESIZER_HOLD_SLACK_MARGIN": 0.1,
    "GRT_RESIZER_HOLD_SLACK_MARGIN": 0.05,
    "RUN_LINTER": 1,
    "LINTER_INCLUDE_PDK_MODELS": 1,
    "CLOCK_PORT": "clk",
    "RUN_KLAYOUT_XOR": 1,
    "RUN_KLAYOUT_DRC": 1,
    "DESIGN_REPAIR_BUFFER_OUTPUT_PORTS": 0,
    "TOP_MARGIN_MULT": 1,
    "BOTTOM_MARGIN_MULT": 1,
    "LEFT_MARGIN_MULT": 6,
    "RIGHT_MARGIN_MULT": 6,
    "FP_SIZING": "absolute",
    "GRT_ALLOW_CONGESTION": 1,
    "FP_IO_HLENGTH": 2,
    "FP_IO_VLENGTH": 2,
    "RUN_CTS": 1,
    "FP_PDN_MULTILAYER": 0,
    "MAGIC_DEF_LABELS": 0,
    "FP_MACRO_HORIZONTAL_HALO": 2,
    "FP_MACRO_VERTICAL_HALO": 2,
    "MAGIC_WRITE_LEF_PINONLY": 1,
    "VERILOG_FILES_BLACKBOX": ["dir::ro_macro_hard_bb.v"],
    "MACROS": {"ro_macro_hard": {"gds": ["dir::ro_macro_hard.gds"],
                                 "lef": ["dir::ro_macro_hard.lef"],
                                 "nl": ["dir::ro_macro_hard.nl.v"],
                                 "instances": insts}},
    "PDN_MACRO_CONNECTIONS": [f"u_rob{i} VPWR VGND VPWR VGND" for i in range(N)],
    "PDN_CFG": "dir::pdn_cfg.tcl",
    "FP_PDN_VWIDTH": 2.4,
    "FP_PDN_VSPACING": 0.9,
    "FP_PDN_VPITCH": PITCH_X,
    "FP_PDN_VOFFSET": round(min(columns) + PIN_VPWR_X - CORE_X0, 2),
}
out_path = args.out or os.path.join(HERE, "src", "config.json")
open(out_path, "w", newline="\n").write(json.dumps(config, indent=2))
right_edge = max(columns) + MACRO_W
print(f"columns={columns}")
print(f"wrote {out_path}")
print(f"macros={len(insts)} Vpitch={config['FP_PDN_VPITCH']} "
      f"Voffset={config['FP_PDN_VOFFSET']} macro_right_edge={right_edge} "
      f"(die 334.88 x 225.76, core x 2.76..332.12 y 2.72..223.04)")
for k in ("u_rob0", "u_rob5", "u_rob15"):
    print(k, insts[k])
