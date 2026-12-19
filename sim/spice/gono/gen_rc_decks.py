#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""One Arm A ring rebuilt with the SPEF's real RC network."""

import argparse
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
DEFAULT_SPEF = os.path.join(
    PROJ, "dualarm", "build_current", "tt_um_nikodemetrashvili20_ro_puf.nom.spef")
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..")))
from pdk_paths import atomic_write_text, sky130_spice_paths, spice_path

NINV, TAP = 30, 15
CORNERS = {
    "tt": dict(section="tt", temp=27,  supply=1.80),
    "ss": dict(section="ss", temp=100, supply=1.60),
    "ff": dict(section="ff", temp=-40, supply=1.95),
}

ARMS = {
    "A": ("u_puf.u_core.g_ro_bank[{ro}].u_ro.", 0),
    "C": ("u_puf.u_core.g_armc[{ro}].u_roc.", 1),
}


def parse_spef(path):
    txt = open(path).read()
    names = {k: v.replace("\\", "")
             for k, v in re.findall(r'^\*(\d+)\s+(\S+)\s*$', txt, re.M)}
    nets = {}
    for m in re.finditer(r'^\*D_NET \*(\d+)\s+([0-9.eE+-]+)\s*\n(.*?)^\*END',
                         txt, re.S | re.M):
        num, total, body = m.group(1), float(m.group(2)), m.group(3)
        conn = re.findall(r'^\*I \*(\d+):(\S+)\s+([IO])\s', body, re.M)
        caps, res = [], []
        cs = re.search(r'^\*CAP\n(.*?)(?=^\*RES|\Z)', body, re.S | re.M)
        rs = re.search(r'^\*RES\n(.*?)\Z', body, re.S | re.M)
        for line in (cs.group(1).splitlines() if cs else []):
            p = line.split()
            if len(p) == 3:
                caps.append((p[1], None, float(p[2])))
            elif len(p) == 4:
                caps.append((p[1], p[2], float(p[3])))
        for line in (rs.group(1).splitlines() if rs else []):
            p = line.split()
            if len(p) == 4:
                res.append((p[1], p[2], float(p[3])))
        nets[num] = dict(total=total, conn=conn, caps=caps, res=res)
    return names, nets


def node_name(spef_node, names, ro, arm="A"):
    num, _, pin = spef_node.lstrip("*").partition(":")
    full = names.get(num)
    if full is None:
        return None
    prefix = ARMS[arm][0].format(ro=ro)
    if full.startswith(prefix):
        leaf = full[len(prefix):]
        m = re.fullmatch(r'g_inv\[(\d+)\]\.u_inv', leaf)
        if m:
            return f"i{int(m.group(1)) + ARMS[arm][1]}_{pin}"
        if leaf == "u_nand":
            return "EN" if pin == "A" else f"nand_{pin}"
        if leaf == "u_buf":
            return f"buf_{pin}"
        if re.fullmatch(r'n\[\d+\]|out', leaf) and pin.isdigit():
            return f"s{num}_{pin}"
        return None
    return None


def ring_nets(names, ro, arm="A"):
    prefix = ARMS[arm][0].format(ro=ro)
    want = {f"{prefix}n[{k}]": f"n{k}" for k in range(NINV + 1)}
    want[f"{prefix}out"] = "out"
    inv = {v: k for k, v in names.items()}
    return {lbl: inv[nm] for nm, lbl in want.items() if nm in inv}


def cells(ro, lumped, arm="A"):
    out = [f"* --- Arm {arm} oscillator {ro}: nand + {NINV} inverters + tap buffer ---"]
    if lumped:
        out.append(f"Xnand EN n{NINV} 0 0 VPWR VPWR n0 sky130_fd_sc_hd__nand2_1")
        for k in range(1, NINV + 1):
            out.append(f"Xi{k} n{k-1} 0 0 VPWR VPWR n{k} sky130_fd_sc_hd__inv_1")
        out.append(f"Xbuf n{TAP} 0 0 VPWR VPWR out sky130_fd_sc_hd__buf_1")
    else:
        out.append("Xnand EN nand_B 0 0 VPWR VPWR nand_Y sky130_fd_sc_hd__nand2_1")
        for k in range(1, NINV + 1):
            out.append(f"Xi{k} i{k}_A 0 0 VPWR VPWR i{k}_Y sky130_fd_sc_hd__inv_1")
        out.append("Xbuf buf_A 0 0 VPWR VPWR buf_X sky130_fd_sc_hd__buf_1")
    return out


def shared_node(lbl):
    return "out" if lbl == "out" else lbl


