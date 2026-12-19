# Reproducibility

What reproduces from a bare clone, and what needs a PDK and ngspice.

## From a clean clone

Python standard library only. Each one exits nonzero on failure.

```sh
python3 sim/ref_model.py                 # legacy 8-RO arithmetic sanity check
python3 sim/montecarlo.py                # assumed-distribution toy model
python3 sim/h3_audit.py                  # assumed-distribution toy threat model
python3 sim/spice/gono/verify.py
python3 sim/spice/gono/verify_macro.py
python3 sim/spice/gono/verify_dualarm.py
python3 sim/spice/gono/verify_provenance.py
python3 sim/spice/gono/verify_ring_topology.py
python3 sim/spice/gono/verify_build_bundle.py
python3 sim/spice/gono/verify_noise.py
python3 sim/spice/gono/sensitivity.py
python3 sim/spice/gono/compensation.py
python3 sim/spice/gono/predictable_bits.py
python3 sim/spice/gono/compensated_bits.py
python3 sim/spice/gono/build_transfer.py
python3 sim/spice/gono/matched_arm.py
python3 sim/spice/gono/matched_arm.py --build release
python3 sim/spice/gono/armb_residual.py check  # Arm B again, armb3/tol/
python3 sim/spice/gono/armb_residual.py        # where its leftover comes from
python3 sim/spice/gono/pairing_policy.py
python3 sim/spice/gono/numerical_audit.py
python3 sim/spice/gono/verify_predictability.py
python3 sim/spice/gono/real_world.py     # heat, wire current, supply drop, taps
python3 sim/spice/gono/clock_neighbours.py  # what switches beside each ring
python3 sim/spice/gono/inject.py check sim/spice/gono/inject3  # and its decks
python3 sim/spice/gono/inject.py table sim/spice/gono/inject3  # what they read
python3 sim/verify_datasheet.py
python3 sim/spice/gono/analyze_noise.py --selftest
python3 sim/spice/gono/analyze_noise.py
python3 sim/spice/mc/analyze_mc.py sim/spice/mc/mc_out.txt
```
A pass means the numbers match the logs and CSVs in the repo. To really
repeat the work you need your own SPICE run, see below.

The raw simulator output is in the repository for everything on the release
build and most of the baseline. CI rebuilds each CSV from it and diffs it
against the committed copy.

- `sim/spice/gono/rc3/`: the 128 ring decks of Arms A and C
- `sim/spice/gono/mux3/`, `mux3_tt/`, `mux3_ss/`: the selector, 288 decks
- `sim/spice/gono/bnd3/`: every boundary sweep, screen and probe
- `sim/spice/gono/armb3/`: Arm B's sixteen instances at ss, tt and ff, and
  in `tol/` the runs at tighter solver settings
- `sim/spice/gono/real_world/`: power and wire current
- `sim/spice/gono/inject3/`: the clock driven beside a ring
- `sim/spice/magic/`: the 96 ring decks of the second extraction
- `sim/spice/gono/mux/`: the baseline's selector, 192 files

Three baseline runs kept only their CSV: the sixteen-ring distributed-RC
comparison (`rc_validation.csv`), the counter-boundary flop sweep, and the
seven two-arm boundary sweeps (`boundary_validation_A05.csv` and the rest
without `3arm` in the name). All three were run again on 17 September on a
different machine and came back the same.

Boundary waveforms are stored reduced, with `reduce_raw.py --kind bnd`. Run
with `--verify` it reads both copies of every deck through the real
analyzer and fails on any field that differs.

