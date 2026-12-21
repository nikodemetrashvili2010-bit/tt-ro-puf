#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""G.4, the acquisition protocol and the 2027 analysis, frozen before
silicon."""

import argparse
import copy
import csv
import hashlib
import itertools
import json
import math
import os
import re
import sys
from fractions import Fraction

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

PREREG = os.path.join(HERE, "PREREGISTRATION.json")
OBS = os.path.join(HERE, "OBSERVABILITY.json")
REGIONS = os.path.join(HERE, "ARMC_REGIONS.json")
TOLERANCES = os.path.join(ROOT, "extraction", "TOLERANCES.json")

AMENDMENT = os.path.join(HERE, "PREREG_AMENDMENT.json")
AMENDMENT2 = os.path.join(HERE, "PREREG_AMENDMENT_2.json")
AMENDMENT3 = os.path.join(HERE, "PREREG_AMENDMENT_3.json")
PREDICTIONS = os.path.join(HERE, "PREDICTIONS.json")
SPEF_TABLES = {"A": ("sim/spice/gono/rc_validation_3arm.csv", "rc_MHz"),
               "B": ("sim/spice/gono/armb3/armb_instances_out.txt", "f_kNN"),
               "C": ("sim/spice/gono/rc_validation_armc.csv", "rc_MHz")}
MAGIC_TABLE = ("sim/spice/magic/magic_rings.csv", "magic_MHz")
IMPL = os.path.join(HERE, "primary_tests.py")
FIRMWARE = os.path.join(ROOT, "firmware", "measure_puf.py")
TEMPLATE = os.path.join(HERE, "ARMC_TEMPLATE.json")
HOOKS = (os.path.join(ROOT, "dualarm", "src", "armc_fix.tcl"),
         os.path.join(ROOT, "src", "armc_fix.tcl"))

LIBRARY_VOLTS = (1.60, 1.95)

METHOD_KEYS = ("statistic", "centring", "test", "shuffles", "seed",
               "generator", "sided", "level", "interval", "decision")
M2_METHOD_KEYS = ("statistic", "shuffles", "seed", "generator", "sided", "p")

FROZEN_SHA256 = \
    "81b697b4904dd406586df06d8ff411fdcd50b331420eba62c840bc4bfec58b8f"

RECORDED_IN = (("docs/phaseE_preregistration.md", True),
               ("PLAN_TO_DECEMBER.md", False))

N_PER_ARM = 16


def sha256_file(path):
    with open(path, "rb") as fh:
        blob = fh.read()
    if b"\x00" in blob[:8000] or blob.count(b"\r") != blob.count(b"\r\n"):
        return hashlib.sha256(blob).hexdigest()
    return hashlib.sha256(blob.replace(b"\r\n", b"\n")).hexdigest()


class Results(object):
    def __init__(self):
        self.rows = []

    def add(self, cid, name, ok, detail=""):
        self.rows.append({"id": cid, "name": name, "pass": bool(ok),
                          "detail": detail})
        return ok

    def failed(self):
        return [r["id"] for r in self.rows if not r["pass"]]


def build_pairs(arms, n_per_arm=N_PER_ARM):
    out = []
    for arm in arms:
        for j in range(n_per_arm // 2):
            out.append({"arm": arm, "a": 2 * j, "b": 2 * j + 1,
                        "id": "%s%d" % (arm, j)})
    return out


def condition_cells(cond):
    return list(itertools.product(cond["voltage_v"],
                                  cond["temperature_c"],
                                  cond["window_selects"]))


def run_checks(pre, obs, regions, tol, tol_hash, prereg_path=PREREG,
               frozen=None):
    res = Results()
    frozen = FROZEN_SHA256 if frozen is None else frozen
    got = sha256_file(prereg_path)
    res.add("P01", "the preregistration is the one that was frozen",
            got == frozen, "sha256 %s" % got[:16])

    dep = pre["depends_on"]["tolerances"]
    res.add("P02", "the A.5 tolerances it leans on are the frozen ones",
            dep["sha256"] == tol_hash,
            "declared %s, actual %s" % (dep["sha256"][:12], tol_hash[:12]))

    txt = json.dumps(pre)
    leaked = []
    for v in (tol["margin_rule"]["high_margin_threshold_fF"],
              tol["margin_rule"]["sigma_pair_fF"]):
        if len(str(v)) >= 4 and str(v) in txt:
            leaked.append(str(v))
    kv = tol["margin_rule"]["k"]
    for form in ('"k": %d' % kv, "k = %d" % kv, "k=%d" % kv,
                 "k is %d" % kv):
        if form in txt:
            leaked.append(form)
    res.add("P03", "no threshold from the tolerances file is copied into this",
            not leaked, "copied: %s" % (", ".join(leaked) or "none"))

    pairs = build_pairs(pre["pairing"]["arms"])
    per_arm = pre["pairing"]["pairs_per_arm"]
    res.add("P04", "the pairing covers every ring once, in every arm",
            len(pairs) == pre["pairing"]["pairs_total"]
            and all(sorted([p["a"] for p in pairs if p["arm"] == arm]
                           + [p["b"] for p in pairs if p["arm"] == arm])
                    == list(range(N_PER_ARM))
                    for arm in pre["pairing"]["arms"])
            and per_arm * len(pre["pairing"]["arms"])
            == pre["pairing"]["pairs_total"],
            "%d pairs over %d arms" % (len(pairs),
                                       len(pre["pairing"]["arms"])))

    res.add("P05", "the arms are the three the chip will carry",
            pre["pairing"]["arms"] == ["A", "B", "C"]
            and regions["select"]["oscillators"]
            == N_PER_ARM * len(pre["pairing"]["arms"]),
            "%s, %d oscillators" % (pre["pairing"]["arms"],
                                    regions["select"]["oscillators"]))

    res.add("P06", "the bit convention is the tolerances file's, word for word",
            tol["margin_rule"]["sign_convention"].startswith("sign of f_a - f_b")
            and pre["pairing"]["bit_convention"].startswith(
                "sign of f_a minus f_b"),
            "both read on f_a minus f_b")

    cond = pre["conditions"]
    safe = obs["windows"]["safe"]
    bad_win = [w for w in cond["window_selects"] if w >= len(safe)]
    res.add("P07", "every window the protocol uses is a safe one in the spec",
            not bad_win
            and cond["overflow_window_select"] == len(safe),
            "safe selects %s, overflow select %d"
            % (cond["window_selects"], cond["overflow_window_select"]))

    res.add("P08", "the reference clock is the one the spec sized windows on",
            cond["reference_clock_hz"] == obs["clock_hz"],
            "%d against %d" % (cond["reference_clock_hz"], obs["clock_hz"]))

    cells = condition_cells(cond)
    stated = cond["cell_count_note"]
    res.add("P09", "the condition grid is complete and its size is stated",
            len(cells) == 27 and "27 cells" in stated
            and cond["repeats_per_cell"] > 1,
            "%d cells, %d repeats" % (len(cells), cond["repeats_per_cell"]))

    res.add("P10", "the corner box the protocol sweeps is the one simulated",
            min(cond["voltage_v"]) <= 1.62 and max(cond["voltage_v"]) >= 1.98
            and min(cond["temperature_c"]) <= -40
            and max(cond["temperature_c"]) >= 125,
            "%s V, %s C" % (cond["voltage_v"], cond["temperature_c"]))

    res.add("P11", "the overflow flag and the version bytes must be recorded",
            any("overflow" in m for m in cond["must_record"])
            and any("protocol version" in m for m in cond["must_record"]),
            "%d recorded fields" % len(cond["must_record"]))

    mets = pre["primary_metrics"]
    ids = [m["id"] for m in mets]
    res.add("P12", "every metric has an id, a definition and a direction",
            len(set(ids)) == len(ids) and len(ids) >= 4
            and all(m.get("definition") and m.get("direction") for m in mets),
            "%s" % ", ".join(ids))

    fal = pre["falsification"]
    res.add("P13", "the metrics the claim rests on can be falsified",
            set(fal) and set(fal) <= set(ids) and {"M1", "M4"} <= set(fal),
            "falsifiable: %s" % ", ".join(sorted(fal)))

    mult = pre["multiplicity"]
    declared = 3 + 3 + 1
    res.add("P14", "the test family is counted and the correction is declared",
            "%d tests" % declared in mult["family"].replace("Seven", "7")
            or "Seven tests" in mult["family"],
            mult["family"])
    res.add("P15", "the correction is Holm and it is named here, not later",
            mult["correction"].lower().startswith("holm"),
            mult["correction"][:40])

    res.add("P16", "predictions are archived before any die is read",
            pre["analysis_freeze"]["predictions_archived_before_measurement"]
            is True, "declared")

    res.add("P17", "no exclusion drops a reading for being inconvenient",
            "No reading is dropped for being an outlier"
            in pre["exclusions"]["no_other_exclusion"],
            "outlier rule present")
    return res


def frozen_value(pre, key):
    cur = pre
    for part in key.split("."):
        if isinstance(cur, list):
            hit = [m for m in cur if m.get("id") == part]
            if len(hit) != 1:
                raise KeyError(key)
            cur = hit[0]
        else:
            cur = cur[part]
    return cur


def nand_y_um(hook_text):
    out = {}
    for m in re.finditer(r"g_armc\\\[(\d+)\\\]\.u_roc\.u_nand\} (\d+) (\d+)",
                         hook_text):
        out[int(m.group(1))] = int(m.group(3)) / 1000.0
    return out


def amendment_checks(pre, am, ctx):
    res = Results()
    items = {it.get("id"): it for it in am.get("amends", [])}

    rec = am.get("frozen_record", {}).get("chip/PREREGISTRATION.json")
    res.add("A01", "the amendment records the frozen preregistration by hash",
            rec == FROZEN_SHA256 == ctx["prereg_hash"],
            "recorded %s, frozen %s, on disk %s"
            % (str(rec)[:12], FROZEN_SHA256[:12], ctx["prereg_hash"][:12]))

    why = " ".join(am.get("not_a_preregistration_why", []))
    res.add("A02", "it says on its face it is not a preregistration",
            am.get("kind") == "amendment"
            and am.get("not_a_preregistration") is True
            and am.get("supersedes_nothing") is True
            and "never be cited" in why
            and am.get("dies_read_when_written") == 0,
            "dies read when written: %s" % am.get("dies_read_when_written"))

    unquoted = []
    for iid, it in sorted(items.items()):
        try:
            v = frozen_value(pre, it["frozen_key"])
        except (KeyError, TypeError):
            unquoted.append("%s names no key %s" % (iid, it.get("frozen_key")))
            continue
        if "frozen_text" in it:
            if not (isinstance(v, str) and it["frozen_text"]
                    and it["frozen_text"] in v):
                unquoted.append("%s misquotes %s" % (iid, it["frozen_key"]))
        elif it.get("frozen_value") != v:
            unquoted.append("%s has %s as %s, frozen %s"
                            % (iid, it["frozen_key"], it.get("frozen_value"),
                               v))
    res.add("A03", "every item quotes the frozen text it amends, as frozen",
            items and not unquoted,
            "; ".join(unquoted) or "%d items" % len(items))

    late = []
    for iid, it in sorted(items.items()):
        d = it.get("decided", "")
        if not (pre["frozen"] < d <= am.get("written", "")
                and d[:7] < pre["silicon_expected"]):
            late.append("%s dated %s" % (iid, d))
        for k in ("by", "now", "why", "gives_up"):
            if not it.get(k):
                late.append("%s has no %s" % (iid, k))
    ids = [it.get("id") for it in am.get("amends", [])]
    if len(set(ids)) != len(ids):
        late.append("two items share an id")
    res.add("A04", "every item is dated between the freeze and silicon, and "
                   "says who, what, why and what it gives up",
            not late, "; ".join(late) or "%d items" % len(items))

    fam = items.get("family", {})
    six = Fraction(1, 2) ** 6
    levels = fam.get("holm_levels")
    res.add("A05", "two primaries, Holm over two, and a perfect six of six "
                   "passes the first level where the frozen family failed it",
            fam.get("primaries") == ["M1 on Arm A", "M4"]
            and levels == [0.05 / 2, 0.05 / 1]
            and six < Fraction(1, 40) and six > Fraction(1, 140),
            "levels %s, six of six %s" % (levels, float(six)))

    volt = items.get("voltage", {})
    now = volt.get("now_value") or []
    res.add("A06", "the amended voltages lie inside the library's corners",
            len(now) == 3 and now[:2] == (volt.get("frozen_value") or [])[:2]
            and all(LIBRARY_VOLTS[0] <= v <= LIBRARY_VOLTS[1] for v in now),
            "%s V against %s" % (now, list(LIBRARY_VOLTS)))

    meth = items.get("m4_interval", {}).get("method", {})
    gaps = [k for k in METHOD_KEYS if meth.get(k) in (None, "")]
    impl = ctx["impl_text"]
    shf = re.search(r"(?m)^SHUFFLES = (\d+)$", impl)
    sed = re.search(r"(?m)^SEED = (\d+)$", impl)
    rimpl = am.get("reference_implementation", {}).get("chip/primary_tests.py")
    res.add("A07", "the M4 method is complete and is the implementation "
                   "recorded beside it",
            not gaps and rimpl == ctx["impl_hash"] and shf and sed
            and int(shf.group(1)) == meth.get("shuffles")
            and int(sed.group(1)) == meth.get("seed"),
            ", ".join(gaps) or "%s shuffles, seed %s, implementation %s"
            % (meth.get("shuffles"), meth.get("seed"), str(rimpl)[:12]))

    fw = ctx["fw_text"]
    wants = {"a seeded generator": r"random\.seed\(seed\)",
             "all 48 shuffled every round": r"_shuffled\(pairs, random\)",
             "the seed in the header": r'"seed": seed',
             "a time stamp on every row": r"count_first,t_ms",
             "count_first beside the count": r'"count_is": "second start"'}
    missing = [w for w, rx in sorted(wants.items()) if not re.search(rx, fw)]
    order = " ".join(items.get("order", {}).get("now", []))
    reading = " ".join(items.get("reading", {}).get("now", []))
    if "seeded" not in order:
        missing.append("the order item does not say seeded")
    if "second of two starts" not in reading or "count_first" not in reading:
        missing.append("the reading item does not name the second start")
    res.add("A08", "the order and the reading are what the bench firmware "
                   "does", not missing, ", ".join(missing) or
            "%d of %d found in firmware/measure_puf.py" % (len(wants),
                                                          len(wants)))

    ys = nand_y_um(ctx["hook_text"])
    lo, hi = ctx["arm_a_box"][1], ctx["arm_a_box"][3]
    below = sorted(i for i, y in ys.items() if y < lo)
    above = sorted(i for i, y in ys.items() if y > hi)
    halves = items.get("m4_secondary", {}).get("halves", {})
    res.add("A09", "the M4 secondary's halves are the rings the hook puts "
                   "below and above Arm A",
            len(ys) == 16 and len(below) == 8 and len(above) == 8
            and halves.get("below_arm_a") == below
            and halves.get("above_arm_a") == above,
            "%d rings in the hook, below %s, above %s"
            % (len(ys), below, above))
    return res


def amendment_context():
    with open(IMPL, "r", encoding="utf-8") as fh:
        impl = fh.read()
    with open(FIRMWARE, "r", encoding="utf-8") as fh:
        fw = fh.read()
    hook = [h for h in HOOKS if os.path.exists(h)]
    if not hook:
        raise SystemExit("missing input: armc_fix.tcl in dualarm/src or src")
    with open(hook[0], "r", encoding="utf-8") as fh:
        hook_text = fh.read()
    with open(TEMPLATE, "r", encoding="utf-8") as fh:
        box = json.load(fh)["arm_a"]["box_um"]
    return {"prereg_hash": sha256_file(PREREG), "impl_text": impl,
            "impl_hash": sha256_file(IMPL), "fw_text": fw,
            "hook_text": hook_text, "arm_a_box": box}


def load_amendment():
    with open(PREREG, "r", encoding="utf-8") as fh:
        pre = json.load(fh)
    with open(AMENDMENT, "r", encoding="utf-8") as fh:
        am = json.load(fh)
    return pre, am, amendment_context()


def amendment_main():
    pre, am, ctx = load_amendment()
    res = amendment_checks(pre, am, ctx)
    print("G.4 amendment, written %s, %d items, recording %s"
          % (am["written"], len(am["amends"]), FROZEN_SHA256[:16]))
    for it in am["amends"]:
        print("  %-13s %s  %s" % (it["id"], it["decided"], it["frozen_key"]))
    print()
    for r in res.rows:
        print("  %-4s %-58s %s" % (r["id"], r["name"][:58],
                                   "pass" if r["pass"] else "FAIL"))
    bad = res.failed()
    print("\n  %s" % ("all %d checks pass" % len(res.rows) if not bad
                      else "FAILED: " + ", ".join(bad)))
    for r in res.rows:
        if not r["pass"]:
            print("       %s: %s" % (r["id"], r["detail"]))
    bad2 = amendment2_main(pre, am)
    bad3 = amendment3_main(pre, am)
    return 1 if bad or bad2 or bad3 else 0


def amendment_selftest():
    pre, am, ctx = load_amendment()
    ok = True
    clean = amendment_checks(pre, am, ctx)
    if clean.failed():
        print("  FAIL: the amendment as it stands fails %s"
              % ", ".join(clean.failed()))
        return False
    print("  the amendment as it stands passes all %d checks"
          % len(clean.rows))

    def item(a, iid):
        return [it for it in a["amends"] if it["id"] == iid][0]

    def f_a03(a, c):
        item(a, "order")["frozen_text"] = item(a, "order")[
            "frozen_text"].replace("ABBA", "ABAB")

    def f_a07(a, c):
        c["impl_text"] = c["impl_text"].replace("SEED = 20261018",
                                                "SEED = 20261019")

    def f_a09(a, c):
        h = item(a, "m4_secondary")["halves"]
        h["below_arm_a"], h["above_arm_a"] = (
            sorted(h["below_arm_a"][1:] + [h["above_arm_a"][0]]),
            sorted(h["above_arm_a"][1:] + [h["below_arm_a"][0]]))

    faults = [
        ("A01", "the frozen file recorded by another hash",
         lambda a, c: a["frozen_record"].update(
             {"chip/PREREGISTRATION.json": "0" * 64})),
        ("A02", "an amendment that calls itself a preregistration",
         lambda a, c: a.update(not_a_preregistration=False)),
        ("A03", "a quote of the frozen order that is not what it says", f_a03),
        ("A04", "an item that does not say what it gives up",
         lambda a, c: item(a, "die").pop("gives_up")),
        ("A05", "Holm levels that are not the two-test ones",
         lambda a, c: item(a, "family").update(holm_levels=[0.05, 0.05])),
        ("A06", "a top voltage past the fast corner",
         lambda a, c: item(a, "voltage").update(
             now_value=[1.62, 1.8, 1.98])),
        ("A07", "an implementation seeded differently from the method",
         f_a07),
        ("A08", "a bench firmware that reads in a fixed order",
         lambda a, c: c.update(fw_text=c["fw_text"].replace(
             "_shuffled(pairs, random)", "list(pairs)"))),
        ("A09", "a ring swapped between the two halves", f_a09),
    ]
    for want, label, fault in faults:
        a2, c2 = copy.deepcopy(am), dict(ctx)
        fault(a2, c2)
        tripped = set(amendment_checks(pre, a2, c2).failed())
        if tripped == {want}:
            print("  ok    %-4s %s" % (want, label))
        else:
            print("  FAIL  %-4s %s -- tripped %s"
                  % (want, label, ", ".join(sorted(tripped)) or "nothing"))
            ok = False
    return ok


def table_mhz(rel, column, arm):
    with open(os.path.join(ROOT, rel), "r", encoding="utf-8") as fh:
        text = fh.read()
    if column == "f_kNN":
        got = [(int(m.group(1)), float(m.group(2)) / 1e6) for m in
               re.finditer(r"(?m)^f_k(\d+)\s*=\s*([0-9.eE+-]+)\s*$", text)]
    else:
        rows = list(csv.DictReader(text.splitlines()))
        if rows and "ring" in rows[0]:
            got = [(int(r["ring"][1:]), float(r[column])) for r in rows
                   if r["ring"][:1] == arm]
        else:
            got = [(int(r["ro"]), float(r[column])) for r in rows]
    if sorted(i for i, _ in got) != list(range(N_PER_ARM)):
        raise SystemExit("%s: Arm %s does not have rings 0 to %d once each"
                         % (rel, arm, N_PER_ARM - 1))
    return [f for _, f in sorted(got)]


def separations(f):
    mean = sum(f) / len(f)
    return [(f[2 * j] - f[2 * j + 1]) / mean * 100.0
            for j in range(len(f) // 2)]


def scored_pairs(first, second, line):
    s1, s2 = separations(first), separations(second)
    name = lambda j: "%d/%d" % (2 * j, 2 * j + 1)
    frozen = [name(j) for j, x in enumerate(s1) if abs(x) >= line]
    both = [name(j) for j, (x, y) in enumerate(zip(s1, s2))
            if abs(x) >= line and abs(y) >= line and (x > 0) == (y > 0)]
    return frozen, both


def amendment2_context():
    with open(TOLERANCES, "r", encoding="utf-8") as fh:
        tol = json.load(fh)
    rels = [rel for rel, _ in SPEF_TABLES.values()] + [MAGIC_TABLE[0]]
    ctx = {"prereg_hash": sha256_file(PREREG),
           "am1_hash": sha256_file(AMENDMENT),
           "tol_hash": sha256_file(TOLERANCES),
           "line": tol["margin_rule"]["high_margin_threshold_pct_f"],
           "hashes": dict((rel, sha256_file(os.path.join(ROOT, rel)))
                          for rel in rels),
           "first": {}, "second": {}}
    for arm, (rel, col) in sorted(SPEF_TABLES.items()):
        ctx["first"][arm] = table_mhz(rel, col, arm)
        ctx["second"][arm] = table_mhz(MAGIC_TABLE[0], MAGIC_TABLE[1], arm)
    return ctx


def load_amendment2():
    with open(AMENDMENT2, "r", encoding="utf-8") as fh:
        return json.load(fh)


def amendment2_checks(pre, am1, am2, ctx):
    res = Results()
    items = {it.get("id"): it for it in am2.get("amends", [])}

    rec = am2.get("frozen_record", {}).get("chip/PREREGISTRATION.json")
    rec1 = am2.get("amendment_record", {}).get("chip/PREREG_AMENDMENT.json")
    res.add("B01", "it records the frozen file and the first amendment by "
                   "hash",
            rec == FROZEN_SHA256 == ctx["prereg_hash"]
            and rec1 == ctx["am1_hash"],
            "frozen %s, first amendment recorded %s, on disk %s"
            % (str(rec)[:12], str(rec1)[:12], ctx["am1_hash"][:12]))

    why = " ".join(am2.get("not_a_preregistration_why", []))
    res.add("B02", "it says on its face it is not a preregistration",
            am2.get("kind") == "amendment"
            and am2.get("not_a_preregistration") is True
            and am2.get("supersedes_nothing") is True
            and "never be cited" in why
            and am2.get("dies_read_when_written") == 0,
            "dies read when written: %s" % am2.get("dies_read_when_written"))

    unquoted = []
    for iid, it in sorted(items.items()):
        try:
            v = frozen_value(pre, it["frozen_key"])
        except (KeyError, TypeError):
            unquoted.append("%s names no key %s" % (iid, it.get("frozen_key")))
            continue
        if not (isinstance(v, str) and it.get("frozen_text")
                and it["frozen_text"] in v):
            unquoted.append("%s misquotes %s" % (iid, it["frozen_key"]))
        if "first_amendment_text" in it:
            w = am1.get(it.get("first_amendment_key", ""))
            if isinstance(w, list):
                w = " ".join(w)
            if not (isinstance(w, str) and it["first_amendment_text"]
                    and it["first_amendment_text"] in w):
                unquoted.append("%s misquotes the first amendment's %s"
                                % (iid, it.get("first_amendment_key")))
    res.add("B03", "every item quotes what it amends, as it stands in both "
                   "files",
            bool(items) and not unquoted,
            "; ".join(unquoted) or "%d item(s)" % len(items))

    late = []
    for iid, it in sorted(items.items()):
        d = it.get("decided", "")
        if not (am1.get("written", "") < d <= am2.get("written", "")
                and d[:7] < pre["silicon_expected"]):
            late.append("%s dated %s" % (iid, d))
        for k in ("by", "now", "why", "gives_up"):
            if not it.get(k):
                late.append("%s has no %s" % (iid, k))
    ids = [it.get("id") for it in am2.get("amends", [])]
    if len(set(ids)) != len(ids):
        late.append("two items share an id")
    res.add("B04", "every item is dated after the first amendment and before "
                   "silicon, and says who, what, why and what it gives up",
            bool(items) and not late, "; ".join(late) or "%d item(s)"
            % len(items))

    tables = am2.get("tables", {})
    wrong = []
    named = [(tables.get("first", {}).get(arm, {}), rel, col,
              "Arm %s's first table" % arm)
             for arm, (rel, col) in sorted(SPEF_TABLES.items())]
    named.append((tables.get("second", {}),) + MAGIC_TABLE
                 + ("the second table",))
    for e, rel, col, what in named:
        if e.get("path") != rel or e.get("column") != col:
            wrong.append("%s is %s %s, not %s %s" % (what, e.get("path"),
                                                    e.get("column"), rel, col))
        elif e.get("sha256") != ctx["hashes"][rel]:
            wrong.append("%s recorded %s, on disk %s"
                         % (rel, str(e.get("sha256"))[:12],
                            ctx["hashes"][rel][:12]))
    e = tables.get("line", {})
    if not (e.get("path") == "extraction/TOLERANCES.json"
            and e.get("key") == "margin_rule.high_margin_threshold_pct_f"
            and e.get("sha256") == pre["depends_on"]["tolerances"]["sha256"]
            == ctx["tol_hash"]):
        wrong.append("the line is not read from the frozen TOLERANCES.json")
    res.add("B05", "the rule reads the archive's SPEF tables, magic's table "
                   "and the frozen line, each the file recorded beside it",
            not wrong, "; ".join(wrong) or "%d files, every hash the one on "
            "disk" % (len(named) + 1))

    it = items.get("abstention", {})
    off, got = [], []
    for arm in "ABC":
        frozen, both = scored_pairs(ctx["first"][arm], ctx["second"][arm],
                                    ctx["line"])
        got.append("%s %s" % (arm, ",".join(both) or "none"))
        listed = (it.get("scored") or {}).get(arm)
        if listed != both:
            off.append("Arm %s lists %s, the rule gives %s"
                       % (arm, listed, both))
        listed = (it.get("scored_as_frozen") or {}).get(arm)
        if listed != frozen:
            off.append("Arm %s lists %s as frozen, the frozen rule gives %s"
                       % (arm, listed, frozen))
    res.add("B06", "the pairs it lists as scored are what the rule gives on "
                   "those tables, and so are the frozen rule's",
            bool(it) and not off, "; ".join(off) or "; ".join(got))
    return res


def amendment2_main(pre, am1):
    am2 = load_amendment2()
    ctx = amendment2_context()
    res = amendment2_checks(pre, am1, am2, ctx)
    print("\nG.4 second amendment, written %s, %d item(s), recording %s and %s"
          % (am2["written"], len(am2["amends"]), FROZEN_SHA256[:16],
             ctx["am1_hash"][:16]))
    for it in am2["amends"]:
        print("  %-13s %s  %s" % (it["id"], it["decided"], it["frozen_key"]))
    print("  line          %s percent of the arm's mean, from TOLERANCES.json"
          % ctx["line"])
    for arm in "ABC":
        frozen, both = scored_pairs(ctx["first"][arm], ctx["second"][arm],
                                    ctx["line"])
        print("  Arm %s scores  %s, as frozen %s"
              % (arm, " ".join(both) or "none", " ".join(frozen) or "none"))
    print()
    for r in res.rows:
        print("  %-4s %-58s %s" % (r["id"], r["name"][:58],
                                   "pass" if r["pass"] else "FAIL"))
    bad = res.failed()
    print("\n  %s" % ("all %d checks pass" % len(res.rows) if not bad
                      else "FAILED: " + ", ".join(bad)))
    for r in res.rows:
        if not r["pass"]:
            print("       %s: %s" % (r["id"], r["detail"]))
    return bad


def amendment2_selftest():
    with open(PREREG, "r", encoding="utf-8") as fh:
        pre = json.load(fh)
    with open(AMENDMENT, "r", encoding="utf-8") as fh:
        am1 = json.load(fh)
    am2 = load_amendment2()
    ctx = amendment2_context()
    clean = amendment2_checks(pre, am1, am2, ctx)
    if clean.failed():
        print("  FAIL: the second amendment as it stands fails %s"
              % ", ".join(clean.failed()))
        return False
    print("  the second amendment as it stands passes all %d checks"
          % len(clean.rows))

    def item(a):
        return [it for it in a["amends"] if it["id"] == "abstention"][0]

    def f_b03(a, c):
        item(a)["frozen_text"] = item(a)["frozen_text"].replace("below",
                                                                "above")

    def f_b06(a, c):
        item(a)["scored"]["A"] = ["0/1"] + item(a)["scored"]["A"]

    def f_b06_table(a, c):
        s = list(c["second"]["A"])
        s[0] = s[1] * 1.015
        c["second"]["A"] = s

    faults = [
        ("B01", "the first amendment recorded by another hash",
         lambda a, c: a["amendment_record"].update(
             {"chip/PREREG_AMENDMENT.json": "0" * 64})),
        ("B02", "an amendment written after a die was read",
         lambda a, c: a.update(dies_read_when_written=1)),
        ("B03", "a quote of the frozen abstention that is not what it says",
         f_b03),
        ("B04", "an item dated before the first amendment was written",
         lambda a, c: item(a).update(decided="2026-10-17")),
        ("B05", "magic's table recorded by another hash",
         lambda a, c: a["tables"]["second"].update(sha256="0" * 64)),
        ("B06", "a pair listed as scored that the rule does not score",
         f_b06),
        ("B06", "a magic table that calls 0/1 the SPEF's way", f_b06_table),
    ]
    ok = True
    for want, label, fault in faults:
        a2, c2 = copy.deepcopy(am2), copy.deepcopy(ctx)
        fault(a2, c2)
        tripped = set(amendment2_checks(pre, am1, a2, c2).failed())
        if tripped == {want}:
            print("  ok    %-4s %s" % (want, label))
        else:
            print("  FAIL  %-4s %s -- tripped %s"
                  % (want, label, ", ".join(sorted(tripped)) or "nothing"))
            ok = False
    return ok


def phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def amendment3_context():
    ctx = amendment2_context()
    ctx["am2_hash"] = sha256_file(AMENDMENT2)
    ctx["pred_hash"] = sha256_file(PREDICTIONS)
    with open(OBS, "r", encoding="utf-8") as fh:
        ctx["safe_windows"] = json.load(fh)["windows"]["safe"]
    with open(TOLERANCES, "r", encoding="utf-8") as fh:
        ctx["scaling_rule"] = json.load(fh)["margin_rule"]["scaling_rule"]
    with open(PREDICTIONS, "r", encoding="utf-8") as fh:
        arms = json.load(fh)["arms"]
    ctx["archived"] = dict((arm, arms[arm]["scored"]) for arm in "ABC")
    return ctx


def load_amendment3():
    with open(AMENDMENT3, "r", encoding="utf-8") as fh:
        return json.load(fh)


def all_right(first, second, line, sigma_ring):
    s1, s2 = separations(first), separations(second)
    _, both = scored_pairs(first, second, line)
    sp = sigma_ring * math.sqrt(2.0)
    pr = 1.0
    for j, (x, y) in enumerate(zip(s1, s2)):
        if "%d/%d" % (2 * j, 2 * j + 1) in both:
            pr *= phi(min(abs(x), abs(y)) / sp)
    return pr


def amendment3_checks(pre, am1, am2, am3, ctx):
    res = Results()
    listed = am3.get("amends", []) + am3.get("kept_as_frozen", [])
    items = {it.get("id"): it for it in listed}

    rec = am3.get("frozen_record", {}).get("chip/PREREGISTRATION.json")
    ams = am3.get("amendment_record", {})
    arc = am3.get("archive_record", {}).get("chip/PREDICTIONS.json")
    res.add("D01", "it records the frozen file, both amendments and the "
                   "archive by hash",
            rec == FROZEN_SHA256 == ctx["prereg_hash"]
            and ams.get("chip/PREREG_AMENDMENT.json") == ctx["am1_hash"]
            and ams.get("chip/PREREG_AMENDMENT_2.json") == ctx["am2_hash"]
            and arc == ctx["pred_hash"],
            "second amendment recorded %s, on disk %s; archive recorded %s,"
            " on disk %s"
            % (str(ams.get("chip/PREREG_AMENDMENT_2.json"))[:12],
               ctx["am2_hash"][:12], str(arc)[:12], ctx["pred_hash"][:12]))

    why = " ".join(am3.get("not_a_preregistration_why", []))
    res.add("D02", "it says on its face it is not a preregistration",
            am3.get("kind") == "amendment"
            and am3.get("not_a_preregistration") is True
            and am3.get("supersedes_nothing") is True
            and "never be cited" in why
            and am3.get("dies_read_when_written") == 0,
            "dies read when written: %s" % am3.get("dies_read_when_written"))

    unquoted = []
    for iid, it in sorted(items.items()):
        try:
            v = frozen_value(pre, it["frozen_key"])
        except (KeyError, TypeError):
            unquoted.append("%s names no key %s" % (iid, it.get("frozen_key")))
            continue
        if not (isinstance(v, str) and it.get("frozen_text")
                and it["frozen_text"] in v):
            unquoted.append("%s misquotes %s" % (iid, it["frozen_key"]))
        if "first_amendment_text" in it:
            w = am1.get(it.get("first_amendment_key", ""))
            if isinstance(w, list):
                w = " ".join(w)
            if not (isinstance(w, str) and it["first_amendment_text"]
                    and it["first_amendment_text"] in w):
                unquoted.append("%s misquotes the first amendment's %s"
                                % (iid, it.get("first_amendment_key")))
    res.add("D03", "every item quotes what it amends or keeps, as it stands",
            bool(items) and not unquoted,
            "; ".join(unquoted) or "%d item(s)" % len(items))

    late = []
    for iid, it in sorted(items.items()):
        d = it.get("decided", "")
        if not (am2.get("written", "") < d <= am3.get("written", "")
                and d[:7] < pre["silicon_expected"]):
            late.append("%s dated %s" % (iid, d))
        for k in ("by", "now", "why", "gives_up"):
            if not it.get(k):
                late.append("%s has no %s" % (iid, k))
    ids = [it.get("id") for it in listed]
    if len(set(ids)) != len(ids):
        late.append("two items share an id")
    res.add("D04", "every item is dated after the second amendment and "
                   "before silicon, and says who, what, why and what it "
                   "gives up",
            bool(items) and not late, "; ".join(late) or "%d item(s)"
            % len(items))

    nom = items.get("nominal", {})
    cond = pre["conditions"]
    volts = [it for it in am1.get("amends", []) if it.get("id") == "voltage"]
    box = volts[0]["now_value"] if volts else cond["voltage_v"]
    off = []
    if nom.get("voltage_v") != sorted(box)[1]:
        off.append("%s V is not the middle of the box %s"
                   % (nom.get("voltage_v"), box))
    if nom.get("temperature_c") != sorted(cond["temperature_c"])[1]:
        off.append("%s C is not the middle temperature"
                   % nom.get("temperature_c"))
    if nom.get("window_selects") != cond["window_selects"]:
        off.append("window selects %s, frozen %s"
                   % (nom.get("window_selects"), cond["window_selects"]))
    if nom.get("windows") != ctx["safe_windows"]:
        off.append("windows %s, OBSERVABILITY.json %s"
                   % (nom.get("windows"), ctx["safe_windows"]))
    if nom.get("readings_per_ring") != (len(cond["window_selects"])
                                        * cond["repeats_per_cell"]):
        off.append("%s readings a ring" % nom.get("readings_per_ring"))
    res.add("D05", "the nominal cell is the middle of the amended box, with "
                   "every safe window and every repeat",
            bool(nom) and not off, "; ".join(off) or "%s V, %s C, windows %s"
            % (nom.get("voltage_v"), nom.get("temperature_c"),
               nom.get("windows")))

    n = items.get("line", {}).get("numbers", {})
    line = ctx["line"]
    off = []
    old, new = n.get("mismatch_when_frozen_pct"), n.get("mismatch_now_pct")
    rng = n.get("mismatch_range_pct") or []
    at = n.get("all_scored_right_at_pct") or []
    if n.get("line_pct_f") != line:
        off.append("line %s, TOLERANCES.json %s" % (n.get("line_pct_f"),
                                                    line))
    if not (isinstance(old, float) and isinstance(new, float)
            and old > 0 and new > 0 and len(rng) == 2
            and at == [rng[0], new, rng[1]]):
        off.append("the mismatch figures are incomplete")
    else:
        if ("%s percent" % old) not in ctx["scaling_rule"]:
            off.append("TOLERANCES.json was not built on %s percent" % old)
        if abs(line / new - n.get("line_in_ring_sigmas", -1)) > 0.005:
            off.append("line in ring sigmas")
        wrong = 1.0 - phi(line / (new * math.sqrt(2.0)))
        if abs(wrong - n.get("pair_wrong_at_line", -1)) > 0.0005:
            off.append("a pair on the line is wrong %.4f of the time" % wrong)
        resc = line * new / old
        if abs(resc - n.get("rescaled_line_pct_f", -1)) > 0.0005:
            off.append("the rescaled line is %.4f" % resc)
        for arm in "ABC":
            f1, f2 = ctx["first"][arm], ctx["second"][arm]
            _, both = scored_pairs(f1, f2, line)
            if (n.get("scored") or {}).get(arm) != both \
                    or ctx["archived"][arm] != both:
                off.append("Arm %s scores %s at the line" % (arm, both))
            _, rb = scored_pairs(f1, f2, resc)
            if (n.get("scored_at_rescaled_line") or {}).get(arm) != rb:
                off.append("Arm %s scores %s at the rescaled line"
                           % (arm, rb))
        given = n.get("all_scored_right") or {}
        if sorted(given) != ["A", "C"]:
            off.append("chances given for arms %s" % sorted(given))
        for arm, vals in sorted(given.items()):
            if len(vals) != len(at):
                off.append("Arm %s gives %d chances" % (arm, len(vals)))
                continue
            for s, v in zip(at, vals):
                got = all_right(ctx["first"][arm], ctx["second"][arm],
                                line, s)
                if abs(got - v) > 0.0015:
                    off.append("Arm %s at %s percent is %.3f, not %s"
                               % (arm, s, got, v))
    res.add("D06", "the line it keeps, and every number it gives for it, "
                   "worked again from the tables and TOLERANCES.json",
            bool(n) and not off, "; ".join(off) or "line %s, rescaled %s"
            % (line, n.get("rescaled_line_pct_f")))

    m2 = items.get("m2_test", {})
    m = m2.get("method", {})
    miss = [k for k in M2_METHOD_KEYS if k not in m]
    text = " ".join(m2.get("now", []))
    good = (not miss and isinstance(m.get("shuffles"), int)
            and m["shuffles"] >= 10000 and isinstance(m.get("seed"), int)
            and str(m["seed"]) in m.get("generator", "")
            and str(m["seed"]) in text and str(m["shuffles"]) in text)
    res.add("D07", "M2's shuffles and seed are named, and the text says the "
                   "same",
            bool(m2) and good, "missing %s" % ", ".join(miss) if miss
            else "%s shuffles, seed %s" % (m.get("shuffles"), m.get("seed")))
    return res


def amendment3_main(pre, am1):
    am2 = load_amendment2()
    am3 = load_amendment3()
    ctx = amendment3_context()
    res = amendment3_checks(pre, am1, am2, am3, ctx)
    print("\nG.4 third amendment, written %s, %d item(s) and %d kept, "
          "recording %s" % (am3["written"], len(am3["amends"]),
                            len(am3["kept_as_frozen"]),
                            ctx["am2_hash"][:16]))
    for it in am3["amends"] + am3["kept_as_frozen"]:
        print("  %-13s %s  %s" % (it["id"], it["decided"], it["frozen_key"]))
    nom = [it for it in am3["amends"] if it["id"] == "nominal"]
    if nom:
        print("  nominal       %s V, %s C, windows %s pooled"
              % (nom[0]["voltage_v"], nom[0]["temperature_c"],
                 " ".join(str(w) for w in nom[0]["windows"])))
    print()
    for r in res.rows:
        print("  %-4s %-58s %s" % (r["id"], r["name"][:58],
                                   "pass" if r["pass"] else "FAIL"))
    bad = res.failed()
    print("\n  %s" % ("all %d checks pass" % len(res.rows) if not bad
                      else "FAILED: " + ", ".join(bad)))
    for r in res.rows:
        if not r["pass"]:
            print("       %s: %s" % (r["id"], r["detail"]))
    return bad


def amendment3_selftest():
    with open(PREREG, "r", encoding="utf-8") as fh:
        pre = json.load(fh)
    with open(AMENDMENT, "r", encoding="utf-8") as fh:
        am1 = json.load(fh)
    am2 = load_amendment2()
    am3 = load_amendment3()
    ctx = amendment3_context()
    clean = amendment3_checks(pre, am1, am2, am3, ctx)
    if clean.failed():
        print("  FAIL: the third amendment as it stands fails %s"
              % ", ".join(clean.failed()))
        return False
    print("  the third amendment as it stands passes all %d checks"
          % len(clean.rows))

    def item(a, iid):
        return [it for it in a["amends"] + a["kept_as_frozen"]
                if it["id"] == iid][0]

    def nums(a):
        return item(a, "line")["numbers"]

    def f_table(a, c):
        s = list(c["second"]["A"])
        s[10] = s[11]
        c["second"]["A"] = s

    faults = [
        ("D01", "the second amendment recorded by another hash",
         lambda a, c: a["amendment_record"].update(
             {"chip/PREREG_AMENDMENT_2.json": "0" * 64})),
        ("D01", "the archive recorded by another hash",
         lambda a, c: a["archive_record"].update(
             {"chip/PREDICTIONS.json": "0" * 64})),
        ("D02", "an amendment written after a die was read",
         lambda a, c: a.update(dies_read_when_written=1)),
        ("D03", "a quote of M1 that is not what it says",
         lambda a, c: item(a, "m1_sign").update(
             frozen_text="the number whose measured sign differs")),
        ("D04", "an item dated before the second amendment was written",
         lambda a, c: item(a, "nominal").update(decided="2026-10-20")),
        ("D05", "a nominal cell at 1.98 V, outside the amended box",
         lambda a, c: item(a, "nominal").update(voltage_v=1.98)),
        ("D05", "a nominal cell without the 2048 window",
         lambda a, c: item(a, "nominal").update(windows=[256, 512])),
        ("D06", "a pair that scores at the rescaled line",
         lambda a, c: nums(a)["scored_at_rescaled_line"].update(
             A=["12/13"])),
        ("D06", "a better chance than the tables give",
         lambda a, c: nums(a)["all_scored_right"].update(
             A=[0.998, 0.990, 0.924])),
        ("D06", "a magic table that puts Arm A's 10/11 level", f_table),
        ("D07", "M2's method without a seed",
         lambda a, c: item(a, "m2_test")["method"].pop("seed")),
    ]
    ok = True
    for want, label, fault in faults:
        a3, c3 = copy.deepcopy(am3), copy.deepcopy(ctx)
        fault(a3, c3)
        tripped = set(amendment3_checks(pre, am1, am2, a3, c3).failed())
        if tripped == {want}:
            print("  ok    %-4s %s" % (want, label))
        else:
            print("  FAIL  %-4s %s -- tripped %s"
                  % (want, label, ", ".join(sorted(tripped)) or "nothing"))
            ok = False
    return ok


def fixture_files(tmp, mutate=None):
    tol = {"margin_rule": {"k": 5, "high_margin_threshold_fF": 0.6622,
                           "sigma_pair_fF": 0.1324,
                           "sign_convention": "sign of f_a - f_b."}}
    obs = {"windows": {"safe": [256, 512, 2048], "overflow": 16384},
           "clock_hz": 50000000}
    regions = {"select": {"oscillators": 48}}
    pre = {
        "frozen": "2026-01-01", "gate": "G.4",
        "depends_on": {"tolerances": {"path": "extraction/TOLERANCES.json",
                                      "sha256": "", "used_for": "x"},
                       "observability": {"path": "chip/OBSERVABILITY.json",
                                         "used_for": "y"}},
        "pairing": {"rule": "adjacent", "why": "z", "pairs_per_arm": 8,
                    "arms": ["A", "B", "C"], "pairs_total": 24,
                    "bit_convention": "sign of f_a minus f_b, lower index "
                                      "first."},
        "conditions": {"voltage_v": [1.62, 1.80, 1.98],
                       "temperature_c": [-40, 25, 125],
                       "window_selects": [0, 1, 2],
                       "overflow_window_select": 3, "repeats_per_cell": 20,
                       "order": "ABBA", "reference_clock_hz": 50000000,
                       "cell_count_note": "27 cells",
                       "must_record": ["protocol version byte",
                                       "the sticky overflow flag"]},
        "exclusions": {"before_any_analysis": ["a"], "abstention": "b",
                       "no_other_exclusion":
                           "No reading is dropped for being an outlier."},
        "primary_metrics": [
            {"id": "M1", "name": "a", "definition": "d", "direction": "u"},
            {"id": "M2", "name": "b", "definition": "d", "direction": "u"},
            {"id": "M3", "name": "c", "definition": "d", "direction": "u"},
            {"id": "M4", "name": "e", "definition": "d", "direction": "u"}],
        "falsification": {"M1": "x", "M4": "y"},
        "multiplicity": {"family": "Seven tests.", "correction": "Holm",
                         "no_subgroup_hunting": "n"},
        "analysis_freeze": {"predictions_archived_before_measurement": True,
                            "note": "n"},
    }
    if mutate:
        mutate(pre, obs, regions, tol)
    p = os.path.join(tmp, "prereg.json")
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(pre, fh, indent=2, sort_keys=True)
        fh.write("\n")
    th = hashlib.sha256(json.dumps(tol, sort_keys=True).encode()).hexdigest()
    if not pre["depends_on"]["tolerances"]["sha256"]:
        pre["depends_on"]["tolerances"]["sha256"] = th
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(pre, fh, indent=2, sort_keys=True)
            fh.write("\n")
    return pre, obs, regions, tol, th, p


def run_fixture(tmp, mutate=None, frozen=None):
    pre, obs, regions, tol, th, p = fixture_files(tmp, mutate)
    with open(p, "r", encoding="utf-8") as fh:
        pre = json.load(fh)
    return run_checks(pre, obs, regions, tol, th, prereg_path=p,
                      frozen=frozen if frozen else sha256_file(p))


def selftest():
    import tempfile
    tmp = tempfile.mkdtemp(prefix="prereg")
    print("preregister selftest")
    ok = True
    res = run_fixture(tmp)
    if res.failed():
        print("  FAIL: clean fixture fails %s" % ", ".join(res.failed()))
        for r in res.rows:
            if not r["pass"]:
                print("        %s %s" % (r["id"], r["detail"]))
        ok = False
    else:
        print("  clean fixture passes all %d checks" % len(res.rows))

    faults = [
        ("P01", "a preregistration edited after freezing",
         dict(frozen="f" * 64)),
        ("P02", "leaning on a tolerances file that is not the frozen one",
         dict(mutate=lambda p, o, g, t: p["depends_on"]["tolerances"].update(
             sha256="a" * 64))),
        ("P03", "the abstention threshold copied in instead of referenced",
         dict(mutate=lambda p, o, g, t: p["exclusions"].update(
             abstention="abstain below 0.6622 fF"))),
        ("P04", "a pairing that leaves a ring out",
         dict(mutate=lambda p, o, g, t: p["pairing"].update(pairs_total=23))),
        ("P05", "two arms preregistered for a three-arm chip",
         dict(mutate=lambda p, o, g, t: p["pairing"].update(
             arms=["A", "B"], pairs_total=16))),
        ("P07", "a protocol window the spec calls unsafe",
         dict(mutate=lambda p, o, g, t: p["conditions"].update(
             window_selects=[0, 1, 3]))),
        ("P08", "a reference clock the windows were not sized on",
         dict(mutate=lambda p, o, g, t: p["conditions"].update(
             reference_clock_hz=25000000))),
        ("P09", "a condition grid that does not match its own stated size",
         dict(mutate=lambda p, o, g, t: p["conditions"].update(
             cell_count_note="24 cells"))),
        ("P10", "a corner box narrower than the one that was simulated",
         dict(mutate=lambda p, o, g, t: p["conditions"].update(
             voltage_v=[1.70, 1.80, 1.90]))),
        ("P11", "a protocol that does not record the overflow flag",
         dict(mutate=lambda p, o, g, t: p["conditions"].update(
             must_record=["protocol version byte"]))),
        ("P12", "a metric with no direction declared",
         dict(mutate=lambda p, o, g, t: p["primary_metrics"][2].update(
             direction=""))),
        ("P13", "a headline metric nothing could falsify",
         dict(mutate=lambda p, o, g, t: p["falsification"].pop("M4"))),
        ("P15", "a correction chosen later instead of named now",
         dict(mutate=lambda p, o, g, t: p["multiplicity"].update(
             correction="decide once the spread is known"))),
        ("P16", "predictions not archived before measurement",
         dict(mutate=lambda p, o, g, t: p["analysis_freeze"].update(
             predictions_archived_before_measurement=False))),
        ("P17", "an outlier filter smuggled into the exclusions",
         dict(mutate=lambda p, o, g, t: p["exclusions"].update(
             no_other_exclusion="Outliers beyond 3 sigma are dropped."))),
    ]
    for want, label, kwargs in faults:
        r2 = run_fixture(tmp, **kwargs)
        tripped = set(r2.failed())
        if tripped == {want}:
            print("  ok    %-4s %s" % (want, label))
        elif want in tripped:
            print("  FAIL  %-4s %s -- also tripped %s"
                  % (want, label, ", ".join(sorted(tripped - {want}))))
            ok = False
        else:
            print("  FAIL  %-4s %s -- tripped %s"
                  % (want, label, ", ".join(sorted(tripped)) or "nothing"))
            ok = False

    r3 = run_fixture(tmp, mutate=lambda p, o, g, t: t["margin_rule"].update(
        sign_convention="sign of f_b - f_a."))
    if set(r3.failed()) == {"P06"}:
        print("  ok    P06  the two files disagreeing about the bit's sign")
    else:
        print("  FAIL  P06  tripped %s" % (", ".join(r3.failed()) or "nothing"))
        ok = False
    r4 = run_fixture(tmp, mutate=lambda p, o, g, t: p["multiplicity"].update(
        family="some tests"))
    if set(r4.failed()) == {"P14"}:
        print("  ok    P14  a family that is never counted")
    else:
        print("  FAIL  P14  tripped %s" % (", ".join(r4.failed()) or "nothing"))
        ok = False

    pairs = build_pairs(["A", "B", "C"])
    good = (len(pairs) == 24
            and all(p["b"] == p["a"] + 1 for p in pairs)
            and sorted(set((p["arm"], p["a"]) for p in pairs)) ==
            sorted((arm, 2 * j) for arm in "ABC" for j in range(8)))
    print("  %-5s pairs  24 adjacent pairs, eight an arm, none repeated"
          % ("ok" if good else "FAIL"))
    ok = ok and good

    print("\n  the amendment, faults on copies of the real files")
    ok = amendment_selftest() and ok

    print("\n  the second amendment, faults on copies of the real files")
    ok = amendment2_selftest() and ok

    print("\n  the third amendment, faults on copies of the real files")
    ok = amendment3_selftest() and ok

    print("\n  %s" % ("all faults isolated" if ok else "SELFTEST FAILED"))
    return 0 if ok else 1


def freeze_check():
    got = sha256_file(PREREG)
    print("PREREGISTRATION.json sha256 %s" % got)
    ok = got == FROZEN_SHA256
    print("  %s preregister.py" % ("ok  " if ok else "FAIL"))
    if not ok:
        print("       has %s" % FROZEN_SHA256)
        print("       The plan was frozen before silicon. If it had to")
        print("       change, that belongs in a new dated file with a reason.")
    for rel, required in RECORDED_IN:
        path = os.path.join(ROOT, rel)
        if not os.path.exists(path):
            if required:
                print("  FAIL %s is missing" % rel)
                ok = False
            else:
                print("  --   %s is not in this tree, so not checked here"
                      % rel)
            continue
        with open(path, "r", encoding="utf-8") as fh:
            if got in fh.read():
                print("  ok   %s" % rel)
            else:
                print("  FAIL %s does not carry the hash" % rel)
                ok = False
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--freeze-check", action="store_true")
    ap.add_argument("--amendment", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.freeze_check:
        return freeze_check()
    if a.amendment:
        return amendment_main()

    for p in (PREREG, OBS, REGIONS, TOLERANCES):
        if not os.path.exists(p):
            raise SystemExit("missing input: %s" % p)
    with open(PREREG, "r", encoding="utf-8") as fh:
        pre = json.load(fh)
    with open(OBS, "r", encoding="utf-8") as fh:
        obs = json.load(fh)
    with open(REGIONS, "r", encoding="utf-8") as fh:
        regions = json.load(fh)
    with open(TOLERANCES, "r", encoding="utf-8") as fh:
        tol = json.load(fh)

    res = run_checks(pre, obs, regions, tol, sha256_file(TOLERANCES))
    pairs = build_pairs(pre["pairing"]["arms"])
    cells = condition_cells(pre["conditions"])
    reps = pre["conditions"]["repeats_per_cell"]
    osc = regions["select"]["oscillators"]

    print("G.4 preregistration, frozen %s, sha256 %s"
          % (pre["frozen"], sha256_file(PREREG)[:16]))
    print("  pairing     %s, %d pairs over %d arms"
          % (pre["pairing"]["rule"].split(":")[0], len(pairs),
             len(pre["pairing"]["arms"])))
    print("  conditions  %d cells, %d repeats, %d oscillators"
          % (len(cells), reps, osc))
    print("              %d readings a die, order %s"
          % (len(cells) * reps * osc, pre["conditions"]["order"].split(":")[0]))
    print("  metrics     %s" % ", ".join("%s %s" % (m["id"], m["name"])
                                         for m in pre["primary_metrics"]))
    print("  family      %s corrected %s" % (pre["multiplicity"]["family"],
                                             pre["multiplicity"]["correction"]))
    print("  abstention  read from extraction/TOLERANCES.json, not copied")
    print()
    for r in res.rows:
        print("  %-4s %-58s %s" % (r["id"], r["name"],
                                   "pass" if r["pass"] else "FAIL"))
    bad = res.failed()
    print("\n  %s" % ("all %d checks pass" % len(res.rows) if not bad
                      else "FAILED: " + ", ".join(bad)))
    for r in res.rows:
        if not r["pass"]:
            print("       %s: %s" % (r["id"], r["detail"]))

    if a.json:
        out = {"gate": "G.4", "frozen": pre["frozen"],
               "prereg_sha256": sha256_file(PREREG),
               "tolerances_sha256": sha256_file(TOLERANCES),
               "pairs": pairs, "condition_cells": len(cells),
               "readings_per_die": len(cells) * reps * osc,
               "metrics": [m["id"] for m in pre["primary_metrics"]],
               "checks": res.rows}
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2, sort_keys=True)
            fh.write("\n")
        print("  wrote %s" % a.json)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