def build(ro, spef_path, cn, lumped, arm="A"):
    names, nets = parse_spef(spef_path)
    labels = ring_nets(names, ro, arm)
    missing = [l for l in [f"n{k}" for k in range(NINV + 1)] if l not in labels]
    if missing:
        raise SystemExit(f"oscillator {ro}: SPEF lacks ring nets {missing[:5]}")

    body, stats = [], dict(res=0, cg=0, ccoup=0, cgrounded_ext=0, shorted=0,
                           coup_listed_twice=0)
    seen_coup = {}

    for lbl, num in sorted(labels.items()):
        net = nets[num]
        if lumped:
            if net["total"] > 0:
                body.append(f"C{lbl}_tot {shared_node(lbl)} 0 {net['total']*1e-12:.6e}")
                stats["cg"] += 1
            continue
        for a, b, ohm in net["res"]:
            na, nb = node_name(a, names, ro, arm), node_name(b, names, ro, arm)
            if na is None or nb is None or na == nb:
                stats["shorted"] += 1
                continue
            body.append(f"R{lbl}_{stats['res']} {na} {nb} {ohm:.4f}")
            stats["res"] += 1
        for a, b, pf in net["caps"]:
            na = node_name(a, names, ro, arm)
            nb = node_name(b, names, ro, arm) if b else None
            if na is None and nb is None:
                continue
            if b is None:
                body.append(f"Cg{stats['cg']} {na} 0 {pf*1e-12:.6e}")
                stats["cg"] += 1
            elif na is not None and nb is not None:
                key = (min(na, nb), max(na, nb))
                if key in seen_coup:
                    if abs(seen_coup[key] - pf) > 1e-9:
                        raise SystemExit(
                            f"oscillator {ro}: coupling {key} appears twice with "
                            f"different values, {seen_coup[key]} and {pf} pF")
                    stats["coup_listed_twice"] += 1
                    continue
                seen_coup[key] = pf
                body.append(f"Cc{stats['ccoup']} {na} {nb} {pf*1e-12:.6e}")
                stats["ccoup"] += 1
            else:
                keep = na if na is not None else nb
                body.append(f"Cx{stats['cgrounded_ext']} {keep} 0 {pf*1e-12:.6e}")
                stats["cgrounded_ext"] += 1

    corner, cellspice = sky130_spice_paths()
    v = cn["supply"]
    head = [f"* Arm {arm} oscillator {ro}: {'lumped D_NET caps' if lumped else 'distributed RC from SPEF'}",
            "* auto-generated by gen_rc_decks.py",
            f".lib {spice_path(corner)} {cn['section']}",
            f".include {spice_path(cellspice)}"]
    if cn["temp"] != 27:
        head.append(f".temp {cn['temp']:g}")
    head += [f".param SUPPLY={v:g}",
             "Vdd VPWR 0 {SUPPLY}",
             f"Ven EN 0 PULSE(0 {v:g} 2n 50p 50p 1 2)",
             ""]
    probe = "out" if lumped else "buf_X"
    tail = ["",
            f".save v({probe})",
            ".tran 1p 140n",
            ".control",
            "run",
            f"meas tran tp TRIG v({probe}) VAL={v/2:g} RISE=5 "
            f"TARG v({probe}) VAL={v/2:g} RISE=25",
            "let f = 20 / tp",
            "print f",
            ".endc",
            ".end"]
    return "\n".join(head + cells(ro, lumped, arm) + [""] + body + tail) + "\n", stats


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ro", type=int, required=True,
                    help="oscillator index 0..15")
    ap.add_argument("--arm", default="A", choices=sorted(ARMS),
                    help="A (default) or C, the hand-placed arm")
    ap.add_argument("--spef", default=DEFAULT_SPEF)
    ap.add_argument("--corner", default="tt", choices=sorted(CORNERS))
    ap.add_argument("--output-dir", default="/tmp/rc")
    args = ap.parse_args(argv)

    cn = CORNERS[args.corner]
    os.makedirs(args.output_dir, exist_ok=True)
    sfx = "" if args.corner == "tt" else f"_{args.corner}"
    for lumped in (True, False):
        text, stats = build(args.ro, args.spef, cn, lumped, args.arm)
        kind = "lumped" if lumped else "rc"
        path = os.path.join(args.output_dir, f"ro{args.ro:02d}{sfx}_{kind}.spice")
        atomic_write_text(path, text)
        if lumped:
            print(f"{os.path.basename(path)}: {stats['cg']} lumped caps")
        else:
            print(f"{os.path.basename(path)}: {stats['res']} resistors, "
                  f"{stats['cg']} grounded caps, {stats['ccoup']} real coupling caps, "
                  f"{stats['cgrounded_ext']} external couplings grounded, "
                  f"{stats['coup_listed_twice']} second listings dropped")
    print(f"corner {args.corner}: {cn['temp']:g} C, {cn['supply']:g} V")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
