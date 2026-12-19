# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0

import os

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, FallingEdge, ReadOnly, RisingEdge, Timer


# the short window, this file takes 48 measurements
WINDOWS = (256, 512, 2048, 16384)
WIN_SEL = 0
WINDOW = WINDOWS[WIN_SEL]
CLK_NS = 20

def half_period_ps(arm, idx):
    if arm == 0:
        return 1500 + idx * 40
    if arm == 1:
        return 1580
    return 1400 + idx * 40


def model_count(arm, idx, window=WINDOW):
    return (window * CLK_NS * 1000) // (2 * half_period_ps(arm, idx))


# Arms A and C are zero-delay loops at gate level, so only Arm B runs there
GL = os.environ.get("GATES") == "yes"
ARMS = (1,) if GL else (0, 1, 2)
PROTOCOL_ARM = 1 if GL else 0

# two flops at 1 ns each, so look after 2 ns and before the next edge
ASYNC_SETTLE_NS = CLK_NS // 4


def budget_us(measurements):
    """Simulated-time ceiling for a test that takes this many measurements."""
    return round(measurements * (WINDOW + 64) * CLK_NS / 1000 * 2 + 20)


def budget_cycles_us(cycles):
    """budget_us for a run of some other length, in reference clocks."""
    return round((cycles + 64) * CLK_NS / 1000 * 2 + 20)


def uio_word(win_sel=WIN_SEL, rd_ver=False):
    """What the board drives in. Only uio[3:1] are read by the chip."""
    return ((win_sel & 3) << 1) | (int(bool(rd_ver)) << 3)


async def setup(dut):
    """Start the clock, then reset the design to a known state."""
    cocotb.start_soon(Clock(dut.clk, CLK_NS, unit="ns").start())
    dut.ena.value = 1
    dut.ui_in.value = 0
    dut.uio_in.value = uio_word()
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 8)
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 5)


def ui_word(arm, idx, *, start=False, high_byte=False):
    return (
        (int(bool(start)) << 0)
        | ((arm & 1) << 1)
        | ((idx & 0xF) << 2)
        | (int(bool(high_byte)) << 6)
        | (((arm >> 1) & 1) << 7)
    )


def rtl_handles(dut):
    """Return optional pre-synthesis observability points."""
    try:
        core = dut.user_project.u_puf.u_core
        return core.en_window, dut.user_project.armb_en
    except AttributeError:
        return None, None


def hard_macro_enable_handles(dut):
    """Return the preserved Arm-B macro enable pins when they are visible."""
    try:
        top = dut.user_project
        return [getattr(getattr(top, f"u_rob{idx}"), "en") for idx in range(16)]
    except AttributeError:
        return None


async def pulse_start(dut, arm, idx, hold_cycles=3):
    """Meet the async-input protocol, then create one external start edge."""
    base = ui_word(arm, idx)
    await FallingEdge(dut.clk)
    dut.ui_in.value = base
    await ClockCycles(dut.clk, 3)
    await FallingEdge(dut.clk)
    dut.ui_in.value = ui_word(arm, idx, start=True)
    en_window, _ = rtl_handles(dut)
    active_while_held = False
    for _ in range(hold_cycles):
        await RisingEdge(dut.clk)
        await ReadOnly()
        if en_window is not None and int(en_window.value) == 1:
            active_while_held = True
    await FallingEdge(dut.clk)
    dut.ui_in.value = base
    return active_while_held