## Figures and the paper

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements-analysis.txt
python3 sim/spice/gono/analyze.py
python3 docs/figures/make_block_diagram.py
python3 docs/figures/make_block_diagram.py --arms 3
python3 docs/figures/make_floorplan.py
python3 sim/spice/gono/make_figures.py
python3 sim/spice/gono/make_dualarm_figure.py
python3 sim/spice/gono/make_bits_figure.py
python3 sim/spice/gono/make_compensated_figure.py
python3 sim/spice/gono/make_release_figure.py
```
The paper builds with pandoc and LibreOffice, `sh docs/build_paper.sh`. PNG
bytes can differ between machines because fonts are not locked, so compare
the numbers and not the image bytes.

## Running the SPICE yourself

Set `PDK_ROOT` to the directory holding the PDK and `PDK` to its name
(default `sky130A`). The PDK commit of the original runs was not recorded,
so note yours next to any result.

```sh
export PDK_ROOT=/absolute/path/to/pdks
export PDK=sky130A
export FRESH_SPEF=/absolute/path/to/final/tt_um_nikodemetrashvili20_ro_puf.nom.spef
export FRESH_DEF=/absolute/path/to/final/tt_um_nikodemetrashvili20_ro_puf.def
export FRESH_OUT=/tmp/tt-ro-puf-dualarm
python3 sim/spice/gono/gen_dualarm_decks.py \
  --spef "$FRESH_SPEF" --def "$FRESH_DEF" --output-dir "$FRESH_OUT"
python3 sim/spice/run_ngspice.py \
  "$FRESH_OUT/dualarm_ctrl.spice" --log "$FRESH_OUT/dualarm_ctrl_out.txt"
python3 sim/spice/run_ngspice.py \
  "$FRESH_OUT/dualarm_par.spice" --log "$FRESH_OUT/dualarm_par_out.txt"
python3 sim/spice/gono/verify_dualarm.py \
  --spef "$FRESH_SPEF" \
  --ctrl "$FRESH_OUT/dualarm_ctrl_out.txt" \
  --par "$FRESH_OUT/dualarm_par_out.txt"

# The archived 32-oscillator deck can be run without regenerating it.
python3 sim/spice/run_ngspice.py \
  sim/spice/gono/ro_all_par.spice --log /tmp/ro_all_par.txt
python3 sim/spice/run_ngspice.py \
  sim/spice/mc/mc_matched.spice --log /tmp/mc_out.txt
