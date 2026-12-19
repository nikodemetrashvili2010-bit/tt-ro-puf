# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0

"""measure_puf.py against a fake demo board."""

import builtins
import contextlib
import io
import os
import random
import re
import tempfile
import types
import unittest
from pathlib import Path

import analyze_counts

HERE = Path(__file__).resolve().parent
SOURCE = (HERE / "measure_puf.py").read_text(encoding="utf-8")
PROJECT = "tt_um_nikodemetrashvili20_ro_puf"


def clean_count(slot):
    return 20000 + 37 * slot


class Port:
    def __init__(self, board, name):
        self._board, self._name, self._value = board, name, 0

    @property
    def value(self):
        return self._board.read(self._name)

    @value.setter
    def value(self, v):
        self._value = int(v)
        self._board.wrote(self._name, int(v))

    def __getitem__(self, bit):
        return (self.value >> bit) & 1


class FakeBoard:
    version = "3.1.1"

    def __init__(self, hazard=(), version=(2, 0x1A), die_after=None,
                 stuck_high=0, enable_ok=True, made_hz=None, ring_hz=None,
                 lock_ppm=0.0):
        self.log = []
        self.hazard = set(hazard)
        self.chip_version = version
        self.die_after = die_after
        self.enable_ok = enable_ok
        self.made_hz = made_hz
        self.asked_hz = 0
        self.ring_hz = ring_hz
        self.lock_ppm = lock_ppm
        self.rng = random.Random(20261027)
        self.stuck_high = int(stuck_high)
        self.in_reset = False
        self.starts = 0
        for n in ("ui_in", "uio_in", "uo_out", "uio_out", "uio_oe_pico"):
            setattr(self, n, Port(self, n))
        self.shuttle = types.SimpleNamespace(
            **{PROJECT: types.SimpleNamespace(enable=self.enable)})
        self.reset_chip()

    def enable(self):
        print("ttboard.project_mux: Enable design %s" % PROJECT)
        self.log.append("enable")
        if not self.enable_ok:
            print("ttboard.project_mux: Danger level is 'HIGH'.")
            return False
        return True

    @property
    def auto_clocking_freq(self):
        return self.made_hz if self.made_hz is not None else self.asked_hz

    def reset_chip(self):
        self.active_sel, self.count, self.done, self.ovf = 0, 0, 0, 0
        self.last_ui = 0

    def reset_project(self, on):
        self.log.append("reset %s" % bool(on))
        self.in_reset = bool(on)
        if on:
            self.reset_chip()

    def clock_project_PWM(self, hz):
        self.asked_hz = hz
        self.log.append("clock %d" % hz)

    def clock_project_stop(self):
        self.log.append("clock stop")

    def ring_count(self, slot):
        if self.ring_hz is None:
            return clean_count(slot)
        clk = self.auto_clocking_freq
        f = self.ring_hz[slot]
        n = round(f / clk)
        if n and abs(f - n * clk) <= self.lock_ppm * 1e-6 * f:
            return n * 2048
        return int(f * 2048 / clk + self.rng.random())

    def wrote(self, name, v):
        if name != "ui_in":
            return
        v |= self.stuck_high
        rising = (v & 1) and not (self.last_ui & 1)
        self.last_ui = v
        if not rising or self.in_reset:
            return
        self.starts += 1
        if self.die_after is not None and self.starts > self.die_after:
            raise KeyboardInterrupt("operator stopped the run")
        slot = ((v >> 7) & 1) * 32 + ((v >> 1) & 1) * 16 + ((v >> 2) & 0xF)
        extra = 1 if (self.active_sel, slot) in self.hazard else 0
        self.active_sel = slot
        c = (self.ring_count(slot) + extra) if slot < 48 else 0
        self.ovf |= c >= 65536
        self.count, self.done = c & 0xFFFF, 1

    def read(self, name):
        if name == "uo_out":
            rd_ver = (self.uio_in._value >> 3) & 1
            high = (self.ui_in._value >> 6) & 1
            if rd_ver:
                return self.chip_version[high]
            return (self.count >> 8) & 0xFF if high else self.count & 0xFF
        if name == "uio_out":
            return self.done | (self.ovf << 4)
        if name == "ui_in":
            return self.ui_in._value | self.stuck_high
        return getattr(self, name)._value


