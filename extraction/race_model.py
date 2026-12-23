#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""The race inside the first TT07 PUF, clock by clock. Two 16-bit counters
go up when their input is high at the clock. The first at 65535 sets the
output bit, and a tie leaves it as it was."""

import argparse
import json
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FULL = 0xffff
BINS = 1024


def sampled(edges, shift_up, shift_down, phase, period):
    """The level a flop takes at this phase. edges is [(time, new level)]
    over one period, each one only counts once its setup time has passed."""
    best, level = None, None
    for t, new in edges:
        at = t + (shift_up if new else shift_down)
        age = (phase - at) % period
        if best is None or age < best:
            best, level = age, new
    return level


def masks(row, setup=(0.0, 0.0), skew=None, bins=BINS):
    """For every clock phase, which bits would toggle if they are allowed
    to: a word for bits that are 1 now and one for the bit that is 0."""
    p = row["period_ns"]
    skew = skew or [0.0] * 16
    ones, zero = [], []
    for b in range(bins):
        phase = p * b / bins
        w1 = w0 = 0
        for i in range(16):
            for key in ("ones", "zero"):
                seen = row[key][i]
                if seen["edges"]:
                    d = sampled(seen["edges"], setup[0], setup[1],
                                (phase + skew[i]) % p, p)
                else:
                    d = seen["level"]
                if key == "ones" and d == 0:
                    w1 |= 1 << i
                if key == "zero" and d == 1:
                    w0 |= 1 << i
        ones.append(w1)
        zero.append(w0)
    return ones, zero


def advance(q, one, zero):
    """The counter after one clock. The trailing ones and the zero above
    them are free to toggle, each if its own mask says so."""
    t = q ^ (q + 1)
    low = t >> 1
    return (q ^ (low & one) ^ ((t ^ low) & zero)) & FULL


def replay(row, skew, aperture, clocked):
    """The model against a counter run in SPICE with its real flops: steps
    that agree, steps in all, and how far from the nearest edge the phase
    of each step that does not agree was."""
    ap = aperture["tt, D 0.05, clk 0.05"]
    bins = 4096
    ones, zero = masks(row, (ap["rise_ns"], ap["fall_ns"]), skew, bins)
    p, same, off = clocked["ring_ns"], 0, []
    for before, phase, after in clocked["steps"]:
        b = int(phase / p * bins) % bins
        got = advance(before, ones[b], zero[b])
        if got == after:
            same += 1
            continue
        near = next((d for d in range(bins // 2) if after in (
            advance(before, ones[(b + d) % bins], zero[(b + d) % bins]),
            advance(before, ones[b - d], zero[b - d]))), None)
        off.append(None if near is None else round(near * p / bins, 4))
    return same, len(clocked["steps"]), off


def finish(ones, zero, step, phase, jitter, rng, limit):
    """Clocks until the counter reads 65535, or None if it does not get
    there by the limit. step is the clock period over the ring's, modulo
    one, jitter the rms of the phase walk per clock, both in periods."""
    q, n, bins = 0, 0, len(ones)
    gauss = rng.gauss
    while n < limit:
        b = int(phase * bins) % bins
        t = q ^ (q + 1)
        low = t >> 1
        q = (q ^ (low & ones[b]) ^ ((t ^ low) & zero[b])) & FULL
        n += 1
        if q == FULL:
            return n
        phase = (phase + step + (gauss(0.0, jitter) if jitter else 0.0)) % 1.0
    return None


SPICE = os.path.join(HERE, "TT07_SPICE.json")
TIMING = os.path.join(HERE, "TT07_TIMING.json")
ARCHIVE = os.path.join(HERE, "TT07_PREDICTIONS.json")
SCHEMA = "phaseA-tt07-predictions/1"
SEED = 20261223
DIES, READS = 60, 3
SURE = 0.95                 # share of runs that has to agree
SEEN, STUCK = 0.40, 0.65    # as in tt07_spice.py
EDGE_SIGMA_NS = 0.012       # per bit and edge, my estimate for mismatch


def skews(timing, kid):
    """Clock arrival per bit, bit 0 first, about the counter's own mean."""
    k = [c for c in timing["counters"] if c["id"] == kid][0]
    bits = sorted(k["values"][0]["bits"],
                  key=lambda b: int(b["q"].rsplit("[", 1)[1][:-1]))
    clk = [b["clk_ns"] for b in bits]
    mean = sum(clk) / 16.0
    return [c - mean for c in clk]


