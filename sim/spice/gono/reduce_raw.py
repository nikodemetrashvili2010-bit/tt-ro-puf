#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Shrink an ngspice wrdata file to the samples the selector analysis reads."""

from __future__ import annotations

import argparse
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

MARGIN = 2

BND_BAND = (0.2, 0.8)
BND_FINAL_ROWS = 50
BND_TAIL_NS = 2.0


class ReduceError(Exception):
    pass


def parse(path: str):
    header, rows, values = [], [], []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            parts = line.split()
            if not parts:
                continue
            try:
                values.append([float(x) for x in parts])
                rows.append(line)
            except ValueError:
                if not values:
                    header.append(line)
    if not values:
        raise ReduceError(f"{os.path.basename(path)}: no numeric rows")
    ncol = len(values[0])
    if ncol < 2 or ncol % 2:
        raise ReduceError(f"{os.path.basename(path)}: {ncol} columns, expected "
                          f"an even count of time/value pairs")
    keep = [i for i, v in enumerate(values) if len(v) == ncol]
    return header, [rows[i] for i in keep], [values[i] for i in keep], ncol


def keep_indices(values, ncol: int) -> set[int]:
    t = [v[0] for v in values]
    vectors = [[v[i] for v in values] for i in range(1, ncol, 2)]
    if len(vectors) < 2:
        raise ReduceError("expected at least a tap and a sel_ro vector")
    tap, sel = vectors[0], vectors[1]

    level = 0.5 * max(max(tap), max(sel))

    keep: set[int] = {0, len(values) - 1}

    keep.add(max(range(len(tap)), key=tap.__getitem__))
    keep.add(max(range(len(sel)), key=sel.__getitem__))

    for v in vectors:
        for i in range(1, len(v)):
            a, b = v[i - 1], v[i]
            if (a < level <= b) or (a > level >= b):
                lo = max(0, i - 1 - MARGIN)
                hi = min(len(v) - 1, i + MARGIN)
                keep.update(range(lo, hi + 1))
    return keep


def keep_indices_bnd(values, ncol: int, vdd: float,
                     tail_ns: float = BND_TAIL_NS) -> set[int]:
    t = [v[0] for v in values]
    vectors = [[v[i] for v in values] for i in range(1, ncol, 2)]
    if len(vectors) < 3:
        raise ReduceError("expected the tap, sel_ro and q vectors")
    level = 0.5 * vdd

    keep: set[int] = {0, len(values) - 1}
    for v in vectors:
        for i in range(1, len(v)):
            a, b = v[i - 1], v[i]
            if (a < level <= b) or (a > level >= b):
                lo = max(0, i - 1 - MARGIN)
                hi = min(len(v) - 1, i + MARGIN)
                keep.update(range(lo, hi + 1))

    keep.update(range(max(0, len(values) - BND_FINAL_ROWS), len(values)))

    q = vectors[2]
    start = t[-1] - tail_ns * 1e-9
    lo_v, hi_v = BND_BAND[0] * vdd, BND_BAND[1] * vdd
    keep.update(i for i in range(len(values))
                if t[i] >= start and lo_v < q[i] < hi_v)
    return keep


def reduce_file(src: str, dst: str, kind: str = "mux",
                vdd: float | None = None) -> dict:
    header, rows, values, ncol = parse(src)
    if kind == "bnd":
        if vdd is None:
            raise ReduceError("a boundary sweep needs --vdd, the level is "
                              "half the supply")
        keep = sorted(keep_indices_bnd(values, ncol, vdd))
    else:
        keep = sorted(keep_indices(values, ncol))
    with open(dst, "w", encoding="utf-8", newline="") as fh:
        for h in header:
            fh.write(h)
        for i in keep:
            fh.write(rows[i])
    return dict(src=src, dst=dst, rows_in=len(values), rows_out=len(keep),
                bytes_in=os.path.getsize(src), bytes_out=os.path.getsize(dst))


