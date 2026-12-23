# Ring simulations

Each ring is rebuilt in ngspice with the capacitance and resistance of its own
wires. What is left between the rings is what the layout makes. All of it is
simulation.

**First layout, 32 oscillators.** `gen_decks.py` writes `ro_all_ctrl.spice`, no
wires, where all 32 must read the same, and `ro_all_par.spice` with the lumped
loads. Logs are `ctrl2.txt` and `par2.txt`, `analyze.py` joins them into
`gono_results.csv`.

**Frequencies**

- `gen_dualarm_decks.py`, `dualarm_*`: Arm A of the baseline
- `gen_rc_decks.py`, `analyze_rc.py`, `rc3/`: Arms A and C of the release
  build, full RC and lumped
- `gen_macro_deck.py`, `gen_macro_rc_deck.py`, `analyze_macro_rc.py`,
  `macrorc/`: the Arm B macro
- `gen_instance_decks.py`, `analyze_instance.py`, `armb3/`: its sixteen
  instances with their own routes
- `verify_ring_topology.py`: every ring is still a ring

**Bits**

- `predictable_bits.py`: the eight bits and how often a reader calls them
- `compensation.py`, `compensated_bits.py`: predict the layout term and take it
  out, 7.21 called goes to 5.09
- `build_transfer.py`: the same corrector fitted on another build
- `pairing_policy.py`: all 2,027,025 ways to pair sixteen rings
- `matched_arm.py`, `armb_residual.py`: the same questions for Arm B
- `sensitivity.py`, `numerical_audit.py`, `verify_predictability.py`: the
  numbers again with other code

**Supply, temperature, noise**

- `gen_noise_decks.py`, `analyze_noise.py`, `verify_noise.py`: 1.62 to 1.98 V,
  -40 to 125 C, jitter
- `gen_supply_decks.py`, `analyze_supply.py`, `supply/`: a resistor in front of
  each arm
- `real_world.py`, `real_world/`: heat, wire current, supply drop, well taps
- `clock_neighbours.py`, `inject.py`, `inject3/`: how far the clock pulls a
  ring

**Selector and stop**

- `gen_mux_sweep.py`, `analyze_mux_sweep.py`: every path passes every edge.
  `mux/` is the baseline, `mux3/`, `mux3_tt/` and `mux3_ss/` the release build
- `gen_boundary_sweep.py`, `analyze_boundary_sweep.py`, `boundary_screen.py`:
  the enable falling at each phase of a period. Files with `_3arm` and `bnd3/`
  are the release build
- `bnd_nodes.py`: where a lost pulse is lost. `bnd3/nodes_whatif/` is not the
  chip
- `check_pulse_width.py`: the shortest clock pulse the flop allows
- `reduce_raw.py`: smaller copies of the waveforms

The `make_*.py` scripts draw the figures. Every analyzer with a `--selftest`
runs without the PDK.

## Running it

    python3 verify.py

That checks the archived logs. `verify_macro.py` and `verify_dualarm.py` do the
same for the other two. To run a deck set `PDK_ROOT`, and `PDK` if it is not
`sky130A`:

    export PDK_ROOT=/path/to/pdks
    python3 ../run_ngspice.py ro_all_ctrl.spice --log ctrl2.txt
    python3 ../run_ngspice.py ro_all_par.spice --log par2.txt

The absolute paths inside old decks only show where they ran.
