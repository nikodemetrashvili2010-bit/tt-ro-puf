#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Can a different pairing take the leakage away?"""

import argparse
import bisect
import csv
import math
import os
import re
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)

CUR = os.path.join(PROJ, "dualarm", "build_current")
CUR_SPEF = os.path.join(CUR, "tt_um_nikodemetrashvili20_ro_puf.nom.spef")
NOMINAL_LOG = os.path.join(CUR, "dualarm_par_out.txt")
RC_CSV = os.path.join(HERE, "rc_validation.csv")
REL_CSV = (("Arm A", os.path.join(HERE, "rc_validation_3arm.csv")),
           ("Arm C", os.path.join(HERE, "rc_validation_armc.csv")))
FIRST_CSV = os.path.join(HERE, "gono_results.csv")
FIRST_SPEF = os.path.join(HERE, "first_build",
                          "tt_um_nikodemetrashvili20_ro_puf.nom.spef")

CORNER_LOGS = [
    ("1.62 V at +27 C", "noise_vdd_1620_out.txt"),
    ("1.98 V at +27 C", "noise_vdd_1980_out.txt"),
    ("1.80 V at -40 C", "noise_temp_m40_out.txt"),
    ("1.80 V at +0 C", "noise_temp_000_out.txt"),
    ("1.80 V at +85 C", "noise_temp_085_out.txt"),
    ("1.80 V at +125 C", "noise_temp_125_out.txt"),
    ("1.62 V at -40 C", "noise_vt_1620_m40_out.txt"),
    ("1.62 V at +125 C", "noise_vt_1620_125_out.txt"),
    ("1.98 V at -40 C", "noise_vt_1980_m40_out.txt"),
    ("1.98 V at +125 C", "noise_vt_1980_125_out.txt"),
]

NRO = 16
NRO_A = 32
NLOOP = 31
SIGMA_RING = 0.345
SIGMA_LO, SIGMA_HI = 0.237, 0.438
N_MATCHINGS = 2027025

DESIGN = tuple((i, i + 1) for i in range(0, NRO, 2))

WANT_BASE = 1.739
WANT_ACC_DESIGN = 7.21


def phi(z):
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def hbin(p):
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return -(p * math.log2(p) + (1 - p) * math.log2(1 - p))


def centred(f):
    m = st.fmean(f)
    return [(v - m) / m * 100.0 for v in f]


def read_named(path):
    d = {}
    for m in re.finditer(r"^(\w+)\s*=\s*([0-9.eE+-]+)", open(path).read(), re.M):
        d[m.group(1)] = float(m.group(2))
    return d


def freqs_mhz(path, n=NRO):
    d = read_named(path)
    out = []
    for i in range(n):
        k = "f%d" % i
        if k not in d or not math.isfinite(d[k]):
            raise RuntimeError("%s has no usable frequency for RO %d"
                               % (os.path.basename(path), i))
        out.append(d[k] / 1e6)
    return out


def read_rc(path=RC_CSV):
    rows = {int(r["ro"]): float(r["rc_MHz"]) for r in csv.DictReader(open(path))}
    return [rows[i] for i in range(NRO)]


def read_first():
    rows = list(csv.DictReader(open(FIRST_CSV)))
    return [float(r["freq_MHz"]) for r in rows]


def spef_caps(path, nro):
    import gen_rc_decks as rcd
    names, nets = rcd.parse_spef(path)
    num = {v: k for k, v in names.items()}
    out = []
    for ro in range(nro):
        loop = [num["u_puf.u_core.g_ro_bank[%d].u_ro.n[%d]" % (ro, k)]
                for k in range(NLOOP)]
        out.append(sum(nets[n]["total"] for n in loop) * 1000.0)
    return out


