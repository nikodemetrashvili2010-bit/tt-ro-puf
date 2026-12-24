# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Reads the two ring oscillator PUFs of a TT07 chip. Pasted into the REPL of
a demo board, SDK 2.x. The order of a read is the one TT07_PREDICTIONS.json
asks for. The calls are not in here, score_tt07.py has them.

uio is never driven. At tinytapeout.fpgas.online the Raspberry Pi's HAT joins
uio[1..3] to ui_in[1..3]."""

import gc
import json
import random
import time

import machine
from ttboard.mode import RPMode

CHIP_ID = "tt07lab"
SITE = "tinytapeout.fpgas.online"
NOTES = ""
CLK_HZ = 10000000           # what the design's info.yaml asks for
RUN_MS = 30                 # 300000 clocks, the rule asks for 200000
ROUNDS = 4                  # all 256 challenges, random order
MORE = 4096                 # reads left for what the rounds missed

VERSION = "read_tt07/1"
RACE = ("tt_um_litneet64_ro_puf", 142)
COUNT = ("tt_um_PUF", 899)
IDLE = ("tt_um_factory_test", 1)


class Stop(Exception):
    pass


tt = globals().get("tt")
pwm = None
line = []                   # reads not printed yet
lines = 0
last = None                 # uo_out after the last read
seen = (bytearray(256), bytearray(256))     # by the value before, per pin
turns = ([None] * 8, [None] * 8)            # challenge that last made it so
order = bytearray(range(256))
low = bytearray(256)        # tt_um_PUF, rst_n low and high
high = bytearray(256)


def check(s):
    n = 0
    for i, c in enumerate(s):
        n = (n + (i + 1) * ord(c)) & 0xFFFF
    return n


def say(kind, body):
    print("%s %s %04x" % (kind, body, check(kind + body)))


def clock_pin():
    return tt.pins.rp_projclk.raw_pin


def clock_stop():
    global pwm
    if pwm is not None:
        pwm.deinit()
        pwm = None
    clock_pin().init(machine.Pin.OUT, value=0)


def clock_start():
    global pwm
    pwm = machine.PWM(clock_pin())
    pwm.freq(CLK_HZ)
    pwm.duty_u16(32768)
    return pwm.freq()


def set_ui(v):
    tt.ui_in.value = v
    got = int(tt.ui_in.value)
    if got != v:
        raise Stop("wrote ui_in %02x, it reads %02x. Something else drives it"
                   % (v, got))


def select(project):
    """The mux only. No clock, reset or ui_in from the SDK's config."""
    name, address = project
    d = tt.shuttle.get(name)
    if d.count != address:
        raise Stop("%s is at %d, not %d" % (name, d.count, address))
    keep = tt.apply_configs
    tt.apply_configs = False
    try:
        if not d.enable():
            raise Stop("the SDK would not enable " + name)
    finally:
        tt.apply_configs = keep


def take(c):
    """One read, in the order the rule gives."""
    global last, lines
    set_ui(c)
    tt.rst_n(0)
    time.sleep_ms(1)
    clock_stop()
    before = int(tt.uo_out.value)
    tt.rst_n(1)
    time.sleep_ms(1)
    clock_start()
    time.sleep_ms(RUN_MS)
    after = int(tt.uo_out.value)

    if before != last:
        flush()
        say("B", "%02x" % before)
    line.append("%02x%02x" % (c, after))
    if len(line) == 16:
        flush()
    seen[1][c] |= before
    seen[0][c] |= before ^ 0xFF
    for p in range(8):
        if (before ^ after) >> p & 1:
            turns[after >> p & 1][p] = c
    last = after


def flush():
    global lines
    if line:
        say("R", "%03d %s" % (lines, "".join(line)))
        lines += 1
        del line[:]


def shuffle():
    for i in range(255, 0, -1):
        j = random.randint(0, i)
        order[i], order[j] = order[j], order[i]


def missing():
    return sum(1 for v in (0, 1) for c in range(256) for p in range(8)
               if not seen[v][c] >> p & 1)


def catch_up():
    """Sets a pin with a challenge that is known to, then reads the one that
    was never seen with that value before it."""
    left = MORE
    shuffle()
    for c in order:
        for v in (0, 1):
            for p in range(8):
                for _ in range(8):
                    if seen[v][c] >> p & 1 or turns[v][p] is None:
                        break
                    if left < 2:
                        return
                    if last >> p & 1 != v:
                        take(turns[v][p])
                        left -= 1
                    if last >> p & 1 == v:
                        take(c)
                        left -= 1


def read_race():
    select(RACE)
    clock_start()
    time.sleep_ms(1)
    for _ in range(ROUNDS):
        gc.collect()
        shuffle()
        for c in order:
            take(c)
    flush()
    print("# %d not seen after the rounds" % missing())
    catch_up()
    flush()
    print("# %d not seen at the end" % missing())


def read_count():
    """uo_out for every ui_in, with rst_n low and then high."""
    clock_stop()
    select(COUNT)
    for c in range(256):
        set_ui(c)
        tt.rst_n(0)
        time.sleep_ms(1)
        low[c] = int(tt.uo_out.value)
        tt.rst_n(1)
        time.sleep_ms(1)
        high[c] = int(tt.uo_out.value)
    tt.rst_n(0)
    for kind, got in (("L", low), ("H", high)):
        for i in range(0, 256, 32):
            say(kind, "%02x %s" % (i, "".join("%02x" % got[i + k]
                                              for k in range(32))))


def serial():
    try:
        return "".join("%02x" % b for b in machine.unique_id())
    except Exception:
        return "unknown"


def run():
    if tt is None or not hasattr(tt, "shuttle"):
        raise Stop("no SDK here. Reload the page and paste again")
    if tt.shuttle.run != "tt07":
        raise Stop("this board has %s on it, not tt07" % tt.shuttle.run)
    freq = machine.freq()
    try:
        # every project off first, the factory test may be driving uio
        tt.clock_project_stop()
        tt.shuttle.reset()
        tt.ui_in.value = 0
        tt.pins.dieOnInputControlSwitchHigh = False
        try:
            tt.mode = RPMode.ASIC_RP_CONTROL
        finally:
            tt.pins.dieOnInputControlSwitchHigh = True
        tt.reset_project(True)
        for v in (0x00, 0xFF, 0x55, 0xAA, 0x00):
            set_ui(v)
        machine.freq(12 * CLK_HZ)
        hz = clock_start()
        if hz * RUN_MS < 200000 * 1000:
            raise Stop("only %d clocks a read" % (hz * RUN_MS // 1000))
        seed = time.ticks_us()
        random.seed(seed)
        print("# META " + json.dumps({
            "script": VERSION, "chip_id": CHIP_ID, "site": SITE,
            "board": serial(), "sdk": str(getattr(tt, "version", "unknown")),
            "shuttle": tt.shuttle.run, "clk_hz": hz, "run_ms": RUN_MS,
            "rounds": ROUNDS, "more": MORE, "seed": seed, "notes": NOTES}))
        read_count()
        read_race()
        print("# done, %d lines of reads" % lines)
    finally:
        # how the lab leaves a chip board: factory test, ui_in low, no clock
        tt.reset_project(True)
        clock_stop()
        tt.shuttle.reset()
        tt.ui_in.value = 0
        machine.freq(freq)
        select(IDLE)
        tt.reset_project(False)
        clock_pin().init(machine.Pin.IN)


try:
    run()
except Stop as e:
    print("# ERROR: %s" % e)