def capture(aperture, corner, rng):
    """The flop's aperture at this corner, somewhere in the range the tt
    runs give over the slews."""
    tt = [a for k, a in aperture.items() if k.startswith("tt")]
    out = []
    for e in ("rise_ns", "fall_ns"):
        lo, hi = min(a[e] for a in tt), max(a[e] for a in tt)
        ref = aperture["tt, D 0.05, clk 0.05"][e]
        out.append(aperture["%s, D 0.05, clk 0.05" % corner][e]
                   + rng.uniform(lo - ref, hi - ref))
    return tuple(out)


def one_die(row, skew, rng, aperture, corner):
    """The same counter on one made-up die: every edge moved a little, one
    aperture, one clock to ring ratio, one amount of jitter."""
    moved = {"period_ns": row["period_ns"]}
    for key in ("ones", "zero"):
        moved[key] = [{"edges": [[t + rng.gauss(0.0, EDGE_SIGMA_NS), d]
                                 for t, d in s["edges"]],
                       "level": s["level"]} for s in row[key]]
    ones, zero = masks(moved, capture(aperture, corner, rng), skew, 512)
    return ones, zero, rng.random(), math.exp(rng.uniform(math.log(0.02),
                                                          math.log(0.3)))


def beats_stuck(row, skew, rng, aperture, corner, dies=DIES, reads=READS):
    """Share of runs where a counter that sees its ring is at 65535 before
    one that counts every clock, and the share that tie."""
    first = tie = 0
    for _ in range(dies):
        ones, zero, step, jitter = one_die(row, skew, rng, aperture, corner)
        for _ in range(reads):
            n = finish(ones, zero, step, rng.random(), jitter, rng, FULL)
            first += n is not None and n < FULL
            tie += n == FULL
    return first / float(dies * reads), tie / float(dies * reads)


def grade(roots, key):
    """How sure it is that a counter sees this ring, or does not."""
    low = dict((c, r[key]["low"]) for c, r in roots.items())
    if all(x >= STUCK for x in low.values()):
        return "stuck"
    if all(x < SEEN for x in low.values()):
        return "seen"
    return "stuck?" if low["tt"] >= STUCK else \
        "seen?" if low["tt"] < SEEN else "?"


def share(spice, timing, corner, key):
    """One visible ring against a stuck counter, always the same runs."""
    rng = random.Random("%d/%s/%s" % (SEED, corner, key))
    first, tie = beats_stuck(spice["bits"][corner][key],
                             skews(timing, key.split("/")[0]), rng,
                             spice["aperture"], corner)
    return {"beats_stuck": round(first, 3), "ties": round(tie, 3)}


def standing(grades, shares, key):
    """What a counter does against one that counts every clock: "ties",
    "wins", "loses" or None, and whether every corner agrees. A ring that
    is seen at the shared input can still be lost in the last gates, and
    then the counter ties like any other stuck one."""
    grade_ = grades[key]
    if grade_.startswith("stuck"):
        return "ties", grade_ == "stuck"
    if grade_ == "?":
        return None, False
    got = {}
    for corner, table in shares.items():
        if key in table:
            p, tie = table[key]["beats_stuck"], table[key]["ties"]
            got[corner] = "wins" if p >= SURE else "ties" if tie >= SURE \
                else "loses" if p + tie <= 1 - SURE else None
    same = grade_ == "seen" and len(got) == 3 and len(
        set(got.values())) == 1
    return got["tt"], same


