# Amending G.4 a third time, before any die

21 December 2026. `chip/PREREG_AMENDMENT_3.json` is the record and
`chip/preregister.py --amendment` checks it. This is the reasoning.

## What it is

It changes no byte of `chip/PREREGISTRATION.json`, of the two amendments
before it, or of `chip/PREDICTIONS.json`. It records all four by SHA-256 and
quotes what it amends. Like the other two it says on its face that it is not
a preregistration and must never be cited as one. No die has been read and
none exists yet.

Four things decided, one kept as it was.

## The nominal cell

M2 and M4 are read "at the nominal cell" and nothing defines it. M1 doesn't
name a cell at all. I found that on 26 October writing the predictions
archive and it stayed open until now.

The nominal cell is 1.80 V and 25 C, with the three safe windows, 256, 512
and 2048 cycles, read together. That's 60 readings a ring. A ring's value is
its counts summed over all 60, over the gate time summed over the same
readings. So it is the mean frequency over all the time the ring was
counted, and the 2048 window carries about 73% of the weight, the 256 window
the least, which is where the one count a stop can cost hurts most.

M1's measured sign is the sign of f_a minus f_b from those values. M2 and M4
use the same sixteen values an arm. M3 looks at each cell on its own and uses
the same sum over that cell's 20 readings. A pair that comes out exactly
equal counts as a miss, so a tie can never help the claim.

The cost: M1 isn't tested at the corners. M3 is all the corners get.

## M2's shuffles, and the M4 secondary

The first amendment picked M2's test and left the count and the seed. Now:
100000 shuffles from `random.Random(20261221)`, each die's sixteen ring
labels shuffled in the order the dies were read, one-sided. 100000 is what
M4 uses.

The M4 secondary, Arm C's spread inside its two halves, gets no interval. It
decides nothing, and an interval beside it would read like a test.

## The line stays

The abstention line is 0.6179% of the arm's mean. It was built in August as
ten ring sigmas from a 0.062% ring mismatch, and on 19 December that number
turned out 5.6 times too small (paper, section 5.6). At 0.345% a ring the
line is 1.79 ring sigmas.

    line       what it is                     pairs scored, A / B / C
    0.6179%    as frozen                      5 / 0 / 3
    3.438%     rescaled to ten sigmas again   0 / 0 / 0

Rescaled, no pair in any arm clears it in both tables, so M1 couldn't be run
at all. Anything in between would be a line picked with both tables open,
which is what freezing it was meant to stop. So it stays, and
`extraction/TOLERANCES.json` isn't touched, for this chip or for the Phase A
targets.

What keeping it costs, from mismatch alone, each scored pair taken at the
smaller of its two separations:

    ring mismatch   Arm A, all 5 right   Arm C, all 3 right
    0.237%          0.998                0.973
    0.345%          0.974                0.899
    0.438%          0.924                0.816

At the top of the range that's about one chance in thirteen that M1 on Arm A
misses five of five with nothing wrong in the layout argument. A pair sitting
right on the line would come out the other way on about one die in ten.
Silicon against both extractors comes on top of this and isn't in any of
these numbers.

## What the gate checks

`preregister.py --amendment` runs seven more after the first two
amendments' fifteen:

    D01  records the frozen file, both amendments and the archive by hash
    D02  says it is not a preregistration, no die read when written
    D03  every quote is what the files say
    D04  dated after the second amendment and before silicon, with who,
         what, why and what it gives up
    D05  the nominal cell is the middle of the amended box, with every
         safe window and every repeat
    D06  the line and every number given for it, worked again from the
         second amendment's tables and TOLERANCES.json
    D07  M2's shuffles and seed are named, and the text says the same

Eleven planted faults in `--selftest`, each trips its own check and nothing
else. `chip/RELEASE_MANIFEST.json` was regenerated, since `preregister.py`
and `release_manifest.py` changed.

## Still open

E.3, whatever reads the dies, isn't written. It has to record each cell's
setpoint voltage and temperature, or the nominal cell can't be found in its
output. Section 9 of the paper takes this up with its next revision.
