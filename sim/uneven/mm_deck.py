#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""The stop boundary through B00 with every transistor given its own
threshold offset, and the first counter stages wired as the netlist has
them."""
import os, re, random, math

PDK_ROOT = os.environ.get("PDK_ROOT", "")
PDK = PDK_ROOT + "/sky130A"
CELLS = PDK + "/libs.ref/sky130_fd_sc_hd/spice/sky130_fd_sc_hd.spice"
SLOPE = {  # V*um, models/parameters/invariant.spice at fd_pr 403964dc
    "sky130_fd_pr__nfet_01v8": 0.003356,
    "sky130_fd_pr__pfet_01v8_hvt": 0.0055,
    "sky130_fd_pr__special_nfet_01v8": None,   # filled in main
}
# nom SPEF of run 83, pF -> F
CAP = {"q0": 2.42123e-15, "d0": 0.30411e-15, "ck1": 0.702942e-15,
       "q1": 1.80076e-15, "d1": 0.86513e-15, "ck2": 0.553253e-15,
       "q2": 15.7331e-15, "d2": 0.533417e-15, "ck3": 0.652707e-15}

PINCAP = 1.8e-15

_cells = None
def cells():
    global _cells
    if _cells is None:
        _cells = {}
        cur = None
        for line in open(CELLS):
            t = line.split()
            if not t: continue
            if t[0].lower() == ".subckt":
                cur = (t[2:], []); _cells[t[1]] = cur
            elif t[0].lower() == ".ends":
                cur = None
            elif cur is not None and t[0][0] in "Xx":
                cur[1].append(t)
            elif cur is not None and t[0][0] not in "*+.":
                raise SystemExit("unexpected device in a cell: " + line)
    return _cells

def um(tok):
    v = tok.split("=")[1]
    assert v.endswith("u"), v
    return float(v[:-1]) * 1e-6     # '650000u' under scale 1e-6 is 0.65 um

def flatten(inst, nets, cell, rng, k, stats):
    ports, devs = cells()[cell]
    assert len(ports) == len(nets), (inst, cell, nets)
    m = dict(zip(ports, nets))
    out = []
    for t in devs:
        name, d, g, s, b, model = t[:6]
        par = t[6:]
        w = um([p for p in par if p.startswith("w=")][0])
        l = um([p for p in par if p.startswith("l=")][0])
        loc = lambda n: m[n] if n in m else "%s.%s" % (inst, n)
        gnet = loc(g)
        sig = SLOPE[model] / math.sqrt(w * l)
        dv = rng.gauss(0.0, sig) * k if k else 0.0
        stats.append((model, sig, dv))
        gdev = "%s.%s.g" % (inst, name)
        out.append("Vmm_%s_%s %s %s dc %.6e" % (inst, name, gnet, gdev, dv))
        out.append("X%s_%s %s %s %s %s %s %s" % (
            inst, name, loc(d), gdev, loc(s), loc(b), model, " ".join(par)))
    return out

def build(base_text, en_fall_ns, seed, k, short=True, stages=2, flat=True,
          tag="mm", tail_ns=3.0):
    rng = random.Random(seed)
    stats = []
    L = ["* stop boundary through B00, per-transistor threshold offsets",
         "* seed %d, k %.2f times the PDK vth0 slope, enable falls %.4f ns"
         % (seed, k, en_fall_ns)]
    rise = 1.5 if short else 2.0
    supply = re.search(r"\.param SUPPLY=(\S+)", base_text).group(1)
    xs = []
    for line in base_text.splitlines():
        t = line.split()
        if not t: continue
        if line.startswith(".lib") or line.startswith(".include"):
            L.append(line.replace("/home/pc/pdks", PDK_ROOT)); continue
        if t[0] in (".temp", ".param") or t[0] in ("Vdd", "Vone"):
            L.append(line); continue
        if t[0] == "Ven":
            L.append("Ven EN 0 PULSE(0 %s %.4fn 50p 50p %.4fn 1)"
                     % (supply, rise, en_fall_ns - rise)); continue
        if t[0] == "Vrstn":
            L.append(line); continue
        if t[0][0] == "C":
            L.append(line); continue
        if t[0][0] == "X":
            if t[0] in ("Xff", "Xff_inv") and stages:
                continue
            xs.append(t)
    if stages:
        clk = "u_puf_u_core_sel_ro"
        for i in range(stages):
            q, d, nx = "q%d" % i, "d%d" % i, "ck%d" % (i + 1)
            xs.append(["Xff%d" % i, clk, d, "RSTN", "0", "0", "VPWR", "VPWR",
                       q, "sky130_fd_sc_hd__dfrtp_2"])
            xs.append(["Xd%d" % i, q, "0", "0", "VPWR", "VPWR", d,
                       "sky130_fd_sc_hd__inv_2"])
            xs.append(["Xc%d" % i, q, "0", "0", "VPWR", "VPWR", nx,
                       "sky130_fd_sc_hd__inv_2"])
            L.append("Ccnt_%s %s 0 %.6e" % (q, q, CAP[q] + PINCAP))
            for n in (d, nx):
                L.append("Ccnt_%s %s 0 %.6e" % (n, n, CAP[n]))
            clk = nx
        L.append("Cpin_%s %s 0 %.6e" % (clk, clk, PINCAP))
    for t in xs:
        inst, nets, cell = t[0][1:], t[1:-1], t[-1]
        if flat:
            L += flatten(inst, nets, cell, rng, k, stats)
        else:
            L.append(" ".join(t))
    sv = ("v(b_out) v(u_puf_u_core_sel_ro) " +
          (" ".join("v(q%d)" % i for i in range(stages)) + " v(ck1)"
           if stages else "v(q)"))
    L += [".save " + sv,
          ".tran 1p %.4fn" % (en_fall_ns + (tail_ns if short else 12.06)),
          ".control", "run", "set wr_vecnames",
          "wrdata %s.raw.txt %s" % (tag, sv), "quit", ".endc", ".END"]
    return "\n".join(L) + "\n", stats

def init_slopes():
    txt = open(PDK + "/libs.tech/ngspice/parameters/invariant.spice").read()
    for model in list(SLOPE):
        m = re.search(r"\+\s*%s__vth0_slope\s*=\s*(\S+)" % model, txt)
        if m:
            got = float(m.group(1))
            if SLOPE[model] is None: SLOPE[model] = got
            assert abs(SLOPE[model] - got) < 1e-12, (model, got)
        elif SLOPE[model] is None:
            SLOPE[model] = SLOPE["sky130_fd_pr__nfet_01v8"]
init_slopes()

if __name__ == "__main__":
    import sys
    base = open(sys.argv[1]).read()
    txt, st = build(base, float(sys.argv[2]), int(sys.argv[3]),
                    float(sys.argv[4]), short=sys.argv[5] == "short",
                    stages=int(sys.argv[6]), flat=sys.argv[7] == "flat",
                    tag=sys.argv[8])
    open(sys.argv[8] + ".spice", "w").write(txt)
    import statistics
    for model in SLOPE:
        s = [x for x in st if x[0] == model]
        if s:
            print(model, len(s), "sigma mV %.1f..%.1f" % (
                1e3 * min(x[1] for x in s), 1e3 * max(x[1] for x in s)),
                "drawn sd mV %.1f" % (
                    1e3 * statistics.pstdev(x[2] for x in s)))
    print("slopes", SLOPE)