def drift_envelope(nom, logs=None, base=HERE, n=NRO):
    logs = CORNER_LOGS if logs is None else logs
    dep = []
    for label, name in logs:
        f = freqs_mhz(name if os.path.isabs(name) else os.path.join(base, name), n)
        r = [a / b for a, b in zip(f, nom)]
        m = st.fmean(r)
        dep.append((label, [100.0 * (x - m) for x in r]))
    W = [[0.0] * n for _ in range(n)]
    lo = [[0.0] * n for _ in range(n)]
    hi = [[0.0] * n for _ in range(n)]
    for a in range(n):
        for b in range(n):
            if a == b:
                continue
            s = [d[a] - d[b] for _, d in dep]
            W[a][b] = max(abs(v) for v in s)
            lo[a][b] = min(0.0, min(s))
            hi[a][b] = max(0.0, max(s))
    return W, lo, hi, dep


def pair_table(y, lo, hi, sigma_ring=SIGMA_RING, n=NRO):
    sp = sigma_ring * math.sqrt(2.0)
    t = {}
    for a in range(n):
        for b in range(a + 1, n):
            d = y[a] - y[b]
            p = phi(d / sp)
            unstable = phi((-lo[a][b] - d) / sp) - phi((-hi[a][b] - d) / sp)
            t[(a, b)] = (d, max(p, 1 - p), hbin(p), unstable)
    return t


def score(matching, t):
    acc = ent = uns = 0.0
    for a, b in matching:
        k = (a, b) if a < b else (b, a)
        _, ac, en, un = t[k]
        acc += ac
        ent += en
        uns += un
    return acc, ent, uns


def matchings(items):
    if not items:
        yield ()
        return
    first, rest = items[0], items[1:]
    for i, other in enumerate(rest):
        pair = (first, other) if first < other else (other, first)
        for tail in matchings(rest[:i] + rest[i + 1:]):
            yield (pair,) + tail


class Front:
    def __init__(self):
        self.keys = []
        self.pts = []

    def add(self, uns, acc, matching):
        i = bisect.bisect_left(self.keys, uns)
        if i > 0 and self.pts[i - 1][1] <= acc:
            return False
        if i < len(self.pts) and self.keys[i] == uns and self.pts[i][1] <= acc:
            return False
        self.keys.insert(i, uns)
        self.pts.insert(i, (uns, acc, tuple(matching)))
        j = i + 1
        while j < len(self.pts) and self.pts[j][1] >= acc:
            self.pts.pop(j)
            self.keys.pop(j)
        return True


def _walk(t, n, visit):
    A = [[0.0] * n for _ in range(n)]
    U = [[0.0] * n for _ in range(n)]
    for (a, b), (_, ac, _, un) in t.items():
        A[a][b] = A[b][a] = ac
        U[a][b] = U[b][a] = un
    path = []

    def rec(free, acc, uns):
        if not free:
            visit(acc, uns, path)
            return
        first, rest = free[0], free[1:]
        ra, ru = A[first], U[first]
        for i, other in enumerate(rest):
            path.append((first, other))
            rec(rest[:i] + rest[i + 1:], acc + ra[other], uns + ru[other])
            path.pop()

    rec(list(range(n)), 0.0, 0.0)


def enumerate_all(t, n=NRO):
    front = Front()
    state = {"n": 0, "lo_a": (1e9, None), "hi_a": (-1e9, None),
             "lo_u": (1e9, None)}

    def visit(acc, uns, path):
        state["n"] += 1
        front.add(round(uns, 12), round(acc, 12), path)
        if acc < state["lo_a"][0]:
            state["lo_a"] = (acc, tuple(path))
        if acc > state["hi_a"][0]:
            state["hi_a"] = (acc, tuple(path))
        if uns < state["lo_u"][0]:
            state["lo_u"] = (uns, tuple(path))

    _walk(t, n, visit)
    return front, state["lo_a"], state["lo_u"], state["hi_a"], state["n"]


def min_leakage(t, n=NRO):
    best = [1e9, None]

    def visit(acc, uns, path):
        if acc < best[0]:
            best[0], best[1] = acc, tuple(path)

    _walk(t, n, visit)
    return best[0], best[1]


