#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""The three figures of the paper."""
import csv
import os
import re
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.image import imread  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
GONO = os.path.join(ROOT, "sim", "spice", "gono")
sys.path.insert(0, GONO)
import predictable_bits as pb  # noqa: E402

STYLE = {"font.family": "sans-serif",
         "font.sans-serif": ["Carlito", "Calibri", "DejaVu Sans"],
         "font.size": 11, "axes.labelsize": 11, "xtick.labelsize": 10,
         "ytick.labelsize": 10, "legend.fontsize": 10, "axes.linewidth": 0.8,
         "savefig.dpi": 300}


def rows(*path):
    with open(os.path.join(*path)) as fh:
        return list(csv.DictReader(fh))


def line(x, y):
    mx, my = sum(x) / len(x), sum(y) / len(y)
    k = (sum((a - mx) * (b - my) for a, b in zip(x, y))
         / sum((a - mx) ** 2 for a in x))
    return k, my - k * mx


def freq_cap():
    old = rows(GONO, "gono_results.csv")
    new = rows(GONO, "rc_validation.csv")
    x1 = [float(r["ring_cap_fF"]) for r in old]
    y1 = [float(r["freq_MHz"]) for r in old]
    x2 = [float(r["ring_cap_fF"]) for r in new]
    y2 = [float(r["lumped_MHz"]) for r in new]
    k, b = line(x1, y1)
    fig, ax = plt.subplots(figsize=(5.2, 3.0), layout="constrained")
    ends = [7, 18.3]
    ax.plot(ends, [k * x + b for x in ends], color="black", lw=0.8,
            label="fit to the older layout")
    ax.plot(x1, y1, "o", mfc="white", mec="black", mew=0.9, ms=5.5,
            label="older layout, 32 rings")
    ax.plot(x2, y2, "s", color="black", ms=4.5, label="baseline, Arm A")
    ax.set_xlabel("wire capacitance of the ring (fF)")
    ax.set_ylabel("frequency (MHz)")
    ax.set_xlim(6.5, 18.8)
    ax.legend(frameon=False, loc="upper right")
    return fig, (k, b, [k * x + b - y for x, y in zip(x2, y2)])


def arm_b():
    with open(os.path.join(GONO, "armb3", "armb_instances_out.txt"),
              errors="ignore") as fh:
        f = dict(re.findall(r"^f_k(\d+)\s*=\s*([0-9.eE+-]+)", fh.read(), re.M))
    return [float(f["%d" % i] if "%d" % i in f else f["%02d" % i])
            for i in range(16)]


def bits():
    arms = (("Arm A", pb.rc(os.path.join(GONO, "rc_validation_3arm.csv")),
             dict(marker="s", color="black", ms=6), -0.16),
            ("Arm C", pb.rc(os.path.join(GONO, "rc_validation_armc.csv")),
             dict(marker="o", mfc="white", mec="black", ms=6.5), 0.0),
            ("Arm B", arm_b(), dict(marker="x", color="black", ms=5.5), 0.16))
    fig, ax = plt.subplots(figsize=(5.0, 2.6), layout="constrained")
    out = {}
    for name, f, style, dx in arms:
        called = [r[3] * 100 for r in pb.score(pb.deltas(f), pb.SIGMA_RING)]
        out[name] = called
        ax.plot([i + dx for i in range(8)], called, ls="", label=name, **style)
    ax.axhline(50, color="black", lw=0.7, ls=":", zorder=0)
    ax.set_xticks(range(8), ["%d/%d" % p for p in pb.PAIRS])
    ax.set_ylim(44, 104)
    ax.set_xlabel("ring pair")
    ax.set_ylabel("guessed right (%)")
    fig.legend(frameon=False, loc="outside upper center", ncols=3,
               handletextpad=0.2)
    return fig, out


def die():
    """The layout from floorplan_3arm.png with its own text cut away."""
    im = imread(os.path.join(HERE, "floorplan_3arm.png"))[104:1086, 183:1640]
    h, w = im.shape[:2]
    fig = plt.figure(figsize=(5.2, 5.2 * h / w))
    ax = fig.add_axes([0, 0, 1, 1])
    grey = im[:, :, :3] @ [0.35, 0.45, 0.20]
    ax.imshow(grey, cmap="gray", interpolation="lanczos")
    ax.add_patch(plt.Rectangle((1074, 236), 266, 438, fc="none", ec="white",
                               lw=1.8))
    ax.axis("off")
    for x, y, s in ((0.36, 0.49, "Arm B"), (0.885, 0.49, "Arm A"),
                    (0.86, 0.045, "Arm C"), (0.86, 0.955, "Arm C")):
        ax.text(x * w, y * h, s, ha="center", va="center", fontsize=10,
                bbox=dict(fc="white", ec="none", pad=2.5))
    return fig


if __name__ == "__main__":
    plt.rcParams.update(STYLE)
    freq_cap()[0].savefig(os.path.join(HERE, "paper_freq_cap.png"))
    bits()[0].savefig(os.path.join(HERE, "paper_bits.png"))
    die().savefig(os.path.join(HERE, "paper_die.png"))