def call_for(one, two):
    """The pin, from how its two counters stand. cnt_1 first gives 1."""
    (a, sure_a), (b, sure_b) = one, two
    if a == "ties" and b == "ties":
        call = "h"
    elif b == "ties" and a in ("wins", "loses"):
        call = "1" if a == "wins" else "0"
    elif a == "ties" and b in ("wins", "loses"):
        call = "0" if b == "wins" else "1"
    elif (a, b) == ("wins", "loses"):
        call = "1"
    elif (a, b) == ("loses", "wins"):
        call = "0"
    else:
        return "x"
    return call if sure_a and sure_b else {"h": "H", "0": "o",
                                           "1": "i"}[call]


def predict(spice, timing, shares=None):
    grades = dict((k, grade(spice["root"], k)) for k in spice["root"]["tt"])
    alone = shares or dict((c, dict((k, share(spice, timing, c, k))
                                    for k in sorted(spice["bits"][c])))
                           for c in sorted(spice["bits"]))
    pins = {}
    for pin in sorted(spice["races"]):
        pair = dict((spice["labels"][k].rsplit("_", 1)[1], k)
                    for k in spice["races"][pin])
        one, two = pair["1"], pair["2"]
        calls = [call_for(standing(grades, alone, "%s/%d" % (one, c & 15)),
                          standing(grades, alone, "%s/%d" % (two, c >> 4)))
                 for c in range(256)]
        pins[pin] = {"cnt_1": one, "cnt_2": two, "calls": "".join(calls)}
    return {"grades": grades, "alone": alone, "pins": pins}


KINDS = {"h": "keeps the value it had, at all five corners",
         "H": "keeps the value it had, at the typical corner",
         "0": "reads 0, at every corner that was run", "o": "reads 0, at tt",
         "1": "reads 1, at every corner that was run", "i": "reads 1, at tt",
         "x": "no call"}

SCORING = [
    "One read: set the challenge, hold rst_n low for a few clocks (the reset",
    "is synchronous), stop the clock, release rst_n, start the clock and let",
    "it run at least 200000 cycles, then read uo_out. Stopping it lets both",
    "counters start on the same edge, one clock apart is enough to lose a",
    "tie. h: read the challenge once with the pin at 1 before it and once",
    "with the pin at 0. The call is right only if the pin kept its value",
    "both times. A PUF that compares ring speeds gives the same answer both",
    "times, so it gets every h wrong. If a pin never takes both values over",
    "all 256 challenges its h calls cannot be tried, and it is reported as",
    "that and not as right. 0 and 1: right if the pin reads that",
    "both times. H, o and i are reported apart from h, 0 and 1. x is not",
    "scored. The pins are counted one by one, and nothing is retuned after",
    "the first read."]


def count(pins):
    out = {}
    for pin, p in sorted(pins.items()):
        out[pin] = dict((k, p["calls"].count(k)) for k in KINDS)
    out["all"] = dict((k, sum(out[p][k] for p in pins)) for k in KINDS)
    return out


