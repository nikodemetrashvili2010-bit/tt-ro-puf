# Amendment 2, 21 October 2026

`chip/PREREG_AMENDMENT_2.json` is the record and `chip/preregister.py
--amendment` checks it. The frozen file and amendment 1 are not changed. This
is not a preregistration and must not be cited as one. No die existed.

## Why

All predictions came from one extraction, OpenRCX. On 20 October I ran the same
layout through magic ([sim/spice/magic](../sim/spice/magic/README.md)). Arm A's
six scored pairs, in percent of the arm's mean:

    pair    OpenRCX  magic    magic with fill, four grid positions
    0/1    +1.083   -0.015   -0.033 to -0.328
    4/5    +2.037   +1.628   +1.641 to +1.825
    6/7    -1.423   -2.428   -1.753 to -1.957
    10/11  -2.291   -0.964   -0.685 to -0.975
    12/13  -2.878   -2.258   -2.052 to -2.225
    14/15  -1.840   -2.992   -1.044 to -1.168

Five hold everywhere. Pair 0/1 depends on which tool reads the layout, and
nothing here says which tool is right.

## The rule now

A pair is scored only if it clears the line in `extraction/TOLERANCES.json` in
both tables with the same sign. Same rule for every arm.

    arm  scored as frozen                  scored now
    A    0/1 4/5 6/7 10/11 12/13 14/15     4/5 6/7 10/11 12/13 14/15
    B    none                              none
    C    4/5 8/9 10/11 12/13 14/15         4/5 12/13 14/15

I also looked at leaving the list alone, and at a rank correlation over the
sixteen rings. The first keeps a pair that one tool calls level. The second is
a stronger test but a different one from what was chosen.

## What it costs

M1 can't pass on its own any more. Five of five is 1/32, 0.03125, so it is only
tested, at 0.05, after M4 has cleared 0.025. If M4 fails, M1 fails with it. I
knew what the models say about M4 when I took this:

    model           M4 ratio    p(1)
    OpenRCX         0.363       0.0011
    magic           0.471       0.012
    magic + fill    0.20-0.23   0.00011 or less

None of the models has a gradient across the die, and that would work against
M4.

## Two caveats

**Fill.** I don't know if the shuttle's metal fill reaches inside the tile.
With fill Arm A's five pairs still hold. None of Arm C's three does: 12/13
changes sign, 4/5 and 14/15 drop under the line. Arm C's M1 carries no claim,
so they stay in the list with this note.

**The tables are not the same kind.** OpenRCX's has the full RC network,
magic's is lumped. With OpenRCX lumped too, Arm A's five pairs stay over the
line and 0/1 splits the same way, +1.069 against -0.015. Arm C's 4/5 and 14/15
fall under it, -0.588 and -0.602.
