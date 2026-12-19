#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""README figure, how often the public files call each bit of run 83."""
import os
import re
import statistics as st
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import predictable_bits as pb  # noqa: E402


def arm_b():
    txt = open(os.path.join(HERE, "armb3", "armb_instances_out.txt"),
               errors="ignore").read()
    f = {int(k): float(v) for k, v in
         re.findall(r"^f_k(\d+)\s*=\s*([0-9.eE+-]+)", txt, re.M)}
    return [f[i] for i in range(16)]


ARMS = (("Arm A, placed and routed by the flow",
         pb.rc(os.path.join(HERE, "rc_validation_3arm.csv")), "#2a78d6"),
        ("Arm C, placed by hand, routed by the flow",
         pb.rc(os.path.join(HERE, "rc_validation_armc.csv")), "#eb6834"),
        ("Arm B, one macro sixteen times", arm_b(), "#1baf7a"))

plt.rcParams.update({"font.size": 11, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.edgecolor": "#8c8c8c",
                     "savefig.dpi": 200, "savefig.facecolor": "white"})
fig, ax = plt.subplots(figsize=(9.5, 3.7))
fig.subplots_adjust(left=0.085, right=0.985, top=0.86, bottom=0.145)
w = 0.25
for k, (label, f, colour) in enumerate(ARMS):
    rows = pb.score(pb.deltas(f), pb.SIGMA_RING)
    called = [r[3] * 100 for r in rows]
    total = sum(r[3] for r in rows)
    ax.bar([i + (k - 1) * (w + 0.02) for i in range(8)],
           [c - 40 for c in called], bottom=40, width=w, color=colour,
           label="%s: %.2f of 8" % (label, total))
    print("%-44s %.2f of 8, entropy %.2f" % (label, total, sum(r[2] for r in rows)))
ax.axhline(50, color="#4d4d4d", lw=1.2, ls="--", zorder=3,
           label="guessing: 4.00 of 8")
ax.set_ylim(40, 101)
ax.set_xlim(-0.6, 7.65)
ax.set_yticks([50, 60, 70, 80, 90, 100])
ax.set_xticks(range(8))
ax.set_xticklabels(["%d/%d" % p for p in pb.PAIRS])
ax.set_xlabel("ring pair")
ax.set_ylabel("bit called right (%)")
ax.grid(axis="y", color="#e8e8e8", lw=0.8)
ax.set_axisbelow(True)
ax.legend(loc="lower left", bbox_to_anchor=(0.0, 1.0), ncol=2, frameon=False,
          fontsize=9.5, handlelength=1.1, borderaxespad=0.2, labelspacing=0.25)
fig.savefig(os.path.join(HERE, "release_bits.png"))
