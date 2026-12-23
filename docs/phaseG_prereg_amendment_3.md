# Amendment 3, 21 December 2026

`chip/PREREG_AMENDMENT_3.json` is the record and `chip/preregister.py
--amendment` checks it. The frozen file, the first two amendments and the
predictions are not changed. This is not a preregistration and must not be
cited as one. No die existed.

**The nominal cell.** M2 and M4 are read "at the nominal cell", which was never
defined, and M1 named no cell. It is 1.80 V and 25 C with the 256, 512 and 2048
windows together, 60 readings a ring. A ring's frequency is its summed counts
over its summed gate time, so the 2048 window carries about 73% of the weight.
M1, M2 and M4 use the same sixteen values an arm. M3 looks at every cell. A tie
counts as a miss. The cost is that M1 isn't tested at the corners.

**M2's shuffles.** 100000, from `random.Random(20261221)`, one-sided, dies in
the order they were read.

**M4's secondary** gets no interval, since it decides nothing.

**The line stays at 0.6179%.** It was built in August as ten ring sigmas from a
0.062% mismatch. That turned out 5.6 times too small (paper, section 5.6), so
at 0.345% the line is 1.79 sigmas.

    line       what it is                     pairs scored, A / B / C
    0.6179%    as frozen                      5 / 0 / 3
    3.438%     rescaled to ten sigmas         0 / 0 / 0

Rescaled, nothing can be scored. Anything in between would be a line picked
after seeing the tables. Keeping it means mismatch alone can break the test,
even if the layout argument is right:

    ring mismatch   Arm A, all 5 right   Arm C, all 3 right
    0.237%          0.998                0.973
    0.345%          0.974                0.899
    0.438%          0.924                0.816

So at worst about one chance in thirteen for Arm A. A pair right on the line
comes out the other way on about one die in ten. Extraction error comes on top
and is not in these numbers.

**Still open.** The script that collects the readings isn't written. It has to
record the voltage and temperature that were set, or the nominal cell can't be
found.
