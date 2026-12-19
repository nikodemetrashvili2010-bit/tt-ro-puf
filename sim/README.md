# Simulations

- `ref_model.py`: the measurement core in plain Python
- `montecarlo.py`, `h3_audit.py`: toy models of many chips with made-up
  spreads, not results
- `ro_macro_sim.v`: a ring for RTL simulation

`spice/gono/` has the ring decks, their logs and the analysis. `spice/mc/` is
the 40-run Monte Carlo that gives one ring's mismatch, 0.345%. Neither is a
silicon measurement.

`spice/magic/` is a second extractor over the same layout.

`tt_fit.py` checks the chip and the firmware against Tiny Tapeout's own
sources, the precheck, the multiplexer and the demo board's SDK. It needs
those three repositories, so it is not in CI. `spice/pg/` has the power
switch's decks.

`uneven/` gives every cell or transistor its own error. Not in CI.