class FakeDetect:
    def __init__(self, sure=True):
        self.sure, self.probes = sure, 0

    def probe(self):
        self.probes += 1
        return self.sure

    def PCB_str(self):
        return "TTDBv3"


class FakeMachine:
    def __init__(self, raw, sys_hz, core_temp=8):
        self.raw, self.sys_hz, self.channels = list(raw), sys_hz, []
        machine = self

        class ADC:
            def __init__(self, channel):
                machine.channels.append(channel)
                self.value = machine.raw[(len(machine.channels) - 1)
                                         % len(machine.raw)]

            def read_u16(self):
                return self.value
        if core_temp is not None:
            ADC.CORE_TEMP = core_temp
        self.ADC = ADC

    def freq(self):
        return self.sys_hz


def run_firmware(board, detect=None, already_set_up=False, config=None,
                 platform=None, machine=None, sleeps=None):
    detect = detect or FakeDetect()
    source = SOURCE
    for name, value in (config or {}).items():
        source, n = re.subn(r"(?m)^%s\s*=.*$" % name,
                            lambda m: "%s = %s" % (name, value), source)
        assert n == 1, name
    clock = {"us": 0}
    slept = sleeps if sleeps is not None else []

    def ticks_ms():
        clock["us"] += 1000
        return clock["us"] // 1000

    def sleep_ms(ms):
        slept.append(("ms", ms))
        clock["us"] += 1000 * ms

    def sleep_us(us):
        slept.append(("us", us))
        clock["us"] += us
    fake_time = types.SimpleNamespace(
        sleep_ms=sleep_ms, sleep_us=sleep_us,
        ticks_ms=ticks_ms, ticks_us=lambda: 123456,
        ticks_diff=lambda a, b: a - b)
    demoboard = types.SimpleNamespace(
        DemoBoard=types.SimpleNamespace(
            get=lambda: board,
            _DemoBoardSingleton_Instance=board if already_set_up else None))
    detect_module = types.SimpleNamespace(DemoboardDetect=detect)
    real_import = builtins.__import__

    def fake_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "time":
            return fake_time
        if name == "ttboard.demoboard":
            return demoboard
        if name == "ttboard.boot.demoboard_detect":
            return detect_module
        if name == "sys" and platform is not None:
            return types.SimpleNamespace(platform=platform)
        if name == "machine" and machine is not None:
            return machine
        return real_import(name, globals, locals, fromlist, level)
    env = {"__name__": "measure_puf_under_test",
           "__builtins__": dict(vars(builtins), __import__=fake_import)}
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(compile(source, str(HERE / "measure_puf.py"), "exec"), env)
    return out.getvalue()


def table(text):
    lines = text.splitlines()
    body = lines[next(i for i, l in enumerate(lines)
                      if l.startswith("run_id,")):]
    rows = [l.split(",") for l in body if l and not l.startswith("#")]
    return rows[0], rows[1:]


def ring_frequencies():
    hz = [470e6 + 1.6e6 * ((29 * k) % 48) for k in range(48)]
    hz[21] = 550e6 * (1 + 120e-6)
    return hz