```
`run_ngspice.py` swaps the model and cell-library paths in a temporary copy
and never changes the tracked deck. The generator's defaults point at
`dualarm/build_current/`, and it rejects `dualarm/build_debug/`. Keep
regenerated files outside the evidence folders and read `git diff` before
accepting any.

The verifiers take `--ctrl`, `--par`, `--log-5p`, `--log-1p`, `--csv`,
`--spef` and related options (see `--help`), so a fresh run can be checked
without touching the archived logs.

The archived decks use nominal TT models at 1.8 V and transfer only SPEF
`*D_NET` total capacitance as lumped loads. Distributed resistance, coupling
topology, mismatch, PVT sweeps, and supply noise are out of scope here; the
paper's limitations section says what that means for the claims.

### Distributed RC

On the release build the logs are in `sim/spice/gono/rc3/` and that
folder's README has the commands. `gen_rc_decks.py --arm C` writes Arm C's
decks.

On the baseline there are no archived logs:

```sh
for i in $(seq 0 15); do python3 sim/spice/gono/gen_rc_decks.py --ro $i --output-dir /tmp/rc16; done
for f in /tmp/rc16/*.spice; do ngspice -b $f -o ${f%.spice}_out.txt; done
python3 sim/spice/gono/analyze_rc.py --dir /tmp/rc16 --ro $(seq 0 15)
```
Each `_rc.spice` line of the generator output ends with the number of
second listings it dropped, 21 to 36 a ring. A coupling capacitor is listed
under both of its nets, and my generator wrote both until 2026-07-30. The
lumped frequencies are not affected by that fix, so they should match the
`lumped_MHz` column of `sim/spice/gono/rc_validation.csv`.

### Selector

```sh
python3 sim/spice/gono/gen_mux_sweep.py --output-dir /tmp/muxsweep --corner ff --control
cd /tmp/muxsweep && for f in mux_*.spice; do python3 <repo>/sim/spice/run_ngspice.py "$f" --log "${f%.spice}.log"; done
python3 <repo>/sim/spice/gono/analyze_mux_sweep.py /tmp/muxsweep --csv <repo>/sim/spice/gono/mux_validation.csv
```
Sixty-four decks at about twelve seconds each. The cell chains the
generator prints should match the `chain` column of the committed
`mux_validation.csv`. `verify_mux_archive.py` checks the archive in
`sim/spice/gono/mux/` for a row with no run behind it, a log under the
wrong oscillator, or a missing control.

For the release build it is the same three commands with
`--build dualarm/build_armc` and `--corner ff`, `tt` or `ss`.

Since 2026-10-10 the generator ties one `o21a_2` the way the netlist does.
So it no longer writes the baseline archive's sixteen Arm B decks exactly,
or the decks of the B00 and B15 boundary sweeps. The archive is kept as it
ran.

### Stop boundary

The baseline's sweeps, about eight minutes each. Swap in `--osc A05` and
the matching CSV name for the other bracket:

```sh
python3 sim/spice/gono/gen_boundary_sweep.py --output-dir /tmp/bndsweep --corner ff --osc B15
cd /tmp/bndsweep && for f in bnd_*.spice; do python3 <repo>/sim/spice/run_ngspice.py "$f" --log "${f%.spice}.log"; done
python3 <repo>/sim/spice/gono/analyze_boundary_sweep.py /tmp/bndsweep --vdd 1.95 --csv <repo>/sim/spice/gono/boundary_validation_B15.csv
```
The fine sweep that located the surviving width:

```sh
python3 sim/spice/gono/gen_boundary_sweep.py --output-dir /tmp/bndfine --corner ff --osc B15 --base-ns 30.10 --step-ps 5 --steps 13
```
The release build's sweeps keep decks, logs and reduced waveforms in
`sim/spice/gono/bnd3/`. B13 at tt and ss; the slow corner needs 76 steps
for its longer period:

```sh
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B13 --corner tt --output-dir /tmp/bnd_tt
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B13 --corner ss --steps 76 --output-dir /tmp/bnd_ss
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B13 --corner tt --base-ns 30.15 --step-ps 5 --steps 13 --output-dir /tmp/bnd_tt5
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B13 --corner ss --base-ns 33.20 --step-ps 5 --steps 13 --output-dir /tmp/bnd_ss5
```
The screen of all 48 paths at ff, and B00's three finer sweeps. 192 decks
for the screen and 25 for B00, about 33 s each:

```sh
for d in sim/spice/gono/bnd3/screen_ff/*/; do osc=$(basename $d); python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc $osc --corner ff --base-ns 30.080 --step-ps 10 --steps 4 --output-dir /tmp/screen/$osc; done
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B00 --corner ff --base-ns 30.100 --step-ps 5 --steps 13 --output-dir /tmp/bnd_b00_5
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B00 --corner ff --base-ns 30.110 --step-ps 1 --steps 6 --output-dir /tmp/bnd_b00_1
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B00 --corner ff --base-ns 30.111 --step-ps 0.2 --steps 6 --output-dir /tmp/bnd_b00_02
python3 sim/spice/gono/boundary_screen.py sim/spice/gono/bnd3/screen_ff --control sim/spice/gono/boundary_validation_B13_3arm_5ps.csv --csv /tmp/screen_ff.csv
```
B00 at tt and ss. Its slow-corner 5 ps grid starts one coarse phase later
than B13's:

```sh
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B00 --corner tt --output-dir /tmp/b00_tt
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B00 --corner ss --steps 76 --output-dir /tmp/b00_ss
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B00 --corner tt --base-ns 30.15 --step-ps 5 --steps 13 --output-dir /tmp/b00_tt5
python3 sim/spice/gono/gen_boundary_sweep.py --build dualarm/build_armc --osc B00 --corner ss --base-ns 33.25 --step-ps 5 --steps 13 --output-dir /tmp/b00_ss5
```
The net-by-net probes in `bnd3/nodes_ff/` are the screen's own decks with
three lines rewritten. B00, B03, B04, B07, B08 and B12 are phase `bnd_02`,
B11 and B15 `bnd_01`:

```sh
python3 sim/spice/gono/bnd_nodes.py --make sim/spice/gono/bnd3/screen_ff/B00/bnd_02.spice --out /tmp/nodes/B00
(cd /tmp/nodes/B00 && python3 <repo>/sim/spice/run_ngspice.py nodes_02.spice --log nodes_02.log)
python3 sim/spice/gono/bnd_nodes.py --reduce /tmp/nodes --out /tmp/nodes_ff
python3 sim/spice/gono/bnd_nodes.py /tmp/nodes_ff --screen sim/spice/gono/boundary_screen_ff.csv --screen-runs sim/spice/gono/bnd3/screen_ff --csv /tmp/bnd_nodes_ff.csv
```
The two decks in `bnd3/nodes_whatif/` are B00's and B04's probes with the
`Csel0` line of each set to the other's value, and are read with
`--no-screen`.

On a two-core machine run the decks one at a time. Two at once took three
times as long each.

Both analyzers have planted-fault selftests that need no PDK and no
ngspice:

```sh
python3 sim/spice/gono/analyze_mux_sweep.py --selftest
python3 sim/spice/gono/analyze_boundary_sweep.py --selftest
```
## Tiny Tapeout's own sources

`sim/tt_fit.py` reads three of Tiny Tapeout's repositories at the commits
it was written against, with `pip install gdstk klayout pyyaml`:

```sh
git clone https://github.com/TinyTapeout/tt-support-tools
git -C tt-support-tools checkout 01d5d2814fa9dd61e9d211e0b235a4a592a9316a
git clone https://github.com/TinyTapeout/tt-multiplexer
git -C tt-multiplexer checkout 885086c91ebbe5e636559f540c23a492a7d1284a
git clone https://github.com/TinyTapeout/tt-micropython-firmware
git -C tt-micropython-firmware checkout d485c7a9986336024e35d790568fca33be1c5665
python3 sim/tt_fit.py --tools tt-support-tools --mux tt-multiplexer \
    --sdk tt-micropython-firmware --final <run 83>/runs/wokwi/final