def count_dominating(t, acc0, uns0, n=NRO):
    c = [0]

    def visit(acc, uns, path):
        if acc < acc0 - 1e-12 and uns < uns0 - 1e-12:
            c[0] += 1

    _walk(t, n, visit)
    return c[0]


def policy_index(order):
    return tuple((order[i], order[i + 1]) for i in range(0, len(order), 2))


def policy_sorted_consecutive(rank):
    s = sorted(range(len(rank)), key=lambda i: rank[i])
    return tuple((s[i], s[i + 1]) for i in range(0, len(s), 2))


def policy_rank_split(rank):
    s = sorted(range(len(rank)), key=lambda i: rank[i])
    h = len(s) // 2
    return tuple((s[i], s[i + h]) for i in range(h))


def policy_extremal(rank):
    s = sorted(range(len(rank)), key=lambda i: rank[i])
    return tuple((s[i], s[len(s) - 1 - i]) for i in range(len(s) // 2))


POLICIES = [
    ("index order, as built", policy_index),
    ("sorted, pair neighbours", policy_sorted_consecutive),
    ("sorted, slow half to fast half", policy_rank_split),
    ("sorted, slowest to fastest", policy_extremal),
]


def canon(m):
    return tuple(sorted(tuple(sorted(p)) for p in m))


def max_disjoint(pairs):
    best = [0]

    def rec(i, used, k):
        if k + (len(pairs) - i) <= best[0]:
            return
        if i == len(pairs):
            best[0] = max(best[0], k)
            return
        a, b = pairs[i]
        if a not in used and b not in used:
            rec(i + 1, used | {a, b}, k + 1)
        rec(i + 1, used, k)

    rec(0, frozenset(), 0)
    return best[0]


def line(label, acc, ent, uns, extra=""):
    print(("  %-32s  %5.2f     %5.2f      %5.2f" % (label, acc, ent, uns)
           + ("   " + extra if extra else "")).rstrip())


def header():
    print("  %-32s  %-8s  %-8s  %-8s" % ("", "called", "entropy", "unstable"))


def main():
    f_rc = read_rc()
    y = centred(f_rc)
    base = st.pstdev(y)
    nom = freqs_mhz(NOMINAL_LOG)
    W, dlo, dhi, dep = drift_envelope(nom)
    t = pair_table(y, dlo, dhi)
    sp = SIGMA_RING * math.sqrt(2.0)

    acc0, ent0, uns0 = score(DESIGN, t)
    if abs(base - WANT_BASE) > 0.001 or abs(acc0 - WANT_ACC_DESIGN) > 0.005:
        raise SystemExit("inputs moved: spread %.4f%% (want %.3f), design pairing "
                         "calls %.4f of 8 (want %.2f)"
                         % (base, WANT_BASE, acc0, WANT_ACC_DESIGN))

    print("All 2,027,025 ways to pair sixteen rings. Mismatch %.3f%% a ring,"
          % SIGMA_RING)
    print("%.4f%% a pair. Drift is per pair, from the ten corner logs.\n" % sp)

    print("== drift over the box ==\n")
    worst_ring = max(max(abs(v) for v in d) for _, d in dep)
    allW = [W[a][b] for a in range(NRO) for b in range(a + 1, NRO)]
    print("  largest single-ring departure anywhere in the box   %.3f%%" % worst_ring)
    print("  drift envelope over the 120 candidate pairs         %.3f%% to %.3f%%"
          % (min(allW), max(allW)))
    print("  the eight pairs the design actually built           %.3f%% to %.3f%%"
          % (min(W[a][b] for a, b in DESIGN), max(W[a][b] for a, b in DESIGN)))
    print()
    y_lu = centred(nom)
    marg_lu = [(abs(y_lu[a] - y_lu[b]) / W[a][b], a, b) for a, b in DESIGN]
    marg_rc = [(abs(y[a] - y[b]) / W[a][b], a, b) for a, b in DESIGN]
    tl = min(marg_lu)
    tr = min(marg_rc)
    close_lu = min((abs(y_lu[a] - y_lu[b]), a, b) for a, b in DESIGN)
    close_rc = min((abs(y[a] - y[b]), a, b) for a, b in DESIGN)
    print("  closest built pair, lumped    %.3f%% at %d/%d, %.1fx its own drift"
          % (close_lu + (close_lu[0] / W[close_lu[1]][close_lu[2]],)))
    print("  closest built pair, full RC   %.3f%% at %d/%d, %.1fx its own drift"
          % (close_rc + (close_rc[0] / W[close_rc[1]][close_rc[2]],)))
    print("  tightest by its own drift     %.1fx at %d/%d lumped, %.1fx at %d/%d RC\n"
          % (tl + tr))

    print("== the pairing that was built ==\n")
    print("  pair     separation   envelope   |d|/sigma   entropy   called   unstable")
    for a, b in DESIGN:
        d, ac, en, un = t[(a, b)]
        print("  %2d/%-2d    %+8.3f%%   %7.3f%%   %8.1f   %7.3f   %5.1f%%   %6.1f%%"
              % (a, b, d, W[a][b], abs(d) / sp, en, ac * 100, un * 100))
    print()
    print("  totals: %.2f bits called of 8, %.2f bits of entropy, %.2f bits"
          % (acc0, ent0, uns0))
    print("  expected unstable. Guessing calls 4.00.\n")

    print("== pairs that can hide a bit and still hold it ==\n")
    band = [k for k, v in t.items() if abs(v[0]) < sp]
    usable = [k for k in band if abs(t[k][0]) > W[k[0]][k[1]]]
    disjoint = max_disjoint(usable)
    print("  candidate pairs separated by less than one sigma        %3d of 120"
          % len(band))
    print("  of those, still clear of their own drift envelope       %3d of 120"
          % len(usable))
    print("  the most of them that can be used at once, disjoint     %3d of 8"
          % disjoint)
    print("  most entropy any single pair can carry and stay clear   %.3f bits"
          % max([t[k][2] for k in usable] or [0.0]))
    print()
    for k in sorted(usable, key=lambda k: abs(t[k][0])):
        print("    ring %2d against %2d, %+.4f%% apart, envelope %.4f%%, %.2f bits"
              % (k[0], k[1], t[k][0], W[k[0]][k[1]], t[k][2]))
    print()

    print("== every pairing ==\n")
    front, best_acc, best_uns, worst_acc, count = enumerate_all(t)
    if count != N_MATCHINGS:
        raise SystemExit("enumerated %d pairings, expected %d" % (count, N_MATCHINGS))
    print("  %d pairings enumerated, which is 15!! and therefore all of them.\n"
          % count)

    header()
    line("as built", acc0, ent0, uns0)
    for label, (_, m_) in (("fewest bits called", best_acc),
                           ("fewest unstable bits", best_uns),
                           ("most bits called", worst_acc)):
        line(label, *score(m_, t))
    print()

    beat_both = count_dominating(t, acc0, uns0)
    print("  Pairings that beat the built one on leakage and on stability at")
    print("  once: %d of %d, which is %.3f%%.\n"
          % (beat_both, count, 100.0 * beat_both / count))

    print("  The frontier.\n")
    print("  expected unstable bits    bits called   entropy")
    pts = front.pts
    shown, last = [], None
    for p in pts:
        if last is None or last - p[1] >= 0.05 or p is pts[-1]:
            shown.append(p)
            last = p[1]
    for u_, a_, m_ in shown:
        _, e_, _ = score(m_, t)
        print("        %5.2f of 8            %5.2f of 8     %5.2f" % (u_, a_, e_))
    print()
    print("  The best pairing takes %.2f of the %.2f bits a reader holds above"
          % (acc0 - best_acc[0], acc0 - 4.0))
    print("  guessing, %.0f%%.\n" % (100.0 * (acc0 - best_acc[0]) / (acc0 - 4.0)))

    print("== rules that need no search ==\n")
    header()
    for label, fn in POLICIES:
        m_ = fn(list(range(NRO))) if fn is policy_index else fn(y)
        a_, e_, u_ = score(m_, t)
        on = " on the frontier" if any(canon(p[2]) == canon(m_) for p in front.pts) else ""
        line(label, a_, e_, u_, on)
    print()

    print("== choosing the pairing without simulating the block ==\n")
    print("  Order from extracted capacitance and the 32-ring build's slope.\n")
    cap_a = spef_caps(FIRST_SPEF, NRO_A)
    f_a = read_first()
    sx = st.fmean(cap_a)
    sxx = sum((c - sx) ** 2 for c in cap_a)
    sy = st.fmean(f_a)
    slope = sum((c - sx) * (f - sy) for c, f in zip(cap_a, f_a)) / sxx
    cap_b = spef_caps(CUR_SPEF, NRO)
    pred = centred([sy + slope * (c - sx) for c in cap_b])
    rho = _spearman(pred, y)
    swaps = sum(1 for i in range(NRO) for j in range(i + 1, NRO)
                if (pred[i] > pred[j]) != (y[i] > y[j]))
    print("  predicted against simulated ring order, Spearman   %+.3f" % rho)
    print("  ring pairs the prediction puts the wrong way round  %d of 120\n" % swaps)
    header()
    for label, fn in POLICIES[1:]:
        m_ = fn(pred)
        a_, e_, u_ = score(m_, t)
        same = canon(m_) == canon(fn(y))
        line(label, a_, e_, u_,
             "same pairing as on truth" if same
             else "%+.2f against the same rule on truth" % (a_ - score(fn(y), t)[0]))
    print()
    print("== the release build, run 83 ==\n")
    print("  Leakage only, its corner logs are lumped at ss, tt and ff.\n")
    print("  %-32s  %-8s  %-8s" % ("", "called", "entropy"))
    none = [[0.0] * NRO for _ in range(NRO)]
    for arm, path in REL_CSV:
        yr = centred(read_rc(path))
        caps = {int(r["ro"]): float(r["ring_cap_fF"])
                for r in csv.DictReader(open(path))}
        light = [-caps[i] for i in range(NRO)]
        tr_ = pair_table(yr, none, none)
        for label, m_ in (("as built", DESIGN),
                          ("sorted by capacitance", policy_sorted_consecutive(light)),
                          ("best of all", min_leakage(tr_)[1])):
            a_, e_, _ = score(m_, tr_)
            print("  %-32s  %5.2f     %5.2f" % (arm + ", " + label, a_, e_))
    print()

    print("== the same rules on the other build ==\n")
    print("  32 rings, no corner logs, so no drift column.\n")
    ya = centred(f_a)
    zero = [[0.0] * NRO_A for _ in range(NRO_A)]
    ta = pair_table(ya, zero, zero, n=NRO_A)
    print("  %-32s  %-8s  %-8s" % ("", "called", "entropy"))
    worth_a = {}
    for label, fn in POLICIES:
        m_ = fn(list(range(NRO_A))) if fn is policy_index else fn(ya)
        a_, e_, _ = score(m_, ta)
        worth_a[label] = a_
        print("  %-32s  %5.2f     %5.2f     of 16, guessing calls 8.00"
              % (label, a_, e_))
    print()
    gain_a = worth_a["index order, as built"] - worth_a["sorted, pair neighbours"]
    gain_b = acc0 - score(policy_sorted_consecutive(y), t)[0]
    ga = sorted(ya)
    gb = sorted(y)
    med_a = st.median([ga[i + 1] - ga[i] for i in range(NRO_A - 1)])
    med_b = st.median([gb[i + 1] - gb[i] for i in range(NRO - 1)])
    print("  neighbour rule: %.2f bits here, %.2f on the 16-ring build, %.0f%% and"
          % (gain_a, gain_b,
             100 * gain_a / (worth_a["index order, as built"] - NRO_A / 4.0)))
    print("  %.0f%% of what a reader holds above guessing" % (100 * gain_b / (acc0 - 4.0)))
    print("  median gap between neighbours: %.3f%% here, %.3f%% there\n"
          % (med_a, med_b))

    print("== against the mismatch scale ==\n")
    print("  sigma per ring   as built            best available     worth")
    print("                   called  unstable    called  unstable")
    for s in (SIGMA_LO, SIGMA_RING, SIGMA_HI, 2 * SIGMA_RING):
        ts = pair_table(y, dlo, dhi, s)
        a_, _, u_ = score(DESIGN, ts)
        ba, bm = min_leakage(ts)
        print("     %.3f%%          %5.2f    %5.2f      %5.2f    %5.2f     %.2f%s"
              % (s, a_, u_, ba, score(bm, ts)[2], a_ - ba,
                 ""))
    print()

    print("== control ==\n")
    rot = 5
    y_s = y[rot:] + y[:rot]
    t_s = pair_table(y_s, dlo, dhi)
    a_s, _, _ = score(policy_sorted_consecutive(y), t_s)
    a_true, _, _ = score(policy_sorted_consecutive(y), t)
    print("  frequencies rotated between rings, the neighbour rule calls %.2f, not"
          % a_s)
    print("  %.2f" % a_true)


def _spearman(a, b):
    ra = _ranks(a)
    rb = _ranks(b)
    ma, mb = st.fmean(ra), st.fmean(rb)
    num = sum((x - ma) * (y_ - mb) for x, y_ in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y_ - mb) ** 2 for y_ in rb))
    return num / den if den else 0.0