class MeasurePufTests(unittest.TestCase):
    def test_a_run_records_both_starts_and_loads_in_the_analyzer(self):
        hazard = {(a, b) for a in range(48) for b in (40, 41, 42, 43)
                  if a // 4 != 10}
        board = FakeBoard(hazard=hazard)
        text = run_firmware(board)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("ttboard.project_mux: "))
        body = lines[next(i for i, l in enumerate(lines)
                          if l.startswith("run_id,")):]
        rows = [l.split(",") for l in body if l and not l.startswith("#")]
        header, rows = rows[0], rows[1:]
        col = {k: i for i, k in enumerate(header)}
        self.assertEqual(len(rows), 60 * 48)
        self.assertIn("count_first", col)
        prev = 0
        for r in rows:
            slot = 16 * int(r[col["arm"]]) + int(r[col["idx"]])
            self.assertEqual(int(r[col["count"]]), clean_count(slot))
            self.assertEqual(int(r[col["count_first"]]),
                             clean_count(slot) + ((prev, slot) in hazard))
            prev = slot
        self.assertIn('"protocol_version": 2', text)
        self.assertIn('"build_id": 26', text)
        self.assertEqual(board.starts, 2 * 60 * 48)
        self.assertEqual(board.log[-2:], ["reset True", "clock stop"])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "run.csv")
            Path(p).write_text(text, encoding="utf-8")
            g = analyze_counts.load_files([p])[("chip01", "room_1v8")]
            for arm in (0, 1, 2):
                self.assertEqual(len(analyze_counts.osc_means(g, arm)), 16)
            self.assertEqual(len(g["first_start"]), 60 * 48 - 1)

    def test_wrong_version_bytes_stop_before_any_count(self):
        board = FakeBoard(version=(0, 0))
        text = run_firmware(board)
        self.assertIn("# ERROR: version bytes read 0 and 0x00", text)
        self.assertNotIn("# META", text)
        self.assertEqual(board.starts, 0)
        self.assertEqual(board.log[-2:], ["reset True", "clock stop"])

    def test_an_interrupted_run_resets_before_the_clock_stops(self):
        board = FakeBoard(die_after=100)
        with self.assertRaises(KeyboardInterrupt):
            run_firmware(board)
        self.assertEqual(board.log[-2:], ["reset True", "clock stop"])

    def test_a_missing_project_stops_everything(self):
        board = FakeBoard()
        board.shuttle = types.SimpleNamespace()
        text = run_firmware(board)
        self.assertIn("# ERROR: expected project %s not on this shuttle"
                      % PROJECT, text)
        self.assertEqual(board.starts, 0)
        self.assertEqual(board.log, [])

    def test_a_dip_switch_left_on_stops_before_measuring(self):
        board = FakeBoard(stuck_high=0b0000_1000)
        text = run_firmware(board)
        self.assertIn("# ERROR: wrote ui_in 0x00, read back 0x08", text)
        self.assertIn("bit(s) 3 will not drive", text)
        self.assertEqual(board.starts, 0)
        self.assertEqual(board.log[-2:], ["reset True", "clock stop"])

    def test_the_pin_check_passes_a_board_that_drives_every_pin(self):
        board = FakeBoard()
        text = run_firmware(board)
        self.assertEqual(board.starts, 2 * 60 * 48)
        self.assertIn("# done rounds=60", text)
        self.assertNotIn("# ERROR", text)

    def test_a_refused_enable_stops_before_the_board_drives_anything(self):
        board = FakeBoard(enable_ok=False)
        text = run_firmware(board)
        self.assertIn("# ERROR: the SDK would not enable %s" % PROJECT, text)
        self.assertEqual(board.log, ["enable"])
        self.assertEqual(board.uio_oe_pico._value, 0)
        self.assertEqual(board.starts, 0)

    def test_the_board_is_probed_only_when_nothing_has_set_it_up(self):
        detect = FakeDetect()
        text = run_firmware(FakeBoard(), detect)
        self.assertEqual(detect.probes, 1)
        self.assertIn('"board_probed": true', text)
        self.assertIn('"board_detected": "TTDBv3"', text)
        self.assertIn('"sdk_version": "3.1.1"', text)
        detect = FakeDetect()
        text = run_firmware(FakeBoard(), detect, already_set_up=True)
        self.assertEqual(detect.probes, 0)
        self.assertIn('"board_probed": null', text)
        self.assertNotIn("probe was not conclusive", text)

    def test_an_unsure_probe_is_written_down_and_the_run_goes_on(self):
        text = run_firmware(FakeBoard(), FakeDetect(sure=False))
        self.assertIn('"board_probed": false', text)
        self.assertIn("# WARNING: the SDK's probe was not conclusive; it is"
                      " assuming a TTDBv3 board", text)
        self.assertIn("# done rounds=60", text)

    def test_the_clock_the_sdk_made_goes_in_the_header(self):
        text = run_firmware(FakeBoard())
        self.assertIn('"clk_hz_sdk": 50000000', text)
        self.assertNotIn("the SDK says it made", text)
        text = run_firmware(FakeBoard(made_hz=49_999_744))
        self.assertIn('"clk_hz_sdk": 49999744', text)
        self.assertIn("# WARNING: asked for a 50000000 Hz clock and the SDK"
                      " says it made 49999744 Hz", text)

    def test_uio_6_and_7_are_driven_low(self):
        board = FakeBoard()
        writes = []
        board.wrote = (lambda name, v, _orig=board.wrote:
                       (writes.append(v) if name == "uio_in" else None,
                        _orig(name, v)))
        run_firmware(board)
        self.assertEqual(board.uio_oe_pico._value, 0b1100_1110)
        self.assertTrue(writes)
        self.assertEqual([v for v in writes if v & 0b1100_0000], [])


