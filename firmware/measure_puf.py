# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Acquisition firmware for the three-arm RO-PUF on the TT demo board.

MicroPython, TT SDK v3. Set CHIP_ID to SWEEP_ROUNDS at the top for each
run (firmware/README.md says what each one is), then
mpremote run measure_puf.py > chip01_room_1v8.csv"""

import json
import sys
import time
import random

from ttboard.boot.demoboard_detect import DemoboardDetect
from ttboard.demoboard import DemoBoard

CHIP_ID    = "chip01"
CONDITION  = "room_1v8"
SHUTTLE    = "ttsky26d"
BOARD_REV  = "unknown"
SITE       = "unknown"
CLK_HZ     = 50_000_000
MEAS_CLK_HZ = 0
MEAS_VDD_V  = 0.0
TEMP_METHOD = "none"
MEAS_TEMP_C = None
NOTES       = ""
ROUNDS      = 60
TIMEOUT_MS  = 200
CLK_SWEEP_HZ = ()
SWEEP_ROUNDS = 10

SCRIPT_VERSION = "measure_puf/7"
WIN_SEL = 2
WINDOW = 2048
SAT_WARN = 65000
N_ARM = 3
N_IDX = 16
PROTOCOL_VERSION = 2
BUILD_ID = 0x1A
PROJECT = "tt_um_nikodemetrashvili20_ro_puf"
_SLOWEST_HZ = min((CLK_HZ,) + tuple(CLK_SWEEP_HZ))
SETTLE_US = max(20, (16 * 1_000_000 + _SLOWEST_HZ - 1) // _SLOWEST_HZ)
FASTEST_SIM_HZ = 911_100_000
WRAP_SPEED_MARGIN = 1.5


class Stop(Exception):
    """A reason to end the run."""


PROBED = None
if getattr(DemoBoard, "_DemoBoardSingleton_Instance", None) is None:
    PROBED = bool(DemoboardDetect.probe())
tt = DemoBoard.get()


def _ui(start, arm, idx, byte_sel):
    return ((start & 1) | ((arm & 1) << 1) | ((idx & 0xF) << 2)
            | ((byte_sel & 1) << 6) | (((arm >> 1) & 1) << 7))


def _uio(rd_ver=False):
    return ((WIN_SEL & 3) << 1) | ((1 if rd_ver else 0) << 3)


def _bits(mask):
    return " ".join(str(b) for b in range(8) if mask >> b & 1) or "none"


def _wait():
    time.sleep_us(SETTLE_US)


def _rp2_temp():
    if sys.platform != "rp2":
        return None
    try:
        import machine
        volts = machine.ADC(machine.ADC.CORE_TEMP).read_u16() * 3.3 / 65535
    except Exception:
        return None
    return 27 - (volts - 0.706) / 0.001721


def _sys_clock():
    if sys.platform != "rp2":
        return None
    try:
        import machine
        return machine.freq()
    except Exception:
        return None


def _wrap_ceiling_ok(hz):
    return 65536.0 * hz / WINDOW >= WRAP_SPEED_MARGIN * FASTEST_SIM_HZ


def _set_ui(v):
    tt.ui_in.value = v
    got = int(tt.ui_in.value)
    if got != v:
        raise Stop("wrote ui_in 0x%02x, read back 0x%02x; bit(s) %s will"
                   " not drive. A DIP switch is on, or something else holds"
                   " the pin. Turn the DIP switches off and run again"
                   % (v, got, _bits(v ^ got)))


def check_ui_in():
    for v in (0x00, 0xFF, 0x55, 0xAA, 0x00):
        _set_ui(v)
        time.sleep_ms(1)


def read_version():
    tt.uio_in.value = _uio(rd_ver=True)
    _set_ui(_ui(0, 0, 0, 0))
    time.sleep_ms(1)
    proto = int(tt.uo_out.value)
    _set_ui(_ui(0, 0, 0, 1))
    time.sleep_ms(1)
    build = int(tt.uo_out.value)
    _set_ui(_ui(0, 0, 0, 0))
    tt.uio_in.value = _uio()
    time.sleep_ms(1)
    return proto, build


def _run(arm, idx):
    base = _ui(0, arm, idx, 0)
    _set_ui(base)
    _wait()
    _set_ui(base | 1)
    _wait()
    _set_ui(base)
    t0 = time.ticks_ms()
    while not tt.uio_out[0]:
        if time.ticks_diff(time.ticks_ms(), t0) > TIMEOUT_MS:
            return -1
    lo = int(tt.uo_out.value)
    _set_ui(_ui(0, arm, idx, 1))
    _wait()
    hi = int(tt.uo_out.value)
    _set_ui(base)
    return (hi << 8) | lo


def measure_one(arm, idx):
    tt.uio_in.value = _uio()
    first = _run(arm, idx)
    second = _run(arm, idx)
    return second, first, int(tt.uio_out[4])


def _shuffled(pairs, _rand):
    out = list(pairs)
    for i in range(len(out) - 1, 0, -1):
        j = _rand.randint(0, i)
        out[i], out[j] = out[j], out[i]
    return out


def _run_id(seed):
    return "%s-%08x-%08x" % (CHIP_ID, seed & 0xFFFFFFFF, time.ticks_ms() & 0xFFFFFFFF)


def _emit_metadata(run_id, seed, clk_sdk):
    meta = {
        "run_id": run_id, "script_version": SCRIPT_VERSION,
        "chip_id": CHIP_ID, "condition": CONDITION, "shuttle": SHUTTLE,
        "board_rev": BOARD_REV, "site": SITE,
        "board_detected": DemoboardDetect.PCB_str(), "board_probed": PROBED,
        "sdk_version": getattr(tt, "version", "unknown"),
        "clk_hz_requested": CLK_HZ, "clk_hz_sdk": clk_sdk,
        "clk_hz_measured": MEAS_CLK_HZ,
        "window": WINDOW, "win_sel": WIN_SEL, "arms": N_ARM,
        "rounds": ROUNDS, "counter_bits": 16,
        "vdd_v_measured": MEAS_VDD_V, "temp_method": TEMP_METHOD,
        "temp_c_measured": MEAS_TEMP_C, "seed": seed,
        "t_start_ms": time.ticks_ms(), "notes": NOTES,
        "protocol_version": PROTOCOL_VERSION, "build_id": BUILD_ID,
        "starts_per_sample": 2, "count_is": "second start",
        "settle_us": SETTLE_US, "clk_sweep_hz": list(CLK_SWEEP_HZ),
        "sweep_rounds": SWEEP_ROUNDS if CLK_SWEEP_HZ else 0,
        "rp2_sys_hz": _sys_clock(),
        "t_rp_c_is": "board RP2 die" if sys.platform == "rp2" else None,
    }
    print("# META " + json.dumps(meta))
    print("# chip_id=%s condition=%s clk_req=%d clk_meas=%d vdd_meas=%s temp=%s"
          % (CHIP_ID, CONDITION, CLK_HZ, MEAS_CLK_HZ, MEAS_VDD_V, MEAS_TEMP_C))
    if PROBED is False:
        print("# WARNING: the SDK's probe was not conclusive; it is assuming"
              " a %s board" % DemoboardDetect.PCB_str())
    if clk_sdk is not None and clk_sdk != CLK_HZ:
        print("# WARNING: asked for a %d Hz clock and the SDK says it made %s"
              " Hz; every count scales with it" % (CLK_HZ, clk_sdk))
    if MEAS_CLK_HZ == 0:
        print("# WARNING: reference clock not measured; absolute-frequency"
              " comparisons across boards are not valid for this run")
    if MEAS_VDD_V == 0.0:
        print("# WARNING: supply not measured; '%s' is a nominal label only"
              % CONDITION)
    for hz in (CLK_HZ,) + tuple(CLK_SWEEP_HZ):
        if not _wrap_ceiling_ok(hz):
            print("# WARNING: at %d Hz and the %d window the counter can"
                  " report %.0f MHz before it wraps, under %.1f times the"
                  " fastest simulated ring; the overflow flag will say if"
                  " one does" % (hz, WINDOW, 65536.0 * hz / WINDOW / 1e6,
                                 WRAP_SPEED_MARGIN))
    sys_hz = meta["rp2_sys_hz"]
    if sys_hz and clk_sdk and sys_hz % clk_sdk:
        print("# WARNING: the board's RP2 runs at %d Hz, which the %d Hz"
              " project clock does not divide; each window can be a system"
              " clock period long or short" % (sys_hz, clk_sdk))
    return meta


def run():
    proj = getattr(tt.shuttle, PROJECT, None)
    if proj is None:
        raise Stop("expected project %s not on this shuttle" % PROJECT)

    seed = time.ticks_us()
    random.seed(seed)
    run_id = _run_id(seed)

    if proj.enable() is False:
        raise Stop("the SDK would not enable %s, see its log above" % PROJECT)
    tt.uio_oe_pico.value = 0b1100_1110
    tt.clock_project_PWM(CLK_HZ)
    clk_sdk = getattr(tt, "auto_clocking_freq", None)
    tt.reset_project(True)
    time.sleep_ms(10)

    try:
        check_ui_in()
        tt.reset_project(False)
        time.sleep_ms(10)
        proto, build = read_version()
        if (proto, build) != (PROTOCOL_VERSION, BUILD_ID):
            raise Stop("version bytes read %d and 0x%02x, expected %d and"
                       " 0x%02x" % (proto, build, PROTOCOL_VERSION, BUILD_ID))
    except BaseException:
        tt.reset_project(True)
        tt.clock_project_stop()
        raise

    _emit_metadata(run_id, seed, clk_sdk)
    print("run_id,chip_id,condition,round,order,arm,idx,count,overflow,"
          "count_first,t_ms,clk_hz,t_rp_c")

    pairs = [(a, i) for a in range(N_ARM) for i in range(N_IDX)]
    tally = {"timeouts": 0, "saturated": 0, "wrapped": 0, "zeros": 0}
    diffs = {-1: 0, 0: 0, 1: 0, "other": 0}

    def rounds(first, n, clk_row):
        for r in range(first, first + n):
            t_rp = _rp2_temp()
            t_col = "" if t_rp is None else "%.1f" % t_rp
            rows = []
            for order, (arm, idx) in enumerate(_shuffled(pairs, random)):
                c, c1, ovf = measure_one(arm, idx)
                rows.append((order, arm, idx, c, ovf, c1, time.ticks_ms()))
                if c >= 0 and c1 >= 0 and not ovf:
                    d = c1 - c
                    diffs[d if d in (-1, 0, 1) else "other"] += 1
                if c < 0:
                    tally["timeouts"] += 1
                elif ovf:
                    tally["wrapped"] += 1
                elif c >= SAT_WARN:
                    tally["saturated"] += 1
                elif c == 0:
                    tally["zeros"] += 1
            for order, arm, idx, c, ovf, c1, t_ms in rows:
                print("%s,%s,%s,%d,%d,%d,%d,%d,%d,%d,%d,%d,%s"
                      % (run_id, CHIP_ID, CONDITION, r, order, arm, idx, c,
                         ovf, c1, t_ms, clk_row, t_col))

    try:
        rounds(0, ROUNDS, clk_sdk or CLK_HZ)
        first = ROUNDS
        for hz in CLK_SWEEP_HZ:
            tt.reset_project(True)
            tt.clock_project_PWM(hz)
            made = getattr(tt, "auto_clocking_freq", None) or hz
            time.sleep_ms(10)
            tt.reset_project(False)
            time.sleep_ms(10)
            if made != hz:
                print("# WARNING: sweep asked for %d Hz and the SDK says it"
                      " made %d Hz; its rows carry %d" % (hz, made, made))
            rounds(first, SWEEP_ROUNDS, made)
            first += SWEEP_ROUNDS
            print("# sweep clk=%d rounds=%d" % (made, SWEEP_ROUNDS))
        timeouts, wrapped = tally["timeouts"], tally["wrapped"]
        saturated, zeros = tally["saturated"], tally["zeros"]
        swept = (" sweep_rounds=%d" % (first - ROUNDS)) if CLK_SWEEP_HZ else ""
        print("# done rounds=%d%s timeouts=%d wrapped=%d near_saturation=%d"
              " zero_counts=%d"
              % (ROUNDS, swept, timeouts, wrapped, saturated, zeros))
        print("# first minus second start: -1 in %d, 0 in %d, +1 in %d,"
              " other in %d" % (diffs[-1], diffs[0], diffs[1], diffs["other"]))
        if wrapped:
            print("# WARNING: %d samples set the overflow flag; drop WIN_SEL"
                  " to 1 and rerun. A wrapped count is not a slow ring."
                  % wrapped)
        if saturated:
            print("# WARNING: %d samples near the 16-bit ceiling without the"
                  " overflow flag; shorten the window before the next die"
                  % saturated)
        if zeros:
            print("# WARNING: %d zero counts; check start/enable and the"
                  " selected oscillator" % zeros)
    finally:
        tt.reset_project(True)
        tt.clock_project_stop()


try:
    run()
except Stop as e:
    print("# ERROR: %s" % e)
