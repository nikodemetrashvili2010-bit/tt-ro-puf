#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""When the gds job fails, say why where a signed-out reader can see it."""

import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

ANNOTATION_LIMIT = 3600

LINE_LIMIT = 300

STEP_RX = re.compile(r"^(\d+)-(.+)$")

ERROR_RX = [
    re.compile(r"^\s*\[ERROR"),
    re.compile(r"^\s*ERROR[: ]"),
    re.compile(r"^%Error"),
    re.compile(r"^\s*Error:"),
    re.compile(r"^Traceback \(most recent call last\)"),
    re.compile(r"^\w*(Error|Exception): "),
    re.compile(r"child process exited abnormally"),
    re.compile(r"invalid command name"),
    re.compile(r'can\'t read "'),
    re.compile(r"^\s*Assertion.*failed"),
    re.compile(r"AssertionError"),
    re.compile(r"Fatal|FATAL"),
]

WARN_RX = [
    re.compile(r"^\s*\[WARNING"),
    re.compile(r"^\s*WARNING[: ]"),
    re.compile(r"^%Warning"),
]

CHANGE_RX = re.compile(
    r"\b(resiz|upsiz|downsiz|insert|remov|repair|replac|swap|buffer"
    r"|mirror|legaliz|clon)\w*", re.I)
DIGIT_RX = re.compile(r"\d")

LEAD_IN = 12
WARN_KEEP = 6
CHANGE_KEEP = 6
ELISION = "[...]"

RUNNER_PATH_RX = re.compile(r"/home/runner/work/[^/]+/[^/]+/")


READ_LIMIT = 2 * 1024 * 1024


def read_text(path, limit=READ_LIMIT):
    try:
        size = os.path.getsize(path)
        with io.open(path, "rb") as fh:
            if size > limit:
                fh.seek(size - limit)
            blob = fh.read()
    except OSError:
        return "", False
    text = blob.decode("utf-8", "replace")
    if size > limit:
        text = text.split("\n", 1)[-1]
    return text, size > limit


def find_run_dir(explicit, root):
    if explicit:
        return explicit if os.path.isdir(explicit) else None
    for rel in ("runs/wokwi", "gds_build/runs/wokwi"):
        cand = os.path.join(root, rel)
        if os.path.isdir(cand):
            return cand
    return None


def list_steps(run_dir):
    steps = []
    try:
        names = os.listdir(run_dir)
    except OSError:
        return steps
    for name in names:
        path = os.path.join(run_dir, name)
        if not os.path.isdir(path):
            continue
        m = STEP_RX.match(name)
        if not m:
            continue
        steps.append({"n": int(m.group(1)), "name": name, "path": path})
    steps.sort(key=lambda s: s["n"])
    return steps


def step_files(step):
    out = []
    for name in sorted(os.listdir(step["path"])):
        p = os.path.join(step["path"], name)
        if os.path.isfile(p):
            out.append((name, p, os.path.getsize(p)))
    return out


def step_logs(step):
    skip = {"config.json", "state_in.json", "state_out.json", "runtime.txt"}
    logs = [(n, p, s) for (n, p, s) in step_files(step) if n not in skip]
    logs.sort(key=lambda t: -t[2])
    return logs


def tail(text, n):
    lines = text.splitlines()
    return lines[-n:] if len(lines) > n else lines


def error_indices(text, keep=12):
    hits = []
    for i, line in enumerate(text.splitlines()):
        for rx in ERROR_RX:
            if rx.search(line):
                hits.append(i)
                break
    return hits[-keep:]


def error_lines(text, keep=12):
    lines = text.splitlines()
    return [lines[i] for i in error_indices(text, keep)]


def warn_indices(text, before, keep=None):
    if keep is None:
        keep = WARN_KEEP
    hits = []
    for i, line in enumerate(text.splitlines()):
        if i >= before:
            break
        for rx in WARN_RX:
            if rx.search(line):
                hits.append(i)
                break
    return hits[-keep:] if keep else []


def change_indices(text, before, keep=None):
    if keep is None:
        keep = CHANGE_KEEP
    hits = []
    for i, line in enumerate(text.splitlines()):
        if i >= before:
            break
        if CHANGE_RX.search(line) and DIGIT_RX.search(line):
            hits.append(i)
    return hits[-keep:] if keep else []