def netlist_rules(seed=SEED):
    """From the published netlist, for all eight pins: a counter goes up by
    what its ring reads, finish sets at 65535 only, and the pin takes 1 or 0
    only while exactly one counter has finished."""
    import response_paths as rp
    import timing_model as tm
    import tt07_spice as ts
    d = ts.Design()
    ev = d.ev
    flop = dict((tm.norm(ev.q_net(f)), f) for f in ev.flops)
    rng = random.Random(seed)

    def next_values(targets, state, rst_n=1):
        leaves = rp.ports(0, 1)
        leaves["rst_n"] = rst_n
        leaves.update((c, 1) for c in ev.cuts)
        leaves.update((x, 0) for x in ev.q if x)
        leaves.update((ev.q_net(flop[k]), v) for k, v in state.items())
        pins = [flop[t][2]["D"] for t in targets]
        got = ev.run(leaves, 1, pins)
        return [got[p] for p in pins]

    wrong = {"counts": 0, "finish": 0, "arbiter": 0}
    for k in d.res["counters"]:
        for st in [0, FULL, FULL >> 1] + [rng.getrandbits(16)
                                          for _ in range(20)]:
            _, _, _, low, high, t = d.moving(k, 0, st)
            a = sum(low[x] << i for i, x in enumerate(t))
            b = sum(high[x] << i for i, x in enumerate(t))
            wrong["counts"] += a != st or b != (st + 1) & FULL
    for b in range(8):
        p = "genblk1[%d].puf_buffer." % b
        names = [p + "race_arb." + x for x in ("resp", "marked_1",
                                               "marked_2")]
        fin = [p + "cnt_1.finish", p + "cnt_2.finish"]
        for w in range(32):
            r, m1, m2, f1, f2 = [(w >> i) & 1 for i in range(5)]
            got = next_values(names, dict(zip(names + fin,
                                              (r, m1, m2, f1, f2))))
            free = (1 - m1) & (1 - m2)
            w1, w2 = f1 & (1 - f2) & free, f2 & (1 - f1) & free
            wrong["arbiter"] += got != [w1 | (r & (1 - w2)), w1, w2]
        for f in fin:
            ctr = [f[:-6] + "ctr[%d]" % i for i in range(16)]
            for st in [FULL, 0] + [FULL ^ (1 << i) for i in range(16)] + [
                    rng.getrandbits(16) for _ in range(20)]:
                for old in (0, 1):
                    for rst_n in (0, 1):
                        s = dict((c, (st >> i) & 1)
                                 for i, c in enumerate(ctr))
                        s[f] = old
                        want = int(st == FULL or bool(old and rst_n))
                        wrong["finish"] += next_values(
                            [f], s, rst_n)[0] != want
    return wrong


def load(path):
    with open(path) as fh:
        return json.load(fh)


def file_hash(path):
    import cell_library as cl
    return cl.sha256_file(path)


def show(doc):
    for pin, p in sorted(doc["pins"].items()):
        n = doc["count"][pin]
        print("  %s  %s" % (pin, "  ".join("%s %3d" % (k, n[k])
                                           for k in KINDS)))
    n = doc["count"]["all"]
    print("  all 8 pins, 2048 calls: %s" % "  ".join(
        "%s %d" % (k, n[k]) for k in KINDS))


