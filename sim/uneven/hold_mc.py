#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Hold and reset-removal slack of run 83 when the silicon is uneven."""
import re, sys, random, statistics, json

EARLY, LATE = 0.95, 1.05
NUM = r"-?\d+\.\d+"
PIN = re.compile(r"([\^v])\s+(\S+)\s+\((\S+)\)\s*$")

def parse(path):
    paths, cur = [], None
    for raw in open(path):
        line = raw.rstrip("\n")
        if line.startswith("Startpoint:"):
            cur = {"start": line.split()[1], "arr": [], "cap": [],
                   "side": "arr", "terms": {}}
            paths.append(cur)
            continue
        if cur is None:
            continue
        if line.startswith("Endpoint:"):
            cur["end"] = line.split()[1]; continue
        if line.startswith("Path Group:"):
            cur["group"] = line.split()[2]; continue
        s = line.strip()
        nums = re.findall(NUM, s)
        if s.endswith("data arrival time") and "arrival" not in cur["terms"]:
            cur["terms"]["arrival"] = float(nums[-1]); cur["side"] = "cap"
            continue
        for key in ("clock uncertainty", "clock reconvergence pessimism",
                    "library hold time", "library removal time",
                    "input external delay", "output external delay"):
            if s.endswith(key):
                cur["terms"][key] = float(nums[0])
        if s.endswith("data required time") and "required" not in cur["terms"]:
            cur["terms"]["required"] = float(nums[-1]); cur["side"] = "done"
        if "slack (" in s:
            cur["terms"]["slack"] = float(nums[0])
        m = PIN.search(s)
        if m and cur["side"] in ("arr", "cap"):
            pin, cell = m.group(2), m.group(3)
            head = s[:m.start()]
            n = re.findall(NUM, head)
            if cell in ("in", "out"):
                kind, inst = "port", pin
                d = float(n[-2])
            elif len(n) >= 4:          # fanout cap slew delay time: an output
                kind, inst = "cell", pin.rsplit("/", 1)[0]
                d = float(n[-2])
            else:                      # slew delay time: wire into this pin
                kind, inst = "wire", pin
                d = float(n[-2])
            cur[cur["side"]].append((kind, inst, d, cell))
    return paths

def rebuild(p):
    t = p["terms"]
    arr = (sum(d for _, _, d, _ in p["arr"])
           + t.get("input external delay", 0.0))
    cap = sum(d for _, _, d, _ in p["cap"])
    req = (cap + t.get("clock uncertainty", 0.0)
           + t.get("clock reconvergence pessimism", 0.0)
           + t.get("library hold time", 0.0)
           + t.get("library removal time", 0.0)
           + t.get("output external delay", 0.0))
    return arr, req, arr - req

def internal(p):
    """flop to flop or flop to reset pin: both ends on the chip's clock"""
    t = p["terms"]
    return ("input external delay" not in t
            and "output external delay" not in t)

def slack_var(p, f, wire=1.0, lib=1.0):
    """slack with the derate and the uncertainty out, cell i scaled f(i)"""
    t = p["terms"]
    def scale(kind, inst):
        if kind == "cell":
            return f(inst)
        return wire if kind == "wire" else 1.0
    s = 0.0
    for kind, inst, d, _ in p["arr"]:
        s += d / EARLY * scale(kind, inst)
    for kind, inst, d, _ in p["cap"]:
        s -= d / LATE * scale(kind, inst)
    s -= lib * (t.get("library hold time", 0.0)
                + t.get("library removal time", 0.0))
    return s

def clock_cells(paths):
    ck = set()
    for p in paths:
        for kind, inst, d, cell in p["cap"]:
            if kind == "cell": ck.add(inst)
        for kind, inst, d, cell in p["arr"]:
            if kind == "cell" and inst.startswith("clkbuf"):
                ck.add(inst)
    return ck