class Version7Tests(unittest.TestCase):
    def test_a_start_waits_microseconds_not_milliseconds(self):
        sleeps = []
        board = FakeBoard()
        text = run_firmware(board, sleeps=sleeps)
        self.assertEqual([n for k, n in sleeps if k == "ms"],
                         [10, 1, 1, 1, 1, 1, 10, 1, 1, 1])
        self.assertEqual([n for k, n in sleeps if k == "us"],
                         [20] * (3 * board.starts))
        self.assertEqual(board.starts, 2 * 60 * 48)
        self.assertIn('"settle_us": 20', text)

    def test_rows_carry_their_clock_and_no_temperature_off_an_rp2(self):
        text = run_firmware(FakeBoard())
        header, rows = table(text)
        self.assertEqual(header[-3:], ["t_ms", "clk_hz", "t_rp_c"])
        self.assertEqual({r[-2] for r in rows}, {"50000000"})
        self.assertEqual({r[-1] for r in rows}, {""})
        self.assertIn('"t_rp_c_is": null', text)
        self.assertIn('"rp2_sys_hz": null', text)
        self.assertIn('"clk_sweep_hz": []', text)
        self.assertIn("# done rounds=60 timeouts=0", text)

    def test_on_an_rp2_each_round_carries_the_die_temperature(self):
        machine = FakeMachine(raw=[14020, 13800], sys_hz=100_000_000)
        text = run_firmware(FakeBoard(), platform="rp2", machine=machine)
        header, rows = table(text)
        temps = [r[header.index("t_rp_c")] for r in rows]
        self.assertEqual(temps[:96], ["27.0"] * 48 + ["33.5"] * 48)
        self.assertEqual(machine.channels, [8] * 60)
        self.assertIn('"rp2_sys_hz": 100000000', text)
        self.assertIn('"t_rp_c_is": "board RP2 die"', text)
        self.assertNotIn("does not divide", text)

    def test_without_core_temp_no_adc_is_touched(self):
        machine = FakeMachine([14020], 100_000_000, core_temp=None)
        text = run_firmware(FakeBoard(), platform="rp2", machine=machine)
        header, rows = table(text)
        self.assertEqual({r[header.index("t_rp_c")] for r in rows}, {""})
        self.assertEqual(machine.channels, [])

    def test_a_system_clock_the_project_clock_does_not_divide_is_warned(self):
        text = run_firmware(FakeBoard(), platform="rp2",
                            machine=FakeMachine([14020], 125_000_000))
        self.assertIn("# WARNING: the board's RP2 runs at 125000000 Hz,"
                      " which the 50000000 Hz project clock does not divide",
                      text)
        text = run_firmware(FakeBoard(), platform="rp2",
                            machine=FakeMachine([14020], 150_000_000))
        self.assertNotIn("does not divide", text)

    def test_the_fixture_has_one_ring_in_lock_range(self):
        hz = ring_frequencies()
        near = sorted((k, clk) for k, f in enumerate(hz)
                      for clk in (48e6, 50e6, 52e6)
                      if abs(f - round(f / clk) * clk) <= 150e-6 * f)
        self.assertEqual(near, [(21, 50e6)])
        counts = [f * 2048 / 50e6 for f in hz]
        on_step = [k for k, c in enumerate(counts)
                   if abs(c - 512 * round(c / 512)) <= 2]
        self.assertEqual(on_step, [])

    def test_a_clock_sweep_finds_a_ring_pulled_onto_the_clock(self):
        board = FakeBoard(ring_hz=ring_frequencies(), lock_ppm=150)
        text = run_firmware(board, config={
            "CLK_SWEEP_HZ": "(48_000_000, 52_000_000)"})
        header, rows = table(text)
        self.assertEqual(len(rows), (60 + 2 * 10) * 48)
        clk = [r[header.index("clk_hz")] for r in rows][::48]
        self.assertEqual(clk, ["50000000"] * 60 + ["48000000"] * 10
                         + ["52000000"] * 10)
        self.assertIn("# sweep clk=48000000 rounds=10", text)
        self.assertIn("# done rounds=60 sweep_rounds=20 timeouts=0", text)
        self.assertIn('"clk_sweep_hz": [48000000, 52000000]', text)
        self.assertIn('"sweep_rounds": 10', text)
        for hz in (48_000_000, 52_000_000):
            i = board.log.index("clock %d" % hz)
            self.assertEqual(board.log[i - 1:i + 2],
                             ["reset True", "clock %d" % hz, "reset False"])
        self.assertEqual(board.log[-2:], ["reset True", "clock stop"])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "run.csv")
            Path(p).write_text(text, encoding="utf-8")
            g = analyze_counts.load_files([p])[("chip01", "room_1v8")]
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                analyze_counts.print_pulling({("chip01", "room_1v8"): g})
        self.assertEqual(len(g["by_round"]), 60)
        self.assertEqual(len(g["first_start"]), 60 * 48 - 1)
        self.assertEqual(analyze_counts.osc_means(g, 1)[5], 11 * 2048)
        self.assertEqual(sorted(next(iter(g["sweep"].values()))),
                         [48_000_000, 52_000_000])
        report = out.getvalue()
        self.assertIn("B05 reads 11 x 2048 (550.0 MHz), repeat SD 0.00",
                      report)
        self.assertEqual(report.count(" reads "), 1)
        flagged = re.findall(r"at (\d+) Hz: shift all rings share [+-]\d+ ppm,"
                             r" spread [\d.]+ ppm; off by more than \d+ ppm:"
                             r" (.*)", report)
        self.assertEqual([c for c, _ in flagged], ["48000000", "52000000"])
        for _, names in flagged:
            self.assertRegex(names, r"^B05 \+1[0-3]\d ppm$")

    def test_a_sweep_clock_too_slow_for_the_window_is_warned(self):
        text = run_firmware(FakeBoard(), config={
            "CLK_SWEEP_HZ": "(40_000_000,)", "ROUNDS": "2",
            "SWEEP_ROUNDS": "1"})
        self.assertIn("# WARNING: at 40000000 Hz and the 2048 window the"
                      " counter can report 1280 MHz before it wraps, under"
                      " 1.5 times the fastest simulated ring", text)
        self.assertNotIn("at 50000000 Hz and the", text)
        self.assertIn('"settle_us": 20', text)

    def test_a_sweep_clock_the_sdk_did_not_make_is_written_down(self):
        board = FakeBoard()
        board.clock_project_PWM = (
            lambda hz, _orig=board.clock_project_PWM:
            (_orig(hz), setattr(board, "made_hz",
                                hz if hz == 50_000_000 else hz + 3)))
        text = run_firmware(board, config={
            "CLK_SWEEP_HZ": "(48_000_000,)", "ROUNDS": "2",
            "SWEEP_ROUNDS": "1"})
        self.assertIn("# WARNING: sweep asked for 48000000 Hz and the SDK"
                      " says it made 48000003 Hz", text)
        header, rows = table(text)
        self.assertEqual(rows[-1][header.index("clk_hz")], "48000003")


if __name__ == "__main__":
    unittest.main()
