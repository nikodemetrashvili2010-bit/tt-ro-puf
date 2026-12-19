# Nine builds

One build doesn't say if its spread is normal, so I ran the flow nine times.
LibreLane 3.0.3 doesn't expose the placement seed, so I changed the target
density from 56 to 64% and kept everything else the same.

| | Arm A spread |
|---|---:|
| lowest | 4.19% |
| median | 5.75% |
| highest | 6.99% |
| density 60, the baseline | 5.53% |

Density itself explains little (r = 0.32). Running all nine again gave the
same numbers. An older build had 10.5%, because the router put 24.4 fF on one
ring.

## Running it

Needs LibreLane, Docker, `PDK_ROOT` and `PDK`. About two hours.

    bash dualarm/placement_sweep/run_placement_sweep.sh
    python3 dualarm/placement_sweep/plot_placement_sweep.py

It changes the density in `src/config.json` and puts it back at the end.
Builds go to `~/placement_sweep_runs`, or set `SWEEP_ARCH` and
`TT_BUILD_DIR`.