def main():
    rpt = sys.argv[1]; label = sys.argv[2] if len(sys.argv) > 2 else rpt
    paths = parse(rpt)
    out = {"report": label, "paths": len(paths)}
    # 1. parser check: every slack back from its own stages
    worst_err = 0.0
    for p in paths:
        arr, req, sl = rebuild(p)
        worst_err = max(worst_err, abs(sl - p["terms"]["slack"]),
                        abs(arr - p["terms"]["arrival"]),
                        abs(req - p["terms"]["required"]))
    out["rebuild_worst_err_ns"] = worst_err
    assert worst_err < 1.5e-5, worst_err  # 6 printed decimals, up to 30 stages
    rep = min(p["terms"]["slack"] for p in paths)
    out["reported_worst_slack_ns"] = rep
    ins = [p for p in paths if internal(p)]
    out["internal_paths"] = len(ins)
    out["by_group"] = {g: sum(1 for p in ins if p["group"] == g)
                       for g in ("clk", "asynchronous")}
    # 2. derate check: a cell on both sides gives one nominal delay
    seen, bad = {}, 0
    for p in ins:
        for side, k in (("arr", EARLY), ("cap", LATE)):
            for kind, inst, d, cell in p[side]:
                if kind != "cell" or not inst.startswith("clkbuf"): continue
                d0 = round(d / k, 5)
                seen.setdefault(inst, set()).add(d0)
    out["clock_buffers"] = len(seen)
    out["clock_buffers_more_than_one_nominal"] = sum(
        1 for v in seen.values() if max(v) - min(v) > 2e-5)
    # 3. nominal, no derate, no uncertainty
    nom = sorted((slack_var(p, lambda i: 1.0), p) for p in ins)
    out["nominal_worst"] = [(round(s, 4), p["start"], p["end"], p["group"])
                            for s, p in nom[:5]]
    ck = clock_cells(ins)
    # 4. every data cell faster by g, clock tree left alone
    def worst_at(g, h=1.0, wire=1.0):
        return min(slack_var(p, lambda i: 1.0 if i in ck else g,
                             wire=wire, lib=h) for p in ins)
    out["data_scaled"] = {str(g): round(worst_at(g), 4)
                          for g in (1.0, 1/1.07, 1/1.28, 0.5, 0.33, 0.25)}
    lo, hi = 0.0, 1.0
    for _ in range(40):
        mid = (lo + hi) / 2
        if worst_at(mid) < 0: lo = mid
        else: hi = mid
    out["data_scale_at_first_violation"] = round(hi, 4)
    # clock tree slower by c with data fixed (skew grows with it)
    out["clock_scaled"] = {str(c): round(min(
        slack_var(p, lambda i: c if i in ck else 1.0) for p in ins), 4)
        for c in (1.0, 1.5, 2.0, 3.0)}
    # 5. Monte Carlo, each cell its own factor, plus the 1.28 speed-up
    random.seed(20261110)
    insts = sorted({i for p in ins for side in ("arr", "cap")
                    for k, i, d, c in p[side] if k == "cell"})
    out["cells_varied"] = len(insts)
    mc = {}
    groups = {"hold": [p for p in ins if p["group"] == "clk"],
              "release": [p for p in ins if p["group"] == "asynchronous"]}
    def libterm(p):
        t = p["terms"]
        return (t.get("library hold time", 0.0)
                + t.get("library removal time", 0.0))
    for sigma in (0.05, 0.10, 0.20, 0.30):
        for g in (1.0, 1/1.28):
            N = 20000
            res = {(gn, lib): [] for gn in groups for lib in (1.0, 2.0)}
            for _ in range(N):
                f = {i: max(0.05, random.gauss(1.0, sigma)) *
                        (1.0 if i in ck else g) for i in insts}
                wf = random.gauss(1.0, 0.10)
                for gn, ps in groups.items():
                    base = [(slack_var(p, f.__getitem__, wire=wf, lib=0.0),
                             libterm(p)) for p in ps]
                    for lib in (1.0, 2.0):
                        res[(gn, lib)].append(min(s0 - lib * lt
                                                  for s0, lt in base))
            for (gn, lib), mins in res.items():
                mins.sort()
                key = "sigma %.2f data x%.3f %s lib x%g" % (
                    sigma, g, gn, lib)
                mc[key] = {
                    "dies": N,
                    "dies_with_a_violation": sum(1 for m in mins if m < 0),
                    "worst_slack_ns": round(mins[0], 4),
                    "p0.1_ns": round(mins[N // 1000], 4),
                    "median_ns": round(mins[N // 2], 4)}
    out["monte_carlo"] = mc
    print(json.dumps(out, indent=1))

if __name__ == "__main__":
    main()
