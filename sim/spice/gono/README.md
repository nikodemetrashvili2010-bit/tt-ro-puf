# Ring simulations

Every ring net's capacitance from the extraction goes on the ring in ngspice,
and what is left is the frequency spread the layout makes. All of it is
simulation.

## The first experiment

- `gen_decks.py` writes two decks from the routed build in `first_build/`.
  `ro_all_ctrl.spice` has no parasitics, so all 32 oscillators must read
  one frequency. `ro_all_par.spice` carries the `*D_NET` totals, lumped, no
  resistance and no coupling
- `ctrl2.txt` and `par2.txt` are the raw logs, `ro_positions.csv` the
  placement and ring capacitance, `analyze.py` joins them into
  `gono_results.csv`

## What came after

Frequencies and bits:

- `gen_macro_deck.py`, `ro_macro_matched.spice`: the Arm B macro's own
  frequency
- `gen_dualarm_decks.py` and the `dualarm_*` files: Arm A of the baseline
  build, inputs and logs in `dualarm/build_current/`
- `gen_rc_decks.py`, `analyze_rc.py`, `rc3/`: the SPEF's full RC network
  against the lumped model on the release build's Arms A and C at tt, and
  the lumped decks at ss and ff
- `gen_macro_rc_deck.py`, `analyze_macro_rc.py`, `macrorc/`: the same for
  the macro
- `verify_ring_topology.py`: every ring is still a ring in the final
  netlist
- `predictable_bits.py`: the eight pair bits and how much across-die
  entropy each keeps
- `compensation.py`, `compensated_bits.py`: predict the layout term and
  take it out. Entropy goes from 2.32 bits of 8 to 7.39 and a reader of the
  same files from 7.21 called to 5.09
- `build_transfer.py`: the corrector fitted on another build removes 88.2%
  against 89.5% fitted on the victim. Shuffling which ring owns which
  capacitance is worse than no correction
- `pairing_policy.py`: all 2,027,025 ways to pair sixteen rings, scored for
  bits a reader calls and bits the supply and temperature box can flip.
  The best pairing takes 1.94 bits off the reader for under a tenth of a
  bit of stability
- `sensitivity.py`: leave-one-out and cross-build figures from raw files
- `numerical_audit.py`: the same fits by Householder QR, the solver floor,
  Holm correction, a resample of the eight pairs
- `verify_predictability.py`: re-derives the paper's figures with its own
  parser and solver, and ends on a scrambled control

Arm B:

- `gen_instance_decks.py`, `analyze_instance.py`, `verify_instance.py`:
  the sixteen instances with their own enable and output routes on one
  internal model. Records `armb_instances_out.txt`,
  `instance_parasitics.csv`; the release build's run is `armb3/`, read with
  `--build release`
- `matched_arm.py`: no corrector from the design database helps Arm B, and
  its bits keep 8.00 of 8 with a reader calling 4.00 (4.01 on the release
  routes)
- `armb_residual.py`, `armb3/tol/`: the leftover spread at tt is the
  solver's. Alone and solved tightly, the heaviest route sits 0.006 ppm
  under the reference

Supply, temperature, noise:

- `gen_noise_decks.py`, `analyze_noise.py`, `verify_noise.py`: supply from
  1.62 to 1.98 V, temperature from -40 to 125 C and the four corners, split
  into the shift all sixteen rings share and the part that differs. One
  deck measures dV/dt at threshold for the jitter estimate. The
  `tprobe_*.spice` decks check that a temperature request gets through
- `gen_supply_decks.py`, `analyze_supply.py`, `supply/`: a series resistor
  over four decades in front of each arm. A `.save` line keeps only the
  vectors it names, so the current needs `i(Vdd)` on it
- `real_world.py`, `real_world/`: self-heating, wire current, supply drop
  through the real grid, well taps

The selector and the stop:

- `gen_mux_sweep.py`, `analyze_mux_sweep.py`: every path carries every
  edge. The real cells of one path, each net loaded from the SPEF, a real
  dfrtp_2 at the end. `--control` writes the paths closed, which must be
  silent. `--check-sides` works each side input's level out of the netlist
  and needs no PDK. Until 2026-10-10 the table tied one `o21a_2` at A1
  where both netlists hold A2
- `mux/` is the baseline at ff, kept as it ran. `mux3/`, `mux3_tt/` and
  `mux3_ss/` are the release build's 48 paths and 48 controls
- `gen_boundary_sweep.py`, `analyze_boundary_sweep.py`: the enable falling
  at each phase of a ring period, through the selector, into the flop. The
  span has to cover a whole period (ss needs `--steps 76`) and the analyzer
  rejects a sweep whose count never changes
- the seven `boundary_validation_*.csv` without `_3arm` are the baseline.
  The `_3arm` ones are the release build through B13 and B00, with decks
  and reduced waveforms in `bnd3/`
- `boundary_screen.py`, `bnd3/screen_ff/`, `screen_tt/`, `screen_ss/`: all
  48 paths at four to six phases a corner, into `boundary_screen_*.csv`
- `bnd_nodes.py`: where along a path a lost pulse is lost.
  `bnd3/nodes_whatif/` swaps one capacitor between two paths and is not
  the chip
- `check_pulse_width.py`: the minimum clock pulse the Liberty files give
  for `sky130_fd_sc_hd__dfrtp_2`, by exact corner file
- `reduce_raw.py`: keeps the samples the analyzers read, with `--verify`

The clock beside the rings:

- `clock_neighbours.py`: what switches next to each ring, from the SPEF's
  coupling and the DEF, into `clock_neighbours.csv`
- `inject.py`, `inject3/`: those couplings driven by a square wave at each
  phase, to see how far the clock pulls a ring

Figures: `make_figures.py`, `make_dualarm_figure.py`,
`make_bits_figure.py`, `make_compensated_figure.py`,
`make_release_figure.py`.

Every analyzer with a `--selftest` plants the faults it claims to catch and
needs neither the PDK nor ngspice. Run it before a long simulation.

## Reproducing and checking

    python3 verify.py

Set `PDK_ROOT` to the parent of the selected PDK directory (normally
`sky130A`), and optionally set `PDK` when it is not `sky130A`. The portable
runner rewrites only the two model paths in a temporary copy; checked-in decks
remain unchanged. The absolute paths retained inside historical decks are
provenance, not a required local directory layout:

    $env:PDK_ROOT = "C:\path\to\pdks"       # PowerShell example
    python ../run_ngspice.py ro_all_ctrl.spice --log ctrl2.txt
    python ../run_ngspice.py ro_all_par.spice  --log par2.txt

On POSIX shells, use `export PDK_ROOT=/path/to/pdks`. Deck generators also
use these variables.

`verify.py`, `verify_macro.py` and `verify_dualarm.py` re-derive the checked
quantities from raw logs without importing the analysis, and exit nonzero
on a failed check. A pass says the archived logs are consistent. It does
not widen what the simulation covers.
