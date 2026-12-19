#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Run the mismatch boundary decks: for one draw, bracket the enable time
where the count steps and bisect it, reading every deck for a flop that
hangs, a runt on a counter output, or stages that disagree."""
import sys, os, subprocess, time, csv, json
import mm_deck

G = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "spice",
                 "gono", "bnd3") + "/"
CORNERS = {
    "ff": dict(base=G + "B00_5ps/bnd_03.spice", vdd=1.95, centre=None,
               halves=(0.06, 0.2, 0.6), tol=1.0, tail=4.0, flat=1.5),
    "ss": dict(base=G + "B00_ss_5ps/bnd_00.spice", vdd=1.6, centre=None,
               halves=(0.15, 0.5, 1.8), tol=2.0, tail=8.0, flat=2.0),
}
VDD = 1.95
BASE = None
CFG = None
def setup(corner, centre):
    global VDD, BASE, CFG
    CFG = dict(CORNERS[corner]); CFG["centre"] = centre; CFG["corner"] = corner
    VDD = CFG["vdd"]; BASE = open(CFG["base"]).read()

def read_raw(path):
    f = open(path)
    names = f.readline().split()
    cols = [[] for _ in names]
    for line in f:
        p = line.split()
        if len(p) != len(names): continue
        for c, v in zip(cols, p): c.append(float(v))
    out = {"t": cols[0]}
    for i in range(1, len(names), 2):
        out[names[i]] = cols[i]
    return out

def toggles(t, v, t0=1.3e-9):
    state = None; ev = []; peak = 0.0; cur = 0.0; armed = False
    for ti, vi in zip(t, v):
        if ti < t0: continue
        if state is None:
            state = 1 if vi > VDD / 2 else 0; continue
        dev = (vi / VDD) if state == 0 else (VDD - vi) / VDD
        if dev >= 0.8:
            state ^= 1; ev.append((ti, state)); cur = 0.0; armed = False
        elif not armed:
            armed = dev < 0.05
        else:
            cur = max(cur, dev)
            if dev < 0.05:
                peak = max(peak, cur); cur = 0.0
    return ev, max(peak, cur)

def half_cross(t, v, t0=1.3e-9):
    n = 0; x = []
    for i in range(1, len(t)):
        if t[i] < t0: continue
        a, b = v[i - 1] - VDD / 2, v[i] - VDD / 2
        if a * b < 0 or (a == 0 and b != 0):
            n += 1
            x.append((t[i - 1] + (t[i] - t[i - 1]) * (-a) / (b - a), b > 0))
    return x

def last_high(t, v):
    x = half_cross(t, v)
    ups = [i for i, (tt, up) in enumerate(x) if up]
    if not ups: return None
    i = ups[-1]
    if i + 1 >= len(x): return None
    return (x[i + 1][0] - x[i][0]) * 1e12

def analyse(raw, en_fall_ns, stages=2):
    d = read_raw(raw)
    t = d["t"]; r = {}
    qs = [d["v(q%d)" % i] for i in range(stages)]
    T = []; 
    for i, q in enumerate(qs):
        ev, peak = toggles(t, q)
        T.append(len(ev)); r["q%d_runt_peak" % i] = round(peak, 4)
        r["q%d_half" % i] = len(half_cross(t, q))
    r["T"] = T
    sel = d["v(u_puf_u_core_sel_ro)"]
    ev, peak = toggles(t, sel)
    r["sel_rises"] = sum(1 for _, s in ev if s == 1)
    r["sel_runt_peak"] = round(peak, 4)
    r["sel_last_high_ps"] = last_high(t, sel)
    r["tap_last_high_ps"] = last_high(t, d["v(b_out)"])
    # settled: the last 2 ns flat and at a rail
    tend = t[-1]; ok = True; fin = []
    for q in qs:
        tail = [v for ti, v in zip(t, q) if ti > tend - CFG["flat"] * 1e-9]
        rail = min(abs(tail[-1]), abs(VDD - tail[-1]))
        ok &= rail < 0.05 * VDD and max(tail) - min(tail) < 0.02
        fin.append(1 if tail[-1] > VDD / 2 else 0)
    r["settled"] = ok
    r["final"] = sum(b << i for i, b in enumerate(fin))
    # last moment any counter output is between 10 and 90 percent
    last = 0.0
    for q in qs:
        for ti, v in zip(t, q):
            if 0.1 * VDD < v < 0.9 * VDD: last = max(last, ti)
    r["settle_after_fall_ps"] = round((last - en_fall_ns * 1e-9) * 1e12, 1)
    r["ripple_ok"] = all(T[i + 1] == T[i] // 2 for i in range(stages - 1))
    r["final_ok"] = r["final"] == (T[0] % (1 << stages)) if T[1:] else True
    r["half_ok"] = all(r["q%d_half" % i] == T[i] for i in range(stages))
    r["count"] = T[0]
    return r

def one(seed, k, fall, log, done):
    key = round(fall, 5)
    if key in done: return done[key]
    tag = "%s_s%d_k%g_%.4f" % (CFG["corner"], seed, k, fall)
    txt, st = mm_deck.build(BASE, fall, seed, k, short=True, stages=2,
                            flat=True, tag=tag, tail_ns=CFG["tail"])
    open(tag + ".spice", "w").write(txt)
    t0 = time.time()
    p = subprocess.run(["ngspice", "-b", tag + ".spice"],
                       stdout=open(tag + ".log", "w"),
                       stderr=subprocess.STDOUT)
    r = analyse(tag + ".raw.txt", fall)
    r.update(corner=CFG["corner"], seed=seed, k=k, en_fall_ns=fall,
             secs=round(time.time() - t0))
    os.remove(tag + ".raw.txt")
    log.write(json.dumps(r) + "\n"); log.flush()
    done[key] = r
    return r

def already(path, seed, k):
    """Decks of this draw that an earlier, interrupted run logged."""
    done = {}
    if not os.path.exists(path): return done
    for line in open(path):
        r = json.loads(line)
        if (r.get("corner"), r.get("seed"), r.get("k")) == \
                (CFG["corner"], seed, k) and "count" in r:
            done[round(r["en_fall_ns"], 5)] = r
    return done

def draw(seed, k, log, done=None):
    done = {} if done is None else done
    lo = hi = None
    centre, tol_ps = CFG["centre"], CFG["tol"]
    for half in CFG["halves"]:
        a = one(seed, k, round(centre - half, 4), log, done)
        b = one(seed, k, round(centre + half, 4), log, done)
        if a["count"] != b["count"]:
            lo, hi = a, b; break
    if lo is None:
        log.write(json.dumps({"seed": seed, "k": k,
                              "error": "no bracket"}) + "\n"); return
    while (hi["en_fall_ns"] - lo["en_fall_ns"]) * 1e3 > tol_ps:
        mid = round((lo["en_fall_ns"] + hi["en_fall_ns"]) / 2, 4)
        if mid in (lo["en_fall_ns"], hi["en_fall_ns"]): break
        m = one(seed, k, mid, log, done)
        if m["count"] == lo["count"]: lo = m
        else: hi = m

if __name__ == "__main__":
    setup(sys.argv[1], float(sys.argv[2])); out = sys.argv[3]
    log = open(out, "a")
    for spec in sys.argv[4:]:
        seed, k = spec.split(":")
        draw(int(seed), float(k), log, already(out, int(seed), float(k)))
    log.write(json.dumps({"finished": sys.argv[4:]}) + "\n")