def run(json_out):
    spice, timing = load(SPICE), load(TIMING)
    rules = netlist_rules()
    doc = predict(spice, timing)
    doc.update({
        "schema": SCHEMA, "written": "2026-12-23", "dies_read": 0,
        "targets": {"tt_um_litneet64_ro_puf": "the calls in pins",
                    "tt_um_PUF": "0x00 for every challenge while rst_n is "
                                 "high, from RESPONSE_PATHS.json"},
        "kinds": KINDS, "scoring": SCORING,
        "settings": {"seed": SEED, "dies": DIES, "reads": READS,
                     "sure": SURE, "seen_below": SEEN, "stuck_from": STUCK,
                     "edge_sigma_ns": EDGE_SIGMA_NS},
        "netlist_rules_broken": rules,
        "source": dict((os.path.basename(p), file_hash(p))
                       for p in (SPICE, TIMING)),
        "count": count(doc["pins"])})
    show(doc)
    print("  netlist rules broken: %s" % rules)
    if json_out:
        with open(json_out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
            fh.write("\n")
    return 1 if any(rules.values()) else 0


def verify_archive(path=ARCHIVE):
    """The calls again from the SPICE archive, with the race shares as
    recorded, and two of those shares run again from their seeds."""
    doc, spice, timing = load(path), load(SPICE), load(TIMING)
    ok = True

    def say(cond, what):
        print("  %-5s %s" % ("ok" if cond else "FAIL", what))
        return bool(cond)

    ok &= say(doc["schema"] == SCHEMA and doc["dies_read"] == 0
              and not any(doc["netlist_rules_broken"].values()),
              "R01 written before any die was read, netlist rules hold")
    ok &= say(doc["source"] == dict((os.path.basename(p), file_hash(p))
                                    for p in (SPICE, TIMING)),
              "R02 the SPICE and timing archives are the ones it names")
    again = predict(spice, timing, shares=doc["alone"])
    ok &= say(again["pins"] == doc["pins"]
              and again["grades"] == doc["grades"]
              and count(again["pins"]) == doc["count"],
              "R03 grades, calls and counts work out again")
    need = sorted(k for k, g in doc["grades"].items() if g == "seen"
                  and standing(doc["grades"], doc["alone"], k)[0])
    ok &= say(need == sorted(doc["alone"]["sf"]) == sorted(
        doc["alone"]["fs"]),
        "R05 every sure ring that settles a race was run at sf and fs too")
    keys = sorted(doc["alone"]["tt"])[:2]
    ok &= say(all(share(spice, timing, "tt", k) == doc["alone"]["tt"][k]
                  for k in keys),
              "R04 the race shares of %s run again the same"
              % " and ".join(keys))
    show(doc)
    return 0 if ok else 1


def flat(up, down, level):
    return {"edges": [[up, 1], [down, 0]] if up is not None else [],
            "level": level}


def selftest():
    ok = True

    def say(cond, what):
        print("  %-5s %s" % ("ok" if cond else "FAIL", what))
        return bool(cond)

    rng = random.Random(1)
    good = {"period_ns": 1.0, "ones": [flat(0.6, 0.0, 0)] * 16,
            "zero": [flat(0.0, 0.6, 1)] * 16}
    ones, zero = masks(good)
    n = finish(ones, zero, 0.377, 0.1, 0.05, rng, 400000)
    ok &= say(n and abs(n - FULL / 0.6) < 0.01 * n,
              "16 bits that agree, ring high 60 percent: 65535 over 0.6")
    stuck = {"period_ns": 1.0, "ones": [flat(None, None, 0)] * 16,
             "zero": [flat(None, None, 1)] * 16}
    ones, zero = masks(stuck)
    ok &= say(finish(ones, zero, 0.377, 0.1, 0.05, rng, 400000) == FULL,
              "an input stuck high gets there in exactly 65535 clocks")
    split = {"period_ns": 1.0, "ones": good["ones"],
             "zero": good["zero"][:15] + [flat(0.6, 1.0, 0)]}
    ones, zero = masks(split)
    n = finish(ones, zero, 0.377, 0.1, 0.05, rng, 400000)
    ok &= say(n is not None and n < FULL,
              "a top bit that samples the other half jumps there early")
    late = masks(good, (0.0, 0.2))[0]
    ok &= say(sum(1 for w in late if w) < sum(
        1 for w in masks(good)[0] if w),
        "a later aperture for a falling D shortens the counting window")
    roots = {"tt": {"a": {"low": 0.1}, "b": {"low": 0.9}, "c": {"low": 0.9}},
             "fs": {"a": {"low": 0.1}, "b": {"low": 0.9}, "c": {"low": 0.3}}}
    ok &= say([grade(roots, k) for k in "abc"] == ["seen", "stuck",
                                                   "stuck?"],
              "a ring that shows up at one corner is not graded sure")
    shares = {"tt": {"a": {"beats_stuck": 0.0, "ties": 1.0}}}
    ok &= say(standing({"a": "seen?"}, shares, "a") == ("ties", False),
              "a ring lost in the last gates ties, and is not graded sure")
    tie, win, lose = ("ties", True), ("wins", True), ("loses", True)
    ok &= say([call_for(*x) for x in (
        (tie, tie), (win, tie), (tie, win), (lose, tie), (tie, lose),
        (win, win), (win, ("ties", False)), (tie, (None, False)))]
        == ["h", "1", "0", "0", "1", "x", "i", "x"],
        "the pin takes 1 when cnt_1 is first, 0 when cnt_2 is, else holds")
    print("\n  %s" % ("all good" if ok else "SELFTEST FAILED"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--verify-archive", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.verify_archive:
        return verify_archive()
    return run(a.json)


if __name__ == "__main__":
    sys.exit(main())