def verify_pair(src_dir: str, red_dir: str, tag: str) -> list[str]:
    import analyze_mux_sweep as A

    t_full, v_full = A.read_raw(os.path.join(src_dir, f"mux_{tag}.raw.txt"))
    t_red, v_red = A.read_raw(os.path.join(red_dir, f"mux_{tag}.raw.txt"))

    full = A.measure(t_full, v_full, src_dir, tag)
    red = A.measure(t_red, v_red, src_dir, tag)

    diffs = []
    for k in sorted(set(full) | set(red)):
        a, b = full.get(k), red.get(k)
        if isinstance(a, float) and isinstance(b, float):
            if a != b:
                diffs.append(f"{tag}.{k}: full {a!r}, reduced {b!r}")
        elif a != b:
            diffs.append(f"{tag}.{k}: full {a!r}, reduced {b!r}")
    return diffs


def verify_pair_bnd(src_dir: str, red_dir: str, tag: str, vdd: float) -> list[str]:
    import analyze_boundary_sweep as B

    name = f"bnd_{tag}.raw.txt"
    full = B.read_phase(src_dir, os.path.join(src_dir, name), vdd, BND_TAIL_NS)
    red = B.read_phase(src_dir, os.path.join(red_dir, name), vdd, BND_TAIL_NS)
    diffs = []
    for k in sorted(set(full) | set(red)):
        if full.get(k) != red.get(k):
            diffs.append(f"{tag}.{k}: full {full.get(k)!r}, reduced {red.get(k)!r}")
    return diffs


def copy_decks(src_dir: str, out_dir: str, prefix: str) -> tuple[int, int]:
    copied = replaced = 0
    for d in sorted(glob.glob(os.path.join(src_dir, prefix + "*.spice"))):
        dst = os.path.join(out_dir, os.path.basename(d))
        text = open(d).read()
        if os.path.exists(dst):
            if open(dst).read() == text:
                continue
            replaced += 1
        else:
            copied += 1
        open(dst, "w", newline="").write(text)
    return copied, replaced


def run(src_dir: str, out_dir: str, do_verify: bool, kind: str = "mux",
        vdd: float | None = None) -> int:
    prefix = "bnd_" if kind == "bnd" else "mux_"
    files = sorted(glob.glob(os.path.join(src_dir, prefix + "*.raw.txt")))
    if not files:
        raise ReduceError(f"no {prefix}*.raw.txt in {src_dir}")
    os.makedirs(out_dir, exist_ok=True)

    stats = []
    for f in files:
        stats.append(reduce_file(f, os.path.join(out_dir, os.path.basename(f)),
                                 kind, vdd))

    tot_in = sum(s["bytes_in"] for s in stats)
    tot_out = sum(s["bytes_out"] for s in stats)
    rows_in = sum(s["rows_in"] for s in stats)
    rows_out = sum(s["rows_out"] for s in stats)
    print(f"{len(stats)} files")
    print(f"  rows  {rows_in} to {rows_out}  ({100.0*rows_out/rows_in:.2f}%)")
    print(f"  bytes {tot_in/1e6:.1f} MB to {tot_out/1e6:.3f} MB "
          f"({100.0*tot_out/tot_in:.2f}%)")

    if not do_verify:
        print("\nnot verified. Run again with --verify before trusting these.")
        return 0

    copied, replaced = copy_decks(src_dir, out_dir, prefix)
    print(f"  copied {copied} decks alongside"
          + (f", replaced {replaced} that differed" if replaced else ""))

    tags = [os.path.basename(f)[4:-8] for f in files]
    print(f"\nverifying {len(tags)} decks against the real analyzer")
    all_diffs = []
    for tag in tags:
        if kind == "bnd":
            all_diffs += verify_pair_bnd(src_dir, out_dir, tag, vdd)
        else:
            all_diffs += verify_pair(src_dir, out_dir, tag)
    if all_diffs:
        print(f"\nFAIL: {len(all_diffs)} field(s) differ between full and reduced")
        for d in all_diffs[:20]:
            print(f"  {d}")
        return 1
    print(f"every field of every deck is identical, full against reduced")
    return 0


