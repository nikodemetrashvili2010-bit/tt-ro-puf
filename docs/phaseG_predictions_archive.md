# The predictions, 26 October 2026

`chip/PREDICTIONS.json`, written and checked by `chip/archive_predictions.py`.
SHA-256:

    8a7bf09522d1539eaa768340042a9d2ccbe72538b5b4a1b56338623b7bc3af23

It has all twenty-four pairs with the separation from both extractors. A bit is
1 when the lower ring of the pair is faster, pair 0/1 first, and x is not
scored:

    arm  predicted  OpenRCX     magic       scored
    A    xx10x000   11100000    00100000    4/5 6/7 10/11 12/13 14/15
    B    xxxxxxxx   01010111    00101001    none
    C    xx0xxx10   11010110    01010110    4/5 12/13 14/15

So on the first die ring 4 of Arm A should be faster than ring 5, and in 6/7,
10/11, 12/13 and 14/15 the odd ring should win. Arm C's spread over Arm A's
should be 0.363 by OpenRCX and 0.471 by magic. Arm B's signs are differences of
a thousandth of a percent and mean nothing.

The scored pairs come from [amendment 2](phaseG_prereg_amendment_2.md), the
voltage, temperature and windows from [amendment
3](phaseG_prereg_amendment_3.md).

## Published before it was archived

The preregistration says predictions are archived before they go public. That
was not kept. Arm A's signs were pushed on 19 September (`796b776`) and Arm C's
the day after (`1987e6c`). The layout was already final and there was no chip,
so nothing could have been fitted. The archive has the same strings, and the
script checks the README against them.

## Depositing it

Release `v1.0.0`, on Zenodo since 23 December 2026:
[10.5281/zenodo.25575461](https://doi.org/10.5281/zenodo.25575461). The TT07
predictions are in it too. The DOI never goes into `PREDICTIONS.json`.

Still unknown: whether the shuttle's metal fill reaches inside the tile. Arm
C's three scored pairs depend on that, Arm A's five don't.