async def wait_for_result(
    dut,
    arm,
    idx,
    *,
    mutate_to=None,
    check_window=True,
    require_rearm=False,
    rearm_low_already_seen=False,
):
    """Wait for a fresh done edge and audit the internal window when visible."""
    en_window, armb_en = rtl_handles(dut)
    saw_done_low = False
    high_cycles = 0
    bad_enable_samples = []
    bad_active_samples = []
    mutated = False
    saw_rearm_low = (
        not require_rearm or en_window is None or rearm_low_already_seen
    )
    new_window_started = not require_rearm or en_window is None
    macro_enables = hard_macro_enable_handles(dut)

    for elapsed in range(WINDOW + 64):
        await RisingEdge(dut.clk)
        await ReadOnly()

        status = int(dut.uio_out.value)
        done = status & 1
        if not done:
            saw_done_low = True

        window_high = False
        if en_window is not None:
            window_high = int(en_window.value) == 1

            if ((status >> 5) & 1) != int(window_high):
                bad_active_samples.append((elapsed, status, int(window_high)))
        else:
            window_high = ((status >> 5) & 1) == 1

        if en_window is not None:
            if require_rearm and not new_window_started:
                if not window_high:
                    saw_rearm_low = True
                elif saw_rearm_low:
                    new_window_started = True

            if window_high and new_window_started:
                high_cycles += 1

        if armb_en is not None and new_window_started:
            observed = int(armb_en.value)
            expected = (1 << idx) if (window_high and arm == 1) else 0
            if observed != expected:
                bad_enable_samples.append((elapsed, observed, expected))

        if macro_enables is not None and new_window_started:
            observed = sum(int(handle.value) << bit for bit, handle in enumerate(macro_enables))
            expected = (1 << idx) if (window_high and arm == 1) else 0
            if observed != expected:
                bad_enable_samples.append((elapsed, observed, expected))

        do_mutate = mutate_to is not None and not mutated and (
            high_cycles == 50 if en_window is not None else elapsed == 100
        )
        if do_mutate:
            await FallingEdge(dut.clk)
            dut.ui_in.value = ui_word(mutate_to[0], mutate_to[1])
            mutated = True

        if saw_done_low and done and new_window_started:
            break
    else:
        raise AssertionError(f"done timeout for arm={arm}, idx={idx}")

    assert not bad_enable_samples, (
        f"Arm-B enable was not one-hot/quiet for arm={arm}, idx={idx}: "
        f"{bad_enable_samples[:4]}"
    )
    assert not bad_active_samples, (
        f"uio[5] disagreed with the internal window for arm={arm}, idx={idx}: "
        f"{bad_active_samples[:4]}"
    )
    if en_window is not None and check_window:
        assert high_cycles == WINDOW, (
            f"measurement window was {high_cycles} cycles, expected {WINDOW}"
        )


async def read_count(dut, arm, idx):
    """Read the frozen snapshot through both synchronized byte selections."""
    await FallingEdge(dut.clk)
    dut.ui_in.value = ui_word(arm, idx, high_byte=False)
    await ClockCycles(dut.clk, 3)
    low = int(dut.uo_out.value)

    await FallingEdge(dut.clk)
    dut.ui_in.value = ui_word(arm, idx, high_byte=True)
    await ClockCycles(dut.clk, 3)
    high = int(dut.uo_out.value)

    # The snapshot and done must remain stable while software reads both bytes.
    assert int(dut.uio_out.value) & 1
    await FallingEdge(dut.clk)
    dut.ui_in.value = ui_word(arm, idx)
    return (high << 8) | low


async def measure(
    dut,
    arm,
    idx,
    *,
    hold_start_cycles=3,
    mutate_to=None,
    check_window=True,
    require_active_while_held=False,
):
    active_while_held = await pulse_start(dut, arm, idx, hold_start_cycles)
    en_window, _ = rtl_handles(dut)
    if require_active_while_held and en_window is not None:
        assert active_while_held, "measurement did not start while start stayed high"
    await wait_for_result(
        dut,
        arm,
        idx,
        mutate_to=mutate_to,
        check_window=check_window,
    )
    return await read_count(dut, arm, idx)


@cocotb.test(timeout_time=budget_us(0), timeout_unit="us")
async def test_power_on_defaults(dut):
    """After reset the outputs are quiet and the bidir bus drives three bits."""
    await setup(dut)
    assert int(dut.uio_oe.value) == 0x31
    assert int(dut.uio_out.value) == 0
    assert int(dut.uo_out.value) == 0


@cocotb.test(timeout_time=budget_us(len(ARMS) * 16), timeout_unit="us")
async def test_all_selectors_and_bytes(dut):
    """Every arm/index selection measures, and both result bytes read back."""
    await setup(dut)
    counts = {0: [], 1: [], 2: []}
    en_window, _ = rtl_handles(dut)

    for arm in ARMS:
        for idx in range(16):
            count = await measure(dut, arm, idx)
            counts[arm].append(count)
            dut._log.info("arm=%d idx=%d count=%d", arm, idx, count)
            assert 0 < count < 65536
            assert int(dut.uio_oe.value) == 0x31
            assert not (int(dut.uio_out.value) >> 4) & 1, "overflow on a safe window"

    if en_window is not None:
        for arm in ARMS:
            if arm == 1:
                continue
            # Arm A and Arm C models deliberately slow with IDX.
            assert all(a > b for a, b in zip(counts[arm], counts[arm][1:])), counts[arm]
            for idx, count in enumerate(counts[arm]):
                assert abs(count - model_count(arm, idx)) <= 2, (arm, idx, count)

        expected_b = model_count(1, 0)
        assert all(abs(count - expected_b) <= 2 for count in counts[1])

        if 0 in ARMS and 2 in ARMS:
            assert all(abs(a - c) > 2 for a, c in zip(counts[0], counts[2]))

    if 1 in ARMS:
        assert max(counts[1]) - min(counts[1]) <= 1, counts[1]


