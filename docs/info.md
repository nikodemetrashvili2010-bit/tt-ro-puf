<!---
This file is used to generate the TinyTapeout project datasheet.
-->

## How it works

This is a ring-oscillator PUF. It compares oscillators that should be
identical and uses which one is faster as a bit. The bits are only worth
something if they come from the silicon and not from the layout, and this chip
is made to measure that.

There are 48 ring oscillators in three arms of 16. All use the same 31-stage
ring, one enable NAND and 30 inverters, tapped halfway.

- **Arm A** is placed and routed by the automated flow
- **Arm B** is one hardened macro used sixteen times
- **Arm C** is placed by hand from one template and routed by the flow

Oscillators are measured one at a time. A start request clears the counter
and opens a window of 256, 512,
2048 or 16384 reference-clock cycles, picked on `uio[2:1]`. The chosen ring
clocks a 16-bit ripple counter. When the window closes the ring stops, the
counter has to read the same three times in a row, and then the count and
`done` come out. The bits are made from the counts outside the chip.

`uio[5]` is high while the window is open. `uio[4]` latches if the counter
wrapped and stays until reset.

Simulated after layout, Arm A spreads 5.88% peak to peak and Arm C 2.19%. Arm
B's sixteen spread 0.0033% peak to peak at tt, 0.0001% at ss and 0.0019% at
ff, less than one count. A second extractor, magic, puts the sixteen 0.495%
apart at tt. That is still far under the 6.39% it gives Arm A, but it is well
over one count.

## How to test

Drive `clk` with a clean clock and release `rst_n`. Keep `clk` running until
`done`. To abort, pull `rst_n` low or deselect the project before stopping
the clock.

The project sits behind a power switch, `tt_pg_1v8_ll_2` for a 2x2 tile. When
it is not selected it has no supply, so anything it shows before its first
reset means nothing. Hold `rst_n` low for a few milliseconds after selecting
it. The demo board's SDK pulses reset for 2 ms the first time and
`firmware/measure_puf.py` holds it for 10 ms more.

The switch is 0.89 ohm at tt, 1.38 at ss and 0.61 at ff. At 0.7 mA, about what
a ring draws, it drops 0.62, 0.96 and 0.43 mV, and at the 106 percent a volt
the rings move by that is about a tenth of a percent of frequency. It is
nearly the same for every ring.

0. Pick a window on `uio[2:1]`: 0 is 256 cycles, 1 is 512, 2 is 2048 and 3 is
   16384. Use 2 to measure. 3 overflows on purpose, to test the flag.
1. Pick an oscillator: arm on `ui[1]` and `ui[7]` (0 = Arm A, 1 = Arm B, 2 =
   Arm C), index on `ui[2]` to `ui[5]`. Arm 3 selects nothing.
2. Keep those steady for three `clk` cycles, hold `ui[0]` (`start`) high for
   three more, then drive it low. Leave arm, index and the window bits on
   `uio[2:1]` unchanged until `done`. A window changed during a run moves its
   end.
3. Wait for `done` on `uio[0]`.
4. Read the 16-bit count as two bytes on `uo[7:0]`, low byte with `ui[6]` low
   and high byte with it high. **Wait three `clk` cycles after changing
   `ui[6]` before reading `uo`.** Too early gives the wrong byte and no error.

There is no hurry over step 4. The count is held until the next start. Check
`uio[4]`, if it is high the count wrapped and is no good.

Start each selection twice and keep the second count. The first one after a
change of selection can read one high. `firmware/measure_puf.py` does this.

With `uio[3]` high, `uo` shows two version bytes in place of the count,
protocol on the low half and build id on the high half.

Do this for every oscillator and repeat. Testing the idea takes several
chips, then repeats over voltage and temperature. See `firmware/`.

## Choosing the reference clock

`info.yaml` declares 50 MHz and the script in `firmware/` asks for 50 MHz.

    count = f_osc * WINDOW / f_clk

At 50 MHz the 2048 window is 41 microseconds. Arm A, 538.4 to 570.0 MHz in
simulation, gives roughly 22052 to 23347 counts, so slowest to fastest is
about 1295 counts. Arm C sits higher and much closer together, 23383 to 23895.
The 512 window gives a quarter of each, and 256 an eighth.

One count at 2048, that is 43 parts per million, is about an eightieth of the
random mismatch of a ring, 0.345%. At 512 it is 171 ppm, about a twentieth.

The counter is 16 bits, so the clock cannot be too slow:

    f_clk_min = f_osc * WINDOW / 65536

The fastest ring on the chip in the simulated fast corner is an Arm C ring at
911.1 MHz. At 2048 that puts the floor at 28.5 MHz, and at 50 MHz that same
ring reads 37318, a little over half of full scale. Arm A's fastest there is
887.2 MHz, or 891.7 in the decks the Arm C figure comes from, and Arm B's is
891.4.

If a chip runs faster than that leaves room for, `uio[4]` latches on the wrap
and holds until reset. Use the 512 window then.

## External hardware

A microcontroller like the RP2040 on the demo board to set the inputs and
read the bytes. For real comparisons also a steady clock and a way to record
supply voltage and temperature.