def quote_indices(text, keep=12, lead=None, warns=None, changes=None):
    if lead is None:
        lead = LEAD_IN
    lines = text.splitlines()
    errs = error_indices(text, keep)
    if not errs:
        return []
    first = errs[0]
    idx = set(errs)
    idx.update(i for i in range(max(0, first - lead), first)
               if lines[i].strip())
    idx.update(warn_indices(text, first, warns))
    idx.update(change_indices(text, first, changes))
    return sorted(idx)


def lines_at(text, idx):
    lines = text.splitlines()
    out, prev = [], None
    for i in idx:
        if prev is not None and i != prev + 1:
            out.append(ELISION)
        out.append(lines[i])
        prev = i
    return out


def clean(line):
    return RUNNER_PATH_RX.sub("", line.rstrip())


def collect(run_dir):
    rep = {
        "run_dir": run_dir,
        "steps": [],
        "entered": None,
        "reported": None,
        "completed": 0,
        "quotes": [],
        "sources": [],
        "empty_note": "",
        "truncated": [],
        "completed_all": False,
        "flow": {},
    }
    if run_dir is None:
        return rep

    steps = list_steps(run_dir)
    rep["steps"] = [{"n": s["n"], "name": s["name"]} for s in steps]
    if not steps:
        return rep

    rep["entered"] = steps[-1]["name"]

    def done(st):
        return os.path.exists(os.path.join(st["path"], "state_out.json"))

    unfinished = [st for st in steps if not done(st)]
    with_output = [st for st in unfinished if step_logs(st)]
    if with_output:
        reported = with_output[-1]
    elif unfinished:
        reported = unfinished[-1]
    else:
        reported = steps[-1]
    rep["reported"] = reported["name"]
    rep["completed"] = sum(
        1 for s in steps if os.path.exists(
            os.path.join(s["path"], "state_out.json")))
    rep["completed_all"] = rep["completed"] == len(steps)

    err_path = os.path.join(run_dir, "error.log")
    if os.path.exists(err_path) and os.path.getsize(err_path) > 0:
        body, cut = read_text(err_path)
        picked = error_lines(body) or tail(body, 12)
        if picked:
            rep["quotes"].append(("error.log", [clean(l) for l in picked],
                                  cut))
            rep["sources"].append(err_path)

    logs = [] if rep["completed_all"] else step_logs(reported)
    if logs:
        name, path, _ = logs[0]
        body, cut = read_text(path)
        if cut:
            rep["truncated"].append("%s/%s" % (reported["name"], name))
        picked = lines_at(body, quote_indices(body))
        if not picked:
            picked = tail(body, 20)
        if picked:
            rep["quotes"].append(
                ("%s/%s" % (reported["name"], name),
                 [clean(l) for l in picked], cut))
            rep["sources"].append(path)
        else:
            rep["empty_note"] = ("%s/%s is present and empty"
                                 % (reported["name"], name))
    elif rep["completed_all"]:
        rep["empty_note"] = ("every step finished, so look at the job's "
                             "later steps rather than at the flow")
    else:
        rep["empty_note"] = ("%s wrote no log of its own"
                             % reported["name"])

    for fn, keys in (("pdk.json", ("name", "version")),
                     ("resolved.json", ("PDK", "DESIGN_NAME"))):
        p = os.path.join(run_dir, fn)
        if not os.path.exists(p):
            continue
        try:
            data = json.loads(read_text(p)[0])
        except ValueError:
            continue
        for k in keys:
            if isinstance(data, dict) and k in data:
                rep["flow"][k] = data[k]
    return rep


def headline(rep):
    if rep["run_dir"] is None:
        return "no LibreLane run directory, so the flow never started"
    if not rep["steps"]:
        return "run directory is empty, so the flow never entered a step"
    if rep["completed_all"]:
        return ("LibreLane ran to the end, %d steps, so the job failed "
                "outside it" % len(rep["steps"]))
    return "LibreLane stopped in %s" % rep["reported"]


def body_lines(rep):
    out = []
    if rep["flow"]:
        out.append("flow: " + ", ".join(
            "%s %s" % (k, v) for k, v in sorted(rep["flow"].items())))
    if rep["steps"]:
        out.append("steps: %d entered, %d of them finished, last entered %s"
                   % (len(rep["steps"]), rep["completed"], rep["entered"]))
    if rep["empty_note"]:
        out.append(rep["empty_note"])
    for label, lines, cut in rep["quotes"]:
        out.append("")
        out.append("%s:%s" % (label, " (read from the end, the file is "
                              "longer than the read limit)" if cut else ""))
        for line in lines:
            out.append("  " + line[:LINE_LIMIT])
    if not rep["quotes"] and not rep["empty_note"]:
        out.append("nothing was quoted and no step left output to quote")
    return out


