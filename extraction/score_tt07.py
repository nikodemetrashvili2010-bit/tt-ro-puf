#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Scores what read_tt07.py printed against TT07_PREDICTIONS.json. A call is
scored on the first read with the pin at 1 before it and the first with the
pin at 0. All later reads only go into the repeat count."""

import argparse
import hashlib
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CALLS = os.path.join(HERE, "TT07_PREDICTIONS.json")
CALLS_SHA = "db4c56dc3007680cbbdc411aa4d24d4f020f47a181f526ef5c8685ae0bd63cee"
LOG = os.path.join(HERE, "TT07_READ.txt")
ARCHIVE = os.path.join(HERE, "TT07_SCORE.json")
SCHEMA = "phaseA-tt07-score/1"
KINDS = "h10Hoix"
WANT = {"h": "keep", "H": "keep", "1": "1", "i": "1", "0": "0", "o": "0"}
RUN_CLOCKS = 200000


class Bad(Exception):
    pass


def check(s):
    n = 0
    for i, c in enumerate(s):
        n = (n + (i + 1) * ord(c)) & 0xffff
    return n


def parse(text):
    """The meta line, every read as (before, challenge, after), and the two
    tables of tt_um_PUF. A line that was copied wrong stops it."""
    meta, reads, now, lines, done = None, [], None, 0, None
    table = {"L": {}, "H": {}}
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("# META "):
            if meta is not None:
                raise Bad("two runs in one file")
            meta = json.loads(s[7:])
            continue
        if s.startswith("# ERROR"):
            raise Bad(s[2:])
        if s.startswith("# done, "):
            done = int(s.split()[2])
        kind, _, rest = s.partition(" ")
        if meta is None or kind not in ("B", "R", "L", "H"):
            continue
        body, _, sent = rest.rpartition(" ")
        if "%04x" % check(kind + body) != sent:
            raise Bad("line does not match its check: " + s[:40])
        if kind == "B":
            now = int(body, 16)
        elif kind == "R":
            number, _, data = body.partition(" ")
            if int(number) != lines or now is None:
                raise Bad("read line %s, expected %03d" % (number, lines))
            lines += 1
            for i in range(0, len(data), 4):
                c, after = int(data[i:i + 2], 16), int(data[i + 2:i + 4], 16)
                reads.append((now, c, after))
                now = after
        else:
            at, _, data = body.partition(" ")
            for i in range(0, len(data), 2):
                table[kind][int(at, 16) + i // 2] = int(data[i:i + 2], 16)
    if meta is None or done is None or done != lines:
        raise Bad("the run is not complete")
    if set(c for _, c, _ in reads) != set(range(256)) or any(
            set(t) != set(range(256)) for t in table.values()):
        raise Bad("some challenges are missing")
    if meta["clk_hz"] * meta["run_ms"] < RUN_CLOCKS * 1000:
        raise Bad("ran for less than %d clocks" % RUN_CLOCKS)
    return meta, reads, table


def what(two):
    """What the pin did, from its value after a 1 and after a 0."""
    return {(1, 0): "keep", (1, 1): "1", (0, 0): "0", (0, 1): "turn"}[two]


def score_pin(pin, reads, calls):
    got = [{0: [], 1: []} for _ in range(256)]
    values = set()
    for before, c, after in reads:
        b, a = before >> pin & 1, after >> pin & 1
        got[c][b].append(a)
        values |= {a, b}
    out = dict((k, {"right": 0, "wrong": 0, "not_tried": 0}) for k in WANT)
    seen, did = [], {"keep": "k", "1": "1", "0": "0", "turn": "t"}
    again = same = 0
    for c in range(256):
        g = got[c]
        for b in (0, 1):
            again += max(0, len(g[b]) - 1)
            same += sum(1 for a in g[b][1:] if a == g[b][0])
        both = what((g[1][0], g[0][0])) if g[0] and g[1] else None
        seen.append(did[both] if both else ".")
        k = calls[c]
        if k == "x":
            continue
        want = WANT[k]
        if both is None and want != "keep":
            # one way only. A wrong value counts, a right one may just be kept
            both = next(("no" for a in g[0] + g[1] if a != int(want)), None)
        key = "not_tried" if both is None else \
            "right" if both == want else "wrong"
        out[k][key] += 1
    return {"calls": out, "did": "".join(seen), "took": sorted(values),
            "again": again, "again_same": same}


def score(text, calls):
    meta, reads, table = parse(text)
    pins = dict(("uo_out[%d]" % p, score_pin(
        p, reads, calls["pins"]["uo_out[%d]" % p]["calls"]))
        for p in range(8))
    total = dict((k, dict((w, sum(q["calls"][k][w] for q in pins.values()))
                          for w in ("right", "wrong", "not_tried")))
                 for k in WANT)
    low, high = table["L"], table["H"]
    zero = [c for c in range(256) if high[c] == 0]
    ones = zeros = 0
    for v in low.values():
        ones |= v
        zeros |= v ^ 0xff
    return {"schema": SCHEMA, "meta": meta, "reads": len(reads),
            "log_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "predictions_sha256": CALLS_SHA, "pins": pins, "all": total,
            "tt_um_PUF": {"rst_n_high_0x00": len(zero), "of": 256,
                          "challenges_0x00": sum(1 for c in range(32) if all(
                              high[c + 32 * i] == 0 for i in range(8))),
                          "pins_that_move_in_reset": bin(ones & zeros
                                                         ).count("1")}}


def show(doc):
    print("  %-10s %4s   h right/tried   0,1   H         o,i     repeats"
          % ("pin", "took"))
    rows = sorted(doc["pins"].items())
    for pin, p in rows:
        def cell(ks):
            r = sum(p["calls"][k]["right"] for k in ks)
            return "%d/%d" % (r, r + sum(p["calls"][k]["wrong"] for k in ks))
        print("  %-10s %4s   %-15s %-5s %-9s %-7s %d/%d" % (
            pin, ",".join(map(str, p["took"])), cell("h"), cell("01"),
            cell("H"), cell("oi"), p["again_same"], p["again"]))
    for k in KINDS[:-1]:
        t = doc["all"][k]
        print("  %s  right %4d  wrong %4d  not tried %4d" % (
            k, t["right"], t["wrong"], t["not_tried"]))
    did = "".join(p["did"] for _, p in rows)
    print("  all 2048: keeps %d, reads 1 %d, reads 0 %d, turns %d, not seen"
          " both ways %d" % tuple(did.count(x) for x in "k10t."))
    c = doc["tt_um_PUF"]
    print("  tt_um_PUF: 0x00 for %d of 32 challenges, %d of 256 ui_in values,"
          " %d pins move while rst_n is low" % (
              c["challenges_0x00"], c["rst_n_high_0x00"],
              c["pins_that_move_in_reset"]))


def load_calls(path=CALLS):
    with open(path, "rb") as fh:
        data = fh.read()
    if hashlib.sha256(data).hexdigest() != CALLS_SHA:
        raise Bad("%s is not the file that was archived"
                  % os.path.basename(path))
    return json.loads(data.decode())


def read_text(path):
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read().replace("\r\n", "\n")


def made_up(does, rounds=8, seed=1, high=0):
    """A log like the board prints, from a chip whose pins do this."""
    rng = random.Random(seed)

    def say(kind, body):
        out.append("%s %s %04x" % (kind, body, check(kind + body)))

    out = ["# META " + json.dumps({"clk_hz": 10000000, "run_ms": 30})]
    for kind in "LH":
        for i in range(0, 256, 32):
            say(kind, "%02x %s" % (i, "".join("%02x" % (
                high if kind == "H" else rng.randrange(256))
                for _ in range(32))))
    now, line, n = 0x5a, [], 0
    say("B", "5a")
    for _ in range(rounds):
        for c in rng.sample(range(256), 256):
            for p in range(8):
                d = does[p][c]
                if d != "k":
                    now = now & ~(1 << p) | int(d) << p
            line.append("%02x%02x" % (c, now))
            if len(line) == 16:
                say("R", "%03d %s" % (n, "".join(line)))
                line, n = [], n + 1
    return "\n".join(out + ["# done, %d lines of reads" % n]) + "\n"


def selftest():
    ok = True

    def say(cond, what_):
        print("  %-5s %s" % ("ok" if cond else "FAIL", what_))
        return bool(cond)

    def refuses(text, word):
        try:
            parse(text)
        except Bad as e:
            return word in str(e)
        return False

    calls = load_calls()
    rows = [calls["pins"]["uo_out[%d]" % p]["calls"] for p in range(8)]
    rng = random.Random(2)
    does = [["k" if x in "hH" else "1" if x in "1i" else "0" if x in "0o"
             else "%d" % rng.randrange(2) for x in r] for r in rows]
    log = made_up(does, 40)
    a = score(log, calls)["all"]
    ok &= say(all(t["wrong"] == 0 for t in a.values()) and
              a["h"]["right"] > 550 and a["1"]["right"] == 15,
              "a chip that does what was called gets no wrong call")
    race = [["%d" % rng.randrange(2) for _ in r] for r in rows]
    a = score(made_up(race), calls)["all"]
    ok &= say(a["h"]["right"] == 0 and a["h"]["wrong"] > 550,
              "one that compares ring speeds gets every h wrong")
    dead = [["k"] * 256 for _ in rows]
    d = score(made_up(dead, high=4), calls)
    ok &= say(d["all"]["h"] == {"right": 0, "wrong": 0, "not_tried": 612}
              and d["pins"]["uo_out[1]"]["took"] == [1]
              and d["all"]["1"]["wrong"] == 15
              and d["tt_um_PUF"]["challenges_0x00"] == 0,
              "pins that never move: h not tried, a call of 1 on a 0 wrong")
    zero = [["k" if x in "hH" else "0" for x in r] for r in rows]
    a = score(made_up(zero, 40), calls)["all"]
    ok &= say(a["o"]["right"] == 0 and a["o"]["wrong"] == 0,
              "a 0 on a pin that is always 0 is not counted as right")
    ok &= say([what(x) for x in ((1, 0), (1, 1), (0, 0), (0, 1))]
              == ["keep", "1", "0", "turn"], "the four things a pin can do")
    rows_ = log.splitlines()
    at = [i for i, s in enumerate(rows_) if s.startswith("R ")][40]
    s = rows_[at]
    flip = s[:20] + ("0" if s[20] != "0" else "1") + s[21:]
    ok &= say(refuses("\n".join(rows_[:at] + [flip] + rows_[at + 1:]),
                      "check"), "one wrong digit is caught")
    ok &= say(refuses("\n".join(rows_[:at] + rows_[at + 1:]), "expected"),
              "a missing line is caught")
    ok &= say(refuses("\n".join(rows_[:-1]), "not complete"),
              "a run that stopped early is caught")
    ok &= say(refuses(log.replace('"run_ms": 30', '"run_ms": 19'), "clocks"),
              "a run with too few clocks is caught")
    print("\n  %s" % ("all good" if ok else "SELFTEST FAILED"))
    return 0 if ok else 1


def verify_archive():
    if not os.path.exists(LOG):
        print("  no chip read yet")
        return 0
    doc = score(read_text(LOG), load_calls())
    with open(ARCHIVE) as fh:
        ok = json.load(fh) == doc
    show(doc)
    print("  %s %s from the log" % ("ok   " if ok else "FAIL ",
                                    os.path.basename(ARCHIVE)))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("log", nargs="?", default=LOG)
    ap.add_argument("--json")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--verify-archive", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.verify_archive:
        return verify_archive()
    try:
        doc = score(read_text(a.log), load_calls())
    except Bad as e:
        print("  " + str(e))
        return 1
    show(doc)
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, sort_keys=True)
            fh.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