python3 sim/tt_fit.py ... --selftest
```
`--final` is the `runs/wokwi/final` folder of the build the GDS came from,
for its LEF and powered netlist. Neither is archived here. Expect seven
lines of `ok`, and the selftest ends "all 11 caught". The power switch's
three decks are in `sim/spice/pg/`.

## Recorded environment

The devcontainer includes ngspice and pins what is actually known:

- base distribution: Ubuntu 24.04 devcontainer image tag;
- TinyTapeout support tools: `d65690eeb1d4afd26aef795c805a23d9d9daf9d1`;
- LibreLane: `2.4.2`;
- Verible: `v0.0-4023-gc1271a00`;
- cocotb: `2.0.1`; pytest: `8.4.2`; matplotlib: `3.10.8`.

APT packages, the base-image digest, transitive Python dependencies, the
SKY130 PDK and the `ttsky26d` GitHub Action tag are not locked. For a
publishable rerun, record `python --version`, `ngspice --version`,
`iverilog -V`, the image digest, the PDK commit, the source commit and the
resolved action SHAs.

## Which file is which

- `dualarm/build_armc/`: run 83, the chip. The README's Arm A and Arm C
  figures come from its `.nom.spef`
- `dualarm/build_current/`: the two-arm baseline, frozen. The paper's 5.53%
  and most of its other numbers come from it. The nine-build band around it
  is in `dualarm/placement_sweep/`
- `sim/spice/gono/first_build/`: the earlier 32-oscillator build behind
  Figures 2 and 3. Figure 4 comes from `dualarm/build_current/`
- `dualarm/build_debug/`, `array/` and `macro/romacro_final/`: historical or
  component evidence, not the chip

[SIGNOFF.md](SIGNOFF.md) has the status of each artifact.