def encode_annotation(text):
    return (text.replace("%", "%25")
                .replace("\r", "%0D")
                .replace("\n", "%0A"))


TRIM_MARK = "  ... trimmed to fit the annotation ..."


def render_annotation(rep, trim=True):
    title = headline(rep)
    body = "\n".join(body_lines(rep))
    enc = encode_annotation(body)
    if not trim:
        return "::error title=%s::%s" % (title.replace("::", " "), enc)
    while len(enc) > ANNOTATION_LIMIT:
        lines = body.splitlines()
        if len(lines) <= 3:
            body = body[:ANNOTATION_LIMIT // 3]
            enc = encode_annotation(body)
            break
        cut = len(lines) // 2
        if lines[cut] == TRIM_MARK:
            del lines[cut + 1]
        else:
            lines[cut] = TRIM_MARK
        body = "\n".join(lines)
        enc = encode_annotation(body)
    return "::error title=%s::%s" % (title.replace("::", " "), enc)


def render_summary(rep):
    out = ["## gds failed", "", headline(rep), ""]
    if rep["steps"]:
        out.append("| step | output |")
        out.append("|---|---|")
        for s in rep["steps"]:
            mark = ("**stopped here**" if s["name"] == rep["reported"]
                    else "ran")
            out.append("| %s | %s |" % (s["name"], mark))
        out.append("")
    for label, lines, cut in rep["quotes"]:
        out.append("### %s%s" % (label, " (tail only)" if cut else ""))
        out.append("")
        out.append("```")
        out.extend(lines)
        out.append("```")
        out.append("")
    if rep["empty_note"]:
        out.append(rep["empty_note"])
        out.append("")
    return "\n".join(out)


class Results(object):
    def __init__(self):
        self.rows = []

    def add(self, cid, name, ok, detail=""):
        self.rows.append({"id": cid, "name": name, "pass": bool(ok),
                          "detail": detail})
        return ok

    def failed(self):
        return [r["id"] for r in self.rows if not r["pass"]]


def run_checks(rep, run_dir):
    res = Results()
    steps = list_steps(run_dir) if run_dir else []

    res.add("R01", "a run directory with at least one numbered step",
            bool(run_dir) and bool(steps),
            "run_dir=%s steps=%d" % (run_dir, len(steps)))

    numbers = [s["n"] for s in steps]
    res.add("R02", "steps ordered by number, not by name",
            numbers == sorted(numbers),
            "order %s" % (numbers[:6] + ["..."] if len(numbers) > 6
                          else numbers))

    named = [s for s in steps if s["name"] == rep["reported"]]
    if named:
        done = os.path.exists(os.path.join(named[0]["path"],
                                           "state_out.json"))
        res.add("R03", "the step named did not complete",
                not done,
                "every step completed, so LibreLane finished and the "
                "failure is outside it" if done
                else "%s did not finish" % rep["reported"])
    else:
        res.add("R03", "the step named did not complete",
                rep["reported"] is None, "no steps")

    allowed = set()
    if run_dir:
        allowed.add(os.path.abspath(os.path.join(run_dir, "error.log")))
        for s in steps:
            if s["name"] == rep["reported"]:
                for _, p, _ in step_logs(s):
                    allowed.add(os.path.abspath(p))
    stray = [p for p in rep["sources"] if os.path.abspath(p) not in allowed]

    off = []
    for (lbl, lines, _), path in zip(rep["quotes"], rep["sources"]):
        try:
            body, _ = read_text(path)
        except OSError:
            off.append("%s: could not be re-read" % lbl)
            continue
        pool = set(clean(l) for l in body.splitlines())
        for line in lines:
            if line != ELISION and line not in pool:
                off.append("%s: %r" % (lbl, line[:60]))
    res.add("R04", "every quoted line is a line of that step's log or of "
            "error.log",
            not stray and not off,
            ", ".join(["stray %s" % p for p in stray] + off) or "none")

    big = set()
    for path in rep["sources"]:
        try:
            if os.path.getsize(path) > READ_LIMIT:
                big.add(os.path.basename(path))
        except OSError:
            pass
    said = set(os.path.basename(lbl) for (lbl, _, cut) in rep["quotes"]
               if cut)
    res.add("R05", "a log too big to read whole is read from its end and "
            "said to be",
            said == big,
            "over the limit %s, reported as trimmed %s"
            % (sorted(big) or "none", sorted(said) or "none"))

    ann = render_annotation(rep)
    payload = ann.split("::", 2)[-1]
    res.add("R06", "the annotation fits GitHub's per-annotation limit",
            len(payload) <= ANNOTATION_LIMIT,
            "%d of %d characters" % (len(payload), ANNOTATION_LIMIT))

    summ = render_summary(rep)
    head = headline(rep)
    res.add("R07", "annotation and summary name the same step",
            head in ann and head in summ,
            "headline %r" % head)

    def carried(finder):
        for (lbl, lines, _), path in zip(rep["quotes"], rep["sources"]):
            if os.path.basename(path) == "error.log":
                continue
            try:
                body, _ = read_text(path)
            except OSError:
                continue
            errs = error_indices(body)
            if not errs:
                continue
            above = finder(body, errs[0])
            if not above:
                continue
            line = clean(body.splitlines()[above[-1]])
            return lbl, line, line in lines
        return "", None, True

    where, want, held = carried(lambda b, e: warn_indices(b, e, keep=1))
    res.add("R08", "the quote carries the log's own diagnosis above the "
            "error line",
            held,
            "no warning line above the error, nothing to carry"
            if want is None else "%s: %r" % (where, want[:70]))

    where, want, held = carried(lambda b, e: change_indices(b, e, keep=1))
    res.add("R09", "the quote carries what the step reported changing",
            held,
            "the step reported changing nothing, nothing to carry"
            if want is None else "%s: %r" % (where, want[:70]))
    return res


def wr(path, text):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


REAL_ERROR = """\
[INFO ODB-0227] LEF file: sky130A.tlef
[INFO ODB-0128] Design: tt_um_nikodemetrashvili20_ro_puf
Placing the following macros:
[ERROR TAP-0001] Endcap cell overlaps a fixed instance at (276000 106080).
Error: tapcell.tcl, 21 TAP-0001
child process exited abnormally
"""


DPL_DIAGNOSIS = (
    "[INFO RSZ-0027] Found 41 slew violations.\n"
    "[INFO RSZ-0028] Found 6 capacitance violations.\n"
    "[INFO RSZ-0030] Inserted 18 buffers in 12 nets.\n"
    "[INFO RSZ-0031] Resized 42 instances.\n"
    "[INFO DPL-0001] Placement Analysis\n"
    "[WARNING DPL-0005] Overlap check failed (12).\n"
    + "".join("  u_puf.u_core.g_ro_bank[%d].u_ro.g_inv[%d].u_inv overlaps "
              "u_puf.u_core.g_ro_bank[%d].u_ro.g_inv[%d].u_inv\n"
              % (i // 32, i % 32, i // 32, (i % 32) + 1)
              for i in range(200))
    + "[ERROR DPL-0033] detailed placement checks failed.\n"
      "Error: repair_design.tcl, 68 DPL-0033\n"
)


def build_fixture(tmp, lexical_trap=False, empty_tail=False,
                  no_step_log=False, no_error_lines=False,
                  long_lines=False, big_log=False, all_completed=False,
                  distant_diagnosis=False):
    run = os.path.join(tmp, "runs", "wokwi")
    os.makedirs(run)
    wr(os.path.join(run, "flow.log"), "Starting...\n")
    wr(os.path.join(run, "pdk.json"), json.dumps({"name": "sky130A"}))

    names = [
        (1, "verilator-lint"), (5, "yosys-jsonheader"),
        (6, "yosys-synthesis"), (9, "checker-netlistassignstatements"),
        (13, "openroad-floorplan"), (16, "odb-setpowerconnections"),
        (17, "odb-manualmacroplacement"), (18, "openroad-cutrows"),
        (19, "openroad-tapendcapinsertion"),
    ]
    if lexical_trap:
        names.append((44, "openroad-detailedrouting"))

    last = names[-1]
    for n, nm in names:
        d = os.path.join(run, "%d-%s" % (n, nm))
        os.makedirs(d)
        wr(os.path.join(d, "config.json"), "{}")
        wr(os.path.join(d, "state_in.json"), "{}")
        if (n, nm) != last or all_completed:
            wr(os.path.join(d, "state_out.json"), "{}")
        if (n, nm) != last:
            wr(os.path.join(d, "%s.log" % nm.split("-")[0]), "fine\n")

    ld = os.path.join(run, "%d-%s" % (last[0], last[1]))
    if not no_step_log:
        text = REAL_ERROR
        if no_error_lines:
            text = "".join("line %d of nothing interesting\n" % i
                           for i in range(40))
        if long_lines:
            text = REAL_ERROR + "".join(
                "[ERROR PAD-%04d] %s\n" % (i, "pad " * 120)
                for i in range(12))
        if distant_diagnosis:
            text = DPL_DIAGNOSIS
        if big_log:
            filler = "[INFO] routing net %d of very many\n"
            text = ("".join(filler % i
                            for i in range(READ_LIMIT // 30 + 5000))
                    + REAL_ERROR)
        wr(os.path.join(ld, "openroad.log"), text)

    if empty_tail:
        d = os.path.join(run, "%d-%s" % (last[0] + 1, "openroad-nextstep"))
        os.makedirs(d)
        wr(os.path.join(d, "config.json"), "{}")
        wr(os.path.join(d, "state_in.json"), "{}")

    return run


def run_fixture(tmp, **kwargs):
    run = build_fixture(tmp, **kwargs)
    rep = collect(run)
    return rep, run_checks(rep, run)


FAULTS = (
    ("R03", "a run where every step completed, so LibreLane finished and "
            "the failure is somewhere else", dict(all_completed=True)),
)


def fresh(tmp):
    import shutil
    shutil.rmtree(tmp)
    os.makedirs(tmp)


def selftest():
    import shutil
    import tempfile
    ok = True
    print("ci_failure_report selftest")
    tmp = tempfile.mkdtemp(prefix="cifix")

    def bad(msg):
        print("  FAIL  %s" % msg)

    try:
        rep, res = run_fixture(tmp)
        if res.failed():
            bad("clean fixture fails %s" % ", ".join(res.failed()))
            for r in res.rows:
                if not r["pass"]:
                    print("        %s %s" % (r["id"], r["detail"]))
            ok = False
        else:
            print("  clean fixture passes all %d checks, and names %s"
                  % (len(res.rows), rep["reported"]))
        if "TAP-0001" not in render_annotation(rep):
            bad("the annotation does not carry the OpenROAD error line")
            ok = False
        else:
            print("  ok    the annotation carries the OpenROAD error")

        fresh(tmp)
        rep, res = run_fixture(tmp, lexical_trap=True)
        if rep["reported"] == "44-openroad-detailedrouting" \
                and not res.failed():
            print("  ok    44 sorts after 9 and the report says so")
        else:
            bad("lexical trap: named %s, failed %s"
                % (rep["reported"], ", ".join(res.failed()) or "nothing"))
            ok = False

        fresh(tmp)
        rep, res = run_fixture(tmp, empty_tail=True)
        if rep["entered"] == "20-openroad-nextstep" \
                and rep["reported"] == "19-openroad-tapendcapinsertion" \
                and not res.failed():
            print("  ok    an empty step directory does not hide the step "
                  "that failed")
        else:
            bad("empty tail: entered %s named %s, failed %s"
                % (rep["entered"], rep["reported"],
                   ", ".join(res.failed()) or "nothing"))
            ok = False

        fresh(tmp)
        rep, res = run_fixture(tmp, no_step_log=True)
        if not rep["quotes"] and "wrote no log" in rep["empty_note"] \
                and not res.failed():
            print("  ok    a step that wrote nothing is reported as one")
        else:
            bad("no step log: quotes=%d note=%r failed=%s"
                % (len(rep["quotes"]), rep["empty_note"],
                   ", ".join(res.failed()) or "nothing"))
            ok = False

        fresh(tmp)
        rep, res = run_fixture(tmp, no_error_lines=True)
        if rep["quotes"] and not res.failed():
            print("  ok    a log with no error line in it is quoted anyway")
        else:
            bad("no error lines: quotes=%d failed=%s"
                % (len(rep["quotes"]), ", ".join(res.failed())))
            ok = False

        fresh(tmp)
        rep, res = run_fixture(tmp, long_lines=True)
        ann = render_annotation(rep)
        untrimmed = render_annotation(rep, trim=False)
        if res.failed():
            bad("long lines: trimmed report still fails %s"
                % ", ".join(res.failed()))
            ok = False
        elif TRIM_MARK.strip() not in ann:
            bad("long lines: nothing was trimmed")
            ok = False
        elif len(untrimmed.split("::", 2)[-1]) <= ANNOTATION_LIMIT:
            bad("long lines: the fixture does not overflow, so R06 is "
                "not being tested")
            ok = False
        else:
            print("  ok    R06  an oversized annotation is trimmed and "
                  "fits, and overflows when the trimmer is off")

        fresh(tmp)
        rep, res = run_fixture(tmp, big_log=True)
        quoted = " ".join(l for (_, lines, _) in rep["quotes"] for l in lines)
        cut = [lbl for (lbl, _, c) in rep["quotes"] if c]
        if "TAP-0001" in quoted and cut and not res.failed():
            print("  ok    an error past the read limit is still quoted, "
                  "and the quote says the file was read from its end")
        else:
            bad("big log: TAP-0001 quoted %s, trimmed %s, failed %s"
                % ("TAP-0001" in quoted, cut,
                   ", ".join(res.failed()) or "nothing"))
            ok = False

        global WARN_KEEP, CHANGE_KEEP
        fresh(tmp)
        run = build_fixture(tmp, distant_diagnosis=True)
        rep = collect(run)
        res = run_checks(rep, run)
        ann = render_annotation(rep)
        hw, hc = WARN_KEEP, CHANGE_KEEP
        WARN_KEEP, CHANGE_KEEP = 0, 0
        try:
            blind = run_checks(collect(run), run)
        finally:
            WARN_KEEP, CHANGE_KEEP = hw, hc
        if res.failed():
            bad("distant diagnosis: fails %s" % ", ".join(res.failed()))
            ok = False
        elif "DPL-0005" not in ann:
            bad("distant diagnosis: the annotation does not carry the "
                "line that says which check failed")
            ok = False
        elif "RSZ-0031" not in ann:
            bad("distant diagnosis: the annotation does not carry what "
                "the step reported changing")
            ok = False
        elif "DPL-0033" not in ann:
            bad("distant diagnosis: the annotation lost the error line")
            ok = False
        elif sorted(blind.failed()) != ["R08", "R09"]:
            bad("distant diagnosis: with both sweeps off, R08 and R09 "
                "should be the checks that fail, and %s did"
                % (", ".join(blind.failed()) or "nothing"))
            ok = False
        else:
            print("  ok    R08 R09  a diagnosis and a resize count two "
                  "hundred lines above the error are both quoted, and "
                  "both are missed when the sweeps are off")

        for want, label, kwargs in FAULTS:
            fresh(tmp)
            rep, res = run_fixture(tmp, **kwargs)
            tripped = set(res.failed())
            if tripped == {want}:
                print("  ok    %-4s %s" % (want, label))
            elif want in tripped:
                bad("%-4s %s -- also tripped %s"
                    % (want, label, ", ".join(sorted(tripped - {want}))))
                ok = False
            else:
                bad("%-4s %s -- tripped %s"
                    % (want, label,
                       ", ".join(sorted(tripped)) or "nothing"))
                ok = False

        rep = collect(None)
        res = run_checks(rep, None)
        if res.failed() == ["R01"] and "never started" in headline(rep):
            print("  ok    R01  a missing run directory is reported as one")
        else:
            bad("R01  failed %s, headline %r"
                % (", ".join(res.failed()), headline(rep)))
            ok = False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("\n  %s" % ("selftest passed" if ok else "SELFTEST FAILED"))
    return 0 if ok else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--annotate", action="store_true",
                    help="emit a ::error:: workflow command")
    ap.add_argument("--summary", default=os.environ.get(
        "GITHUB_STEP_SUMMARY"),
        help="file to append the markdown summary to")
    ap.add_argument("--strict", action="store_true",
                    help="exit non-zero if a check on the report fails")
    a = ap.parse_args()
    if a.selftest:
        return selftest()

    run_dir = find_run_dir(a.run_dir, os.path.abspath(a.root))
    rep = collect(run_dir)
    res = run_checks(rep, run_dir)

    print(headline(rep))
    for line in body_lines(rep):
        print(line)

    if a.annotate:
        print(render_annotation(rep))
    if a.summary:
        try:
            with io.open(a.summary, "a", encoding="utf-8",
                         newline="\n") as fh:
                fh.write(render_summary(rep))
                fh.write("\n")
        except OSError as exc:
            print("could not write the summary: %s" % exc)

    bad = res.failed()
    if bad:
        print("\nreport checks failed: %s" % ", ".join(bad))
        for r in res.rows:
            if not r["pass"]:
                print("  %s %s -- %s" % (r["id"], r["name"], r["detail"]))
    return 1 if (bad and a.strict) else 0


if __name__ == "__main__":
    sys.exit(main())
