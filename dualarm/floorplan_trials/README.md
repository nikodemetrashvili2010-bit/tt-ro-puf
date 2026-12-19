# Trying to mix the arms

Arm B covers most of the die and Arm A sits in one 44 by 78 um corner. That's
not ideal when the question is about layout, so I tried to leave a channel
between the macros for Arm A. It didn't work.

| run | Arm A load spread | without the worst ring | worst ring |
|---|---|---|---|
| as built | 6.18 fF (44%) | 42% | 22 x 14 um |
| channel, row pitch 48 | 26.68 fF (199%) | 74% | RO9, 126 x 3 um |
| channel, row pitch 52 | 20.11 fF (135%) | 84% | RO4, 106 x 19 um |

Both trials pass DRC, LVS and timing. But each time the placer stretched one
ring into a long line. I thought the 8 um gap between rows was the reason and
made it bigger, and it just happened to another ring.

Four rows of macros is the most that fits, and only five columns line up with
the power grid. So this needs a bigger tile. The paper lists it as a
limitation.

    python3 gen_dualarm.py --interleaved --out floorplan_trials/config_interleaved.json
    python3 gen_dualarm.py --interleaved --pitch-y 52 --out floorplan_trials/config_interleaved_p52.json

Run those from `dualarm/`. `floorplan_trials.csv` has the loads and positions
of all three builds.