@cocotb.test(timeout_time=budget_us(2), timeout_unit="us")
async def test_held_start_is_one_run(dut):
    """Holding start high creates one measurement, not repeated restarts."""
    await setup(dut)
    baseline = await measure(dut, PROTOCOL_ARM, 5)
    held = await measure(
        dut,
        PROTOCOL_ARM,
        5,
        hold_start_cycles=8,
        check_window=False,
        require_active_while_held=True,
    )
    assert abs(held - baseline) <= 2


@cocotb.test(timeout_time=budget_us(2), timeout_unit="us")
async def test_selector_is_latched(dut):
    """Changing arm/index mid-run must not change the captured selection."""
    await setup(dut)
    baseline = await measure(dut, PROTOCOL_ARM, 2)
    latched = await measure(dut, PROTOCOL_ARM, 2, mutate_to=(1, 14))
    assert abs(latched - baseline) <= 2


@cocotb.test(timeout_time=budget_us(3), timeout_unit="us")
async def test_restart_during_measurement(dut):
    """A second start aborts the in-flight run and re-arms cleanly."""
    await setup(dut)
    baseline = await measure(dut, PROTOCOL_ARM, 15)
    await pulse_start(dut, PROTOCOL_ARM, 0)
    await ClockCycles(dut.clk, 100)
    await pulse_start(dut, PROTOCOL_ARM, 15)
    await wait_for_result(
        dut, PROTOCOL_ARM, 15, require_rearm=True, rearm_low_already_seen=True
    )
    restarted = await read_count(dut, PROTOCOL_ARM, 15)
    assert abs(restarted - baseline) <= 2


@cocotb.test(timeout_time=budget_us(2), timeout_unit="us")
async def test_reset_during_measurement(dut):
    """Reset mid-run clears done and the snapshot; the core still works after."""
    await setup(dut)
    await pulse_start(dut, 1, 0)
    await ClockCycles(dut.clk, 50)
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 4)
    assert int(dut.uio_out.value) == 0
    assert int(dut.uo_out.value) == 0
    dut.rst_n.value = 1
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 5)
    assert await measure(dut, 1, 0) > 0


@cocotb.test(timeout_time=budget_us(2), timeout_unit="us")
async def test_deselect_shutdown(dut):
    """Deselecting the project shuts the RO down asynchronously and recovers."""
    await setup(dut)
    en_window, _ = rtl_handles(dut)
    await pulse_start(dut, 1, 3)
    await ClockCycles(dut.clk, 20)
    if en_window is not None:
        assert int(en_window.value) == 1
    await FallingEdge(dut.clk)
    dut.ena.value = 0
    await Timer(ASYNC_SETTLE_NS, unit="ns")
    assert int(dut.uio_out.value) == 0
    assert int(dut.uo_out.value) == 0
    _, armb_en = rtl_handles(dut)
    if armb_en is not None:
        assert int(armb_en.value) == 0
    dut.ena.value = 1
    dut.ui_in.value = 0
    user_project = getattr(dut, "user_project", None)
    project_rst_n = (
        getattr(user_project, "project_rst_n", None)
        if user_project is not None
        else None
    )
    if project_rst_n is not None:
        assert int(project_rst_n.value) == 0
        await ClockCycles(dut.clk, 1)
        await Timer(ASYNC_SETTLE_NS, unit="ns")
        assert int(project_rst_n.value) == 0
        await ClockCycles(dut.clk, 1)
        await Timer(ASYNC_SETTLE_NS, unit="ns")
        assert int(project_rst_n.value) == 1
    await ClockCycles(dut.clk, 5)
    assert await measure(dut, PROTOCOL_ARM, 0) > 0


