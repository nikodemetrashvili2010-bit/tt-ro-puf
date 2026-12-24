# Phase A, foreign layout extraction

What somebody can read about another person's chip from its public files. No
chip, no measured responses, no private messages. Every file it uses is pinned
by hash in `INPUT_MANIFEST.json` and the `library_*.json` files.

The targets are the two ring-oscillator PUFs on Tiny Tapeout TT07. Neither one
is the frequency race its datasheet describes.

## tt_um_litneet64_ro_puf

Its 16 counters run on `clk` and the ring only goes into their D logic. So a
counter goes up on the clock edges where its ring happens to be high, it
doesn't count ring edges.

For most rings it doesn't see the ring at all. The low part of the signal is
too short to get through the gates before the counter, so the counter just
gets a 1. In SPICE, out of 256 rings:

    corner        seen   in between   stuck at 1
    tt              18            7          231
    sf              12            6          238
    fs              57           61          138
    ss              16            6          234
    ff              23           23          210
    all five        12                       138

A counter stuck at 1 counts every clock. Two of those tie, and on a tie the
output bit stays as it was. So for most challenges this PUF gives back its
previous answer.

## tt_um_PUF

Every counter flop is in reset whenever `rst_n` is high, so it should read
`0x00` for every challenge.

## Predictions

`TT07_PREDICTIONS.json`, made before any TT07 chip was read and archived at
[10.5281/zenodo.25575461](https://doi.org/10.5281/zenodo.25575461). For the
first PUF, 8 output bits times 256 challenges:

    keeps its old value, at all five corners     612
    keeps its old value, at tt                  1109
    reads 1, at every corner run                  15
    reads 0 or 1, at tt                           75
    no call                                      237

To score it, read each challenge twice, once with the bit at 1 before and once
at 0. A PUF that compares ring speeds answers the same both times. This one
should follow what was there. The full rule is in the file. `read_tt07.py`
does the reads and `score_tt07.py` the counting, both written before the first
read.

Checked so far:

- on 32 of our own chip's rings the timing model runs 17% slow, but calls all
  16 pairs the way SPICE does
- the race model matched 44 of 48 steps of two whole counters in SPICE, the
  other 4 were within 12 ps of an edge

Not in it: mismatch inside a gate is a guess (12 ps an edge), the supply is
ideal, and coupling goes to ground.

## Files

| script | what it does |
|---|---|
| `fetch_inputs.py`, `verify_inputs.py` | gets the inputs in `sources.json`, checks their hashes |
| `ring_census.py`, `gds_census.py`, `spef_census.py` | rings in the netlist, GDS against LEF and netlist, author names left in the SPEF |
| `cell_library.py`, `ring_topology.py` | cell views, and the rings found without using names |
| `check_tolerances.py` | reads `TOLERANCES.json`, frozen 18 August |
| `response_paths.py` | which ring each counter reads for every challenge |
| `timing_model.py`, `tt07_timing.py` | delays from the sky130 tables and the SPEF |
| `tt07_spice.py` | the same paths in SPICE, 256 rings, five corners |
| `race_model.py` | the race clock by clock, and the predictions |
| `read_tt07.py` | reads both PUFs, pasted into the REPL of a TT07 board |
| `score_tt07.py` | checks the log and scores the predictions |

Results are in the JSON with the script's name in capitals. The predictions
come from `race_model.py`.

## Running it

    python3 fetch_inputs.py                       # needs network
    python3 ring_topology.py --fetch-library      # needs network
    python3 cell_library.py --fetch               # needs network
    python3 timing_model.py --fetch               # needs network
    python3 response_paths.py --json RESPONSE_PATHS.json
    python3 tt07_timing.py --json TT07_TIMING.json
    python3 tt07_spice.py --json TT07_SPICE.json  # ngspice, PDK_ROOT, 2 hours
    python3 race_model.py --json TT07_PREDICTIONS.json

`--verify-archive` checks a committed JSON and `--selftest` checks the script.
Both work without network and run in CI, the commands are in
[gds.yaml](../.github/workflows/gds.yaml).
