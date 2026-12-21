# Signoff

What was run on the design and what came back. This is my own checking, not
a foundry signoff.

The chip is run 83, three arms, commit `8f8939a`, in `dualarm/build_armc/`.
The two-arm build in `dualarm/build_current/` is the baseline for most of
the paper's side experiments and is kept frozen.

## Run 83

| check | result | where |
|---|---|---|
| Physical | Magic DRC, KLayout DRC, XOR, LVS, antenna, route and power grid all 0, precheck and gate-level test pass | `dualarm/build_armc/` |
| Timing | no violation at nine corners, worst setup 9.20 ns at ss, worst hold 0.110 ns at ff | same |
| One flow run | 8 of 8 files agree, 6218 instances | `verify_build_bundle.py` |
| Rings | 32 of 32 intact | `verify_ring_topology.py --arms AC` |
| Placement | Arms A and C, 512 of 512 cells each where they were put | `placement_fidelity.py`, `gen_armc_fix.py` |
| Arm A at ss, tt, ff | 5.63%, 5.73%, 5.83% peak to peak, bits `11100000` | `verify_predictability.py` |
| Arm C at ss, tt, ff | 2.12%, 2.17%, 2.21%, bits `11010110` | `rc3/` |
| Arm B at ss, tt, ff | 0.0001%, 0.0033%, 0.0019%, under one count | `armb3/` |
| Full RC against lumped | Arm A 5.75% to 5.88%, Arm C 2.17% to 2.19%, no bit flips | `rc_validation_3arm.csv`, `rc_validation_armc.csv` |
| Counter range | fastest ring reads 37318 of 65535 at the 2048 window, a wrap sets `uio[4]` | `sim/verify_datasheet.py` |
| Selector | all 48 paths pass every edge at ff, tt and ss, blocked paths are silent | `mux3/`, `mux3_tt/`, `mux3_ss/` |
| Stopping the ring | all 48 paths at three corners, the flop always lands on a rail and the count moves by one at most | `bnd3/` |
| First count after switching rings | can read one high, so the firmware starts twice and keeps the second | `sim/mux_hazard.py` |
| Heat, wire current, supply drop | under 0.2 K, 13 times under the limit, 0.58 mV at most | `real_world.py` |
| Uneven silicon | hold passes on 20000 dies with every cell up to 20% off, one flipped register bit clears at the next start, 564 of 564 | `sim/uneven/`, not in CI |
| Clock next to the rings | pulls a ring by about 400 ppm at most, the scored pairs clear 6000 | `inject.py` |
| Firmware against the RTL | 432 readings, all within one count | `firmware/cosim/`, not in CI |
| Tiny Tapeout fit | passes four of their precheck functions, sits behind the power switch `tt_pg_1v8_ll_2` | `sim/tt_fit.py`, not in CI |
| Silicon | not back yet | |

Scripts without a path are in `sim/spice/gono/` or `chip/`.

## Baseline

| check | result | same on run 83? |
|---|---|---|
| Build | every physical check 0, no timing violation | different GDS |
| Arm A at ss, tt, ff | 5.46%, 5.53%, 5.56%, bits `01101000` | no, two pairs flipped |
| Arm B at ss, tt, ff | 0.0001%, 0.0025%, 0.0009% | macro yes, routes redrawn |
| Full RC against lumped | 5.55% to 5.84%, no bit flips | redone above |
| Placement sensitivity | nine builds, 4.19% to 6.99%, median 5.75% | context |
| Arm B macro | clean, 566.05 MHz full RC, 570.62 lumped | same macro |
| Supply resistance | the arms differ by 0.0348% of frequency | same method |

## Warnings on run 83

`triage_warnings.py` recounts all of these from the DEF, SPEF and netlist.

- 473 lint warnings, no errors
- 291 max-slew violations at ss, fewer at tt, none at ff. All on 30 control
  nets that are quiet during a measurement
- 2 max-capacitance violations at ss, 4% and 1% over, on the same nets
- 1 max-fanout, the clock root, 16 against a limit of 10
- 2 floating nets, `VPWR` and `VGND`, which every build reports
- 5 unconnected inputs, `uio_in[0]` and `uio_in[4]` to `uio_in[7]`, on
  purpose
- 23 unannotated timing nets per corner

## Left to do

- Measure the mismatch. It is 0.345% per ring from 40 simulated runs and
  anywhere from 0.24% to 0.44% by other runs. Every bit count in the paper
  depends on it
- The preregistered 0.6179% line was set on the old 0.062%. It stays frozen,
  the third amendment says why
- Stop boundary at tt and ss finer than 5 ps
- The clock over the Arm B macros, the SPEF doesn't see inside them
- The bench. The demo board's RP2040 is rated to 85 C and the plan goes to
  125 C, so only the breakout can be heated. Setting and measuring 1.62 and
  1.95 V at the chip isn't worked out yet
- The baseline's oldest SPICE runs kept only their CSVs. They were repeated
  on another machine on 17 September and came back the same
