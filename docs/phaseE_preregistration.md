# Preregistration, 31 August 2026

`chip/PREREGISTRATION.json` is the frozen file and `chip/preregister.py` checks
it. SHA-256:

    81b697b4904dd406586df06d8ff411fdcd50b331420eba62c840bc4bfec58b8f

It fixes how the chips will be judged before any chip exists. Three amendments
came later, all still before silicon:
[1](phaseG_prereg_amendment.md), [2](phaseG_prereg_amendment_2.md),
[3](phaseG_prereg_amendment_3.md).

## Protocol

27 conditions, 20 repeats, 48 oscillators, 25920 readings a die. Three supplies
from 1.62 to 1.98 V, three temperatures from -40 to 125 C, three windows. The
fourth window overflows on purpose and is only read to test the flag.

Pairs are neighbours inside an arm, ring 0 against 1 up to 14 against 15. That
is eight an arm, the order the RTL builds and the one the paper uses.

## What is measured

| | metric | expected |
|---|---|---|
| M1 | predictable bits of 8 | Arm A high, Arm B near chance, Arm C between |
| M2 | does the frequency pattern repeat across dies | Arm A yes, Arm B no |
| M3 | bit stability over the 27 conditions | reported only |
| M4 | Arm C's frequency spread over Arm A's | below 1 |

Both headline claims can fail. If Arm A's predictable bits are not above chance
after correction, the leakage claim fails. If M4 is not below 1 with its
interval clear of 1, placing by hand did not help and the paper says so.

## What gets dropped

- a reading whose overflow flag is set, and the cell around it
- a reading with an unknown protocol byte
- a cell whose repeats disagree on the build id
- a ring that reads zero every time, published as dead

Pairs too close to call are counted and never scored. The line comes from
`extraction/TOLERANCES.json`. **No reading is dropped for being an outlier.**

The script that collects the readings in this format isn't written yet.
