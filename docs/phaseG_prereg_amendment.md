# Amendment 1, 18 October 2026

`chip/PREREG_AMENDMENT.json` is the record and `chip/preregister.py
--amendment` checks it. The frozen file is not changed. This is not a
preregistration and must not be cited as one. No die existed when it was
written, so everything here was decided on simulation.

**Two primary tests.** The frozen plan had seven tests under Holm, which puts
the first level at 0.05/7, 0.007143. Arm A had six scored pairs, and six right
out of six is p = 0.015625. So the plan failed on the very result it predicts.
Now there are two primaries, M1 on Arm A and M4. The smaller p is tested at
0.025 and the other at 0.05. M1 is an exact one-sided binomial test. Everything
else is reported and carries no claim.

**One die.** Both primaries use the first die read and no other. Which die that
is gets written down before anything is computed on it.

**M2** runs only if three or more dies are read by 30 September 2027. It is the
mean of the pairwise Spearman correlations, with a p-value from shuffling each
die's ring labels.

**M4's interval** comes from a permutation test:

- centre each arm on its own median
- for a ratio r, divide Arm C's values by r and pool them with Arm A's
- shuffle the 32 between the arms 100000 times, seed 20261018, the same
  shuffles for every r
- p(r) is the share of shuffles at or under the observed ratio
- the interval is every r with p(r) above M4's level

I chose it over the usual F interval because F needs normal data. It assumes
the two arms differ in scale and not in shape. It is a bit harder to pass: the
measured ratio has to be under about 0.56 at the 0.025 level, where F wants
0.591. At 0.05 it is 0.62 against 0.645. The code is `chip/primary_tests.py`,
held by hash, and a second implementation gave the same p-values.

**M4's secondary** is Arm C's spread inside the rings below Arm A and inside
the ones above it, pooled, over Arm A's. Arm C's column is 180 um tall and Arm
A's block 98, so a gradient up the die adds more to Arm C. It decides nothing.

    below Arm A   rings 0, 1, 4, 5, 6, 10, 11, 12   y 27.2 to 59.8 um
    above Arm A   rings 2, 3, 7, 8, 9, 13, 14, 15   y 174.1 to 206.7 um

**A reading** is the count from the second start. The first one after a change
of ring can read one high, so it is kept as `count_first` and never used in its
place.

**Order.** Rings are read in a new random order every repeat, as the firmware
does, and not ABBA by arm. That gives up the exact cancelling of a linear
drift. Every reading has a time stamp.

**1.95 V** replaces 1.98 V at the top. SkyWater's limit for these devices is
1.95 V and the timing library stops there too.