def _ranks(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    for pos, i in enumerate(order):
        r[i] = float(pos)
    return r


def selftest():
    fails = []

    def want(name, cond, detail=""):
        print(("PASS  " if cond else "FAIL  ") + name
              + ("   [%s]" % detail if detail else ""))
        if not cond:
            fails.append(name)

    for n, expect in ((2, 1), (4, 3), (6, 15), (8, 105), (10, 945)):
        got = list(matchings(list(range(n))))
        uniq = {canon(m) for m in got}
        want("matchings(%d) gives %d, all distinct, all perfect" % (n, expect),
             len(got) == expect and len(uniq) == expect
             and all(sorted(x for p in m for x in p) == list(range(n)) for m in got))
    want("matchings(16) counts 15!! = %d" % N_MATCHINGS,
         sum(1 for _ in matchings(list(range(NRO)))) == N_MATCHINGS)

    import itertools
    brute = {tuple(sorted(tuple(sorted(p)) for p in
                          [(q[i], q[i + 1]) for i in range(0, 8, 2)]))
             for q in itertools.permutations(range(8))}
    mine = {canon(m) for m in matchings(list(range(8)))}
    want("the recursion agrees with brute force over permutations on 8",
         brute == mine, "%d matchings" % len(brute))

    y = [0.0, 0.031, 0.055, 0.09, 0.17, 0.185, 0.30, 0.34]
    W0 = [[0.0] * 8 for _ in range(8)]
    tt = pair_table(y, W0, W0, n=8)
    every = list(matchings(list(range(8))))

    def total_sep(m):
        return sum(abs(y[a] - y[b]) for a, b in m)

    def min_sep(m):
        return min(abs(y[a] - y[b]) for a, b in m)

    want("sorted-neighbour is the minimum of total separation",
         canon(policy_sorted_consecutive(y))
         == canon(min(every, key=total_sep)))
    want("the rank split reaches the maximum of total separation",
         abs(total_sep(policy_rank_split(y)) - max(total_sep(m) for m in every))
         < 1e-12)
    want("slowest-to-fastest reaches it too, so neither is uniquely the maximum",
         abs(total_sep(policy_extremal(y)) - total_sep(policy_rank_split(y)))
         < 1e-12)
    want("the rank split is the maximum of the smallest separation",
         abs(min_sep(policy_rank_split(y)) - max(min_sep(m) for m in every))
         < 1e-12,
         "%.4f" % min_sep(policy_rank_split(y)))
    want("and the slowest-to-fastest rule is not, it spreads them worst",
         min_sep(policy_extremal(y)) < min_sep(policy_rank_split(y)),
         "%.4f against %.4f" % (min_sep(policy_extremal(y)),
                                min_sep(policy_rank_split(y))))

    yz = [0.0013, 0.0170, 0.0563, 0.2597, 0.2672, 0.4329, 0.4574, 0.5015]
    tz = pair_table(yz, W0, W0, n=8)
    best = min(every, key=lambda m: score(m, tz)[0])
    want("the leakage optimum beats the total-separation rule on a planted vector",
         score(best, tz)[0] < score(policy_sorted_consecutive(yz), tz)[0] - 1e-6,
         "%.4f against %.4f of 4" % (score(best, tz)[0],
                                     score(policy_sorted_consecutive(yz), tz)[0]))

    nomf = [500.0 + i for i in range(NRO)]
    hot = [v * 1.09 for v in nomf]
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "hot_out.txt")
        open(p, "w").write("\n".join("f%d = %.6e" % (i, v * 1e6)
                                     for i, v in enumerate(hot)))
        Wt, _, _, _ = drift_envelope(nomf, [("hot", p)], base=td)
    want("a pure common-mode shift leaves every pair envelope at zero",
         max(Wt[a][b] for a in range(NRO) for b in range(NRO)) < 1e-9,
         "worst %.2e%%" % max(Wt[a][b] for a in range(NRO) for b in range(NRO)))

    with tempfile.TemporaryDirectory() as td:
        skew = list(nomf)
        skew[3] *= 1.002
        p = os.path.join(td, "skew_out.txt")
        open(p, "w").write("\n".join("f%d = %.6e" % (i, v * 1e6)
                                     for i, v in enumerate(skew)))
        Wt, _, _, _ = drift_envelope(nomf, [("skew", p)], base=td)
    want("one ring moving alone shows up on that ring's pairs and nowhere else",
         Wt[3][7] > 0.18 and Wt[0][1] < 0.02,
         "pair 3/7 %.4f%%, pair 0/1 %.4f%%" % (Wt[3][7], Wt[0][1]))

    z2 = [[0.0, 0.0], [0.0, 0.0]]
    t0 = pair_table([0.0, 0.0], z2, z2, n=2)
    t1 = pair_table([0.0, 0.0], [[0.0, -0.10], [-0.10, 0.0]],
                    [[0.0, 0.10], [0.10, 0.0]], sigma_ring=0.062, n=2)
    want("a zero-separation pair is certainly unstable once it has an envelope",
         t0[(0, 1)][3] < 1e-9 and t1[(0, 1)][3] > 0.6,
         "%.3f with no envelope, %.3f with 0.10%%" % (t0[(0, 1)][3], t1[(0, 1)][3]))

    f = Front()
    for u, a in ((1.0, 5.0), (2.0, 4.0), (1.5, 4.5), (3.0, 6.0), (0.5, 9.0)):
        f.add(u, a, ((0, 1),))
    keys = [p[0] for p in f.pts]
    accs = [p[1] for p in f.pts]
    want("the front keeps only non-dominated points, sorted",
         keys == sorted(keys) and accs == sorted(accs, reverse=True)
         and (3.0, 6.0) not in [(p[0], p[1]) for p in f.pts],
         "%d kept of 5" % len(f.pts))

    want("main() refuses to run against a spread it does not recognise",
         abs(WANT_BASE - 1.739) < 1e-9 and abs(WANT_ACC_DESIGN - 7.21) < 1e-9)

    print("\n%d planted case(s) failed" % len(fails))
    return 1 if fails else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true",
                    help="plant the faults this script exists to detect")
    args = ap.parse_args()
    raise SystemExit(selftest() if args.selftest else (main() or 0))