@cocotb.test(timeout_time=budget_cycles_us(256 + 512 + 2048),
             timeout_unit="us")
async def test_window_select_scales_the_count(dut):
    """uio[2:1] picks 512 and 2048, and the count scales with the window."""
    await setup(dut)
    short = await measure(dut, PROTOCOL_ARM, 4)
    for sel, ratio in ((1, 2), (2, 8)):
        await FallingEdge(dut.clk)
        dut.uio_in.value = uio_word(win_sel=sel)
        await ClockCycles(dut.clk, 3)
        await pulse_start(dut, PROTOCOL_ARM, 4)
        en_window, _ = rtl_handles(dut)
        saw_low = False
        for elapsed in range(WINDOWS[sel] + 64):
            await RisingEdge(dut.clk)
            await ReadOnly()
            done = int(dut.uio_out.value) & 1
            if not done:
                saw_low = True
            if saw_low and done:
                break
        else:
            raise AssertionError("done timeout on window select %d" % sel)
        assert elapsed >= WINDOWS[sel] - 4, (
            "window %d finished after %d clocks" % (WINDOWS[sel], elapsed))
        long_ = await read_count(dut, PROTOCOL_ARM, 4)
        dut._log.info("window %d count=%d against %d on 256",
                      WINDOWS[sel], long_, short)
        # One count of boundary at each end of the window, times the ratio.
        assert abs(long_ - ratio * short) <= 2 * ratio + 2, (
            sel, short, long_)
        assert not (int(dut.uio_out.value) >> 4) & 1, (
            "overflow on a safe window")
    await FallingEdge(dut.clk)
    dut.uio_in.value = uio_word()


@cocotb.test(timeout_time=budget_cycles_us(16384 + 256 + 64),
             timeout_unit="us")
async def test_overflow_window_sets_a_sticky_flag(dut):
    await setup(dut)
    await FallingEdge(dut.clk)
    dut.uio_in.value = uio_word(win_sel=3)
    await ClockCycles(dut.clk, 3)
    await pulse_start(dut, PROTOCOL_ARM, 0)
    saw_low = False
    for _ in range(WINDOWS[3] + 64):
        await RisingEdge(dut.clk)
        await ReadOnly()
        done = int(dut.uio_out.value) & 1
        if not done:
            saw_low = True
        if saw_low and done:
            break
    else:
        raise AssertionError("done timeout on the overflow window")
    assert (int(dut.uio_out.value) >> 4) & 1, "16384 cycles did not wrap"
    await FallingEdge(dut.clk)
    dut.uio_in.value = uio_word()
    await ClockCycles(dut.clk, 3)
    await measure(dut, PROTOCOL_ARM, 0)
    assert (int(dut.uio_out.value) >> 4) & 1, (
        "a safe window cleared a flag only reset may clear")
    await FallingEdge(dut.clk)
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 4)
    dut.rst_n.value = 1
    dut.ui_in.value = 0
    await ClockCycles(dut.clk, 5)
    await ReadOnly()
    assert not (int(dut.uio_out.value) >> 4) & 1, "reset did not clear it"


@cocotb.test(timeout_time=budget_us(1), timeout_unit="us")
async def test_version_bytes_read_back(dut):
    await setup(dut)
    count = await measure(dut, PROTOCOL_ARM, 9)
    for high, want in ((False, 2), (True, 0x1A)):
        await FallingEdge(dut.clk)
        dut.uio_in.value = uio_word(rd_ver=True)
        dut.ui_in.value = ui_word(PROTOCOL_ARM, 9, high_byte=high)
        await ClockCycles(dut.clk, 3)
        await ReadOnly()
        assert int(dut.uo_out.value) == want, (
            "version byte %d read %#x" % (high, int(dut.uo_out.value)))
    await FallingEdge(dut.clk)
    dut.uio_in.value = uio_word()
    await ClockCycles(dut.clk, 3)
    assert await read_count(dut, PROTOCOL_ARM, 9) == count


@cocotb.test(timeout_time=budget_us(1), timeout_unit="us")
async def test_dead_slot_finishes_with_zero(dut):
    """Two arm bits name four arms and there are three."""
    await setup(dut)
    count = await measure(dut, 3, 0)
    assert count == 0, "a slot with no oscillator counted %d" % count
    assert not (int(dut.uio_out.value) >> 4) & 1