def selftest() -> int:
    import tempfile
    import math

    def write_wave(path, n=4000, period=1000, vdd=1.95, peak_at=None):
        with open(path, "w", newline="") as fh:
            fh.write(" time v(a) time v(b) time v(c)\n")
            for i in range(n):
                t = i * 1e-12
                ph = (i % period) / period
                a = vdd if ph < 0.5 else 0.0
                b = vdd if 0.05 < ph < 0.55 else 0.0
                c = vdd if 0.1 < ph < 0.6 else 0.0
                a += 0.0 if ph not in (0.0, 0.5) else 0.0
                if peak_at is not None and i == peak_at:
                    a = vdd * 1.2
                fh.write(f" {t:.8e} {a:.8e} {t:.8e} {b:.8e} {t:.8e} {c:.8e}\n")

    checks = []

    d = tempfile.mkdtemp()
    src = os.path.join(d, "mux_A00.raw.txt")
    write_wave(src)
    dst = os.path.join(d, "reduced.raw.txt")
    st = reduce_file(src, dst)
    checks.append((f"reduction keeps {st['rows_out']} of {st['rows_in']} rows",
                   st["rows_out"] < st["rows_in"]))

    _, _, vf, nc = parse(src)
    _, _, vr, _ = parse(dst)
    def level_of(vals):
        tap = [v[1] for v in vals]
        sel = [v[3] for v in vals]
        return 0.5 * max(max(tap), max(sel))
    checks.append((f"threshold preserved: {level_of(vf):.9e} against "
                   f"{level_of(vr):.9e}", level_of(vf) == level_of(vr)))

    src2 = os.path.join(d, "mux_A01.raw.txt")
    write_wave(src2, peak_at=1234)
    dst2 = os.path.join(d, "reduced2.raw.txt")
    reduce_file(src2, dst2)
    _, _, v2f, _ = parse(src2)
    _, _, v2r, _ = parse(dst2)
    checks.append((f"a lone peak that sets the threshold survives: "
                   f"{level_of(v2f):.9e} against {level_of(v2r):.9e}",
                   level_of(v2f) == level_of(v2r)))

    checks.append((f"last timepoint preserved: {vf[-1][0]:.6e} against "
                   f"{vr[-1][0]:.6e}", vf[-1][0] == vr[-1][0]))

    def cross_count(vals, col, lvl):
        v = [x[col] for x in vals]
        return sum(1 for i in range(1, len(v))
                   if (v[i-1] < lvl <= v[i]) or (v[i-1] > lvl >= v[i]))
    lvl = level_of(vf)
    same = all(cross_count(vf, c, lvl) == cross_count(vr, c, lvl)
               for c in (1, 3, 5))
    checks.append(("every crossing survives and none is invented on any of the "
                   "three signals", same))

    orig = set(open(src).read().splitlines())
    red = [l for l in open(dst).read().splitlines() if l.strip()
           and not l.strip().startswith("time")]
    checks.append((f"every kept row is a byte-for-byte copy ({len(red)} rows)",
                   all(l in orig for l in red)))

    bad = os.path.join(d, "mux_bad.raw.txt")
    open(bad, "w").write("time v(a)\nnothing here\n")
    try:
        reduce_file(bad, os.path.join(d, "out.txt"))
        caught = False
    except ReduceError as exc:
        caught = "no numeric rows" in str(exc)
    checks.append(("a waveform file with no data is refused", caught))

    odd = os.path.join(d, "mux_odd.raw.txt")
    open(odd, "w").write("time v(a) v(b)\n1.0 2.0 3.0\n")
    try:
        reduce_file(odd, os.path.join(d, "out2.txt"))
        caught2 = False
    except ReduceError as exc:
        caught2 = "expected" in str(exc)
    checks.append(("an unexpected column layout is refused", caught2))

    import analyze_boundary_sweep as B
    vdd = 1.95
    bd = tempfile.mkdtemp()
    B._synth(bd, 0, vdd, 1.13e-9, 12.3e-9, 0.36e-9, 0.541e-9, 120e-12)
    B._synth(bd, 1, vdd, 1.13e-9, 12.4e-9, 0.36e-9, 0.541e-9, 120e-12,
             hang=True)
    raw0 = os.path.join(bd, "bnd_00.raw.txt")
    lines = open(raw0).read().splitlines()
    for j in range(len(lines) - 60, len(lines)):
        p = lines[j].split()
        p[5] = "%.6e" % (float(p[5]) + 1e-4 * ((j % 3) - 1))
        lines[j] = " ".join(p)
    open(raw0, "w", newline="\n").write("\n".join(lines) + "\n")

    def reduce_bnd(out):
        os.makedirs(out, exist_ok=True)
        return [reduce_file(os.path.join(bd, "bnd_%02d.raw.txt" % k),
                            os.path.join(out, "bnd_%02d.raw.txt" % k),
                            "bnd", vdd) for k in (0, 1)]

    st_b = reduce_bnd(os.path.join(bd, "red"))
    diffs = (verify_pair_bnd(bd, os.path.join(bd, "red"), "00", vdd)
             + verify_pair_bnd(bd, os.path.join(bd, "red"), "01", vdd))
    checks.append((f"boundary mode keeps {st_b[0]['rows_out']} of "
                   f"{st_b[0]['rows_in']} rows and the boundary analyzer reads "
                   f"every field the same, hung q included", not diffs
                   and st_b[0]["rows_out"] < st_b[0]["rows_in"]))

    global BND_FINAL_ROWS
    saved, BND_FINAL_ROWS = BND_FINAL_ROWS, 1
    try:
        reduce_bnd(os.path.join(bd, "red1"))
        d1 = verify_pair_bnd(bd, os.path.join(bd, "red1"), "00", vdd)
    finally:
        BND_FINAL_ROWS = saved
    checks.append(("boundary mode without the last-50 rule moves the final "
                   "level, and verify sees it", any(".final:" in x for x in d1)))

    try:
        reduce_file(raw0, os.path.join(bd, "x.txt"), "bnd", None)
        caught3 = False
    except ReduceError as exc:
        caught3 = "--vdd" in str(exc)
    checks.append(("a boundary reduction without --vdd is refused", caught3))

    d4 = tempfile.mkdtemp()
    src4, out4 = os.path.join(d4, "src"), os.path.join(d4, "out")
    os.makedirs(src4)
    os.makedirs(out4)
    for name, run_deck, old_deck in (("mux_C00.spice", "new\n", "old\n"),
                                      ("mux_C01.spice", "same\n", "same\n"),
                                      ("mux_C02.spice", "fresh\n", None)):
        open(os.path.join(src4, name), "w").write(run_deck)
        if old_deck is not None:
            open(os.path.join(out4, name), "w").write(old_deck)
    got4 = copy_decks(src4, out4, "mux_")
    kept = open(os.path.join(out4, "mux_C00.spice")).read()
    checks.append((f"a rerun's deck replaces an older one of the same name "
                   f"(new, replaced: {got4})",
                   got4 == (1, 1) and kept == "new\n"))

    import shutil
    shutil.rmtree(d, ignore_errors=True)
    shutil.rmtree(bd, ignore_errors=True)

    print("selftest")
    bad_n = 0
    for line, ok in checks:
        bad_n += not ok
        print(f"  {'pass' if ok else 'FAIL'}  {line}")
    print(f"{len(checks) - bad_n} of {len(checks)} checks pass")
    return 1 if bad_n else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", help="directory holding the full mux_*.raw.txt")
    ap.add_argument("--out", help="where to write the reduced copies")
    ap.add_argument("--verify", action="store_true",
                    help="run the real analyzer over both and diff every field")
    ap.add_argument("--kind", choices=("mux", "bnd"), default="mux",
                    help="mux for the selector sweep, bnd for a boundary sweep")
    ap.add_argument("--vdd", type=float, default=None,
                    help="supply of a boundary sweep, 1.95 at ff")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if not args.dir or not args.out:
        ap.error("--dir and --out are required")
    return run(args.dir, args.out, args.verify, args.kind, args.vdd)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ReduceError as exc:
        print(f"reduce_raw: {exc}", file=sys.stderr)
        raise SystemExit(2)
