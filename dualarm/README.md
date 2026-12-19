# The chip

`src/` has the RTL, the macro views, the config and the placement files.
`test/` has the cocotb tests. `gen_dualarm.py` writes `src/config.json`. The
`src/`, `test/` and `info.yaml` at the top of the repo are copies of these,
and those are what Tiny Tapeout builds.

    build_armc/          run 83, three arms, the chip
    build_current/       the two-arm baseline, frozen
    build_2arm_frozen/   the two-arm sources
    placement_sweep/     nine two-arm builds at different densities
    floorplan_trials/    two tries at mixing the arms
    control_wokwi/       an early one-tile build, a control for the warnings
    build_debug/         an old snapshot, its files come from different steps

Don't use `build_debug/` for numbers. The folder is called `dualarm` because
it started with two arms.
