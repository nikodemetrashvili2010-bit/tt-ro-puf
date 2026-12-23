# Phase A, foreign layout extraction

What an attacker gets to read about somebody else's chip, and the scripts that
hold him to it. The rule: public files and nothing else. No victim device, no
measured responses, no private messages. If a file isnt in
`INPUT_MANIFEST.json` Phase A doesnt use it.

## Files

| file | what it is |
|---|---|
| `sources.json` | every input, declared by hand, with why each target was picked |
| `fetch_inputs.py` | downloads them and writes the manifest, needs network |
| `INPUT_MANIFEST.json` | URL, date, size and SHA-256 of each input |
| `verify_inputs.py` | checks the manifest against the sources and the bytes |
| `ring_census.py`, `RING_CENSUS.json` | ring oscillators in a netlist, tied to its hash |
| `gds_census.py`, `GDS_CENSUS.json` | the GDS reconciled with the LEF, netlist and flow metrics |
| `TOLERANCES.json` | the A.5 thresholds, frozen 2026-08-18 before the pipeline existed |
| `check_tolerances.py` | the only reader of them, fails if the file's hash moved |
| `spef_census.py`, `SPEF_CENSUS.json` | how much of the author's hierarchy survives in the SPEF |
| `library_sources.json` | the 43 sky130_fd_sc_hd views A.4 reads, pinned by URL and SHA-256 |
| `cell_library.py`, `CELL_LIBRARY.json` | the cell library read from those views, split out on 2026-09-07 |
| `ring_topology.py`, `RING_TOPOLOGY.json` | rings recovered from a netlist with no names, and every library hash read |
| `response_paths.py`, `RESPONSE_PATHS.json` | which ring each counter reads for every challenge, and what each output races |
| `library_timing.json` | the 97 sky130 timing views (tt, 25 C, 1.8 V), pinned by URL and SHA-256 |
| `timing_model.py` | cell delays from those tables, wire delays by Elmore on the SPEF |
| `tt07_timing.py`, `TT07_TIMING.json` | ring periods and, for every counter bit, when a ring edge and the clock arrive |
| `tt07_spice.py`, `TT07_SPICE.json` | the same paths in SPICE, all 256 rings at five corners |
| `race_model.py`, `TT07_PREDICTIONS.json` | the race clock by clock, and the predictions for the TT07 chip |
| `inputs/` | the downloaded bytes, not committed, the manifest reproduces them |

## Running it

    python3 fetch_inputs.py                                    # needs network
    python3 verify_inputs.py --inputs inputs                   # full check
    python3 verify_inputs.py                                   # manifest only
    python3 ring_census.py --json RING_CENSUS.json inputs/*/projects/*/*.v
    python3 gds_census.py --json GDS_CENSUS.json inputs/*/projects/tt_um_*
    python3 spef_census.py --json SPEF_CENSUS.json inputs/*/projects/tt_um_*
    python3 ring_topology.py --fetch-library                   # needs network
    python3 cell_library.py --fetch                            # needs network
    python3 ring_topology.py --json RING_TOPOLOGY.json inputs/*/projects/tt_um_*
    python3 response_paths.py --json RESPONSE_PATHS.json
    python3 timing_model.py --fetch                            # needs network
    python3 tt07_timing.py --json TT07_TIMING.json
    python3 tt07_spice.py --json TT07_SPICE.json   # ngspice, PDK_ROOT, ~2 hours
    python3 race_model.py --json TT07_PREDICTIONS.json

    python3 check_tolerances.py                                # print the frozen numbers
    python3 check_tolerances.py --freeze-check
    python3 check_tolerances.py --reference spef.csv --candidate pipeline.csv

    python3 spef_census.py --verify-archive        # the JSONs against each other
    python3 ring_topology.py --verify-archive      # the same, for the topology
    python3 response_paths.py --verify-archive     # and for the paths
    python3 tt07_timing.py --verify-archive        # and for the timing
    python3 tt07_spice.py --verify-archive         # and for SPICE
    python3 race_model.py --verify-archive         # makes the calls again

    python3 fetch_inputs.py      --selftest
    python3 verify_inputs.py     --selftest
    python3 ring_census.py       --selftest
    python3 gds_census.py        --selftest
    python3 check_tolerances.py  --selftest
    python3 spef_census.py       --selftest
    python3 ring_topology.py     --selftest
    python3 response_paths.py    --selftest
    python3 timing_model.py      --selftest
    python3 tt07_spice.py        --selftest
    python3 race_model.py        --selftest

The `--selftest` and `--verify-archive` modes need no network and run in CI.

## Good to know

- The inputs are 13 MB of somebody else's build, so they are not in the repo.
  Every one is pinned to a commit, and `fetch_inputs.py` gets the same bytes
- `gds_census.py` shows that the GDS, LEF, netlist and metrics describe one
  chip
- `spef_census.py` found that 82 of 358 nets in `tt_um_PUF`'s SPEF still have
  the author's names, 64 of them one per ring
- `ring_topology.py` finds the rings without using any names. A ring is a
  loop with an odd number of inversions
- `TOLERANCES.json` was frozen before the pipeline. Its hash is in
  `docs/phaseA_tolerances.md` and in `check_tolerances.py`
- The 43 cell views are in `library_sources.json`, since every attacker has
  the PDK anyway

## What the two TT07 PUFs really compare

`response_paths.py` cuts every ring once, runs the published netlist as logic
with the published cell views, and for all 256 challenges finds which ring
each counter reads, what clocks it and what each output pin races. The
author's names are only read after that, to check against the RTL. Both
designs match their RTL exactly. Neither is the frequency race its
datasheet describes.

- `tt_um_litneet64_ro_puf`: 16 counters, 4 select bits each, and output bit i
  races the two counters of block i. All 296 flops are clocked by `clk`, the
  ring only reaches the counters' D logic. So a counter goes up on the clock
  edges where its ring happens to be high. That's a sample of the ring's
  waveform, not a count of its edges. The mux output is shared, then goes
  through 2 to 4 more cells to each of the 16 bits, so the bits dont sample
  the ring at the same moment and a ring edge between them gives a partial
  step
- `tt_um_PUF`: two counters clocked by the selected ring, 5 select bits,
  ring i against ring i. Every counter flop's reset is active whenever
  `rst_n` is high, so out of reset the output reads `0x00` for every
  challenge

So the first can't be predicted from ring frequencies. It needs the timing
of those last few cells and the clock tree, and a model of the race.

## The timing

`timing_model.py` takes cell delays from the published timing tables and
wire delays from the published SPEF, nothing else. Checked first on this
chip's own 32 rings against the SPICE RC decks: it runs about 17% slow, but
it ranks the rings the same way (Spearman 0.96 on Arm A, 0.91 on Arm C) and
calls all 16 pair signs the way SPICE does.

On `tt_um_litneet64_ro_puf` it gives ring periods of 0.83 to 1.19 ns. The
path from a ring to a counter bit goes through about seven cells, a lot of
them OR type, and those switch low much slower than high. So the ring's
falling edge gets to the counter around 0.6 ns after its rising edge would,
more than the whole low phase. In 3221 of the 4096 ring to bit paths the
low phase doesnt make it, by this model. The tables are made for gates that
have settled though, and these never do, so it had to be checked in SPICE.

## The same paths in SPICE

`tt07_spice.py` runs each ring as built, the one to three gates between it and
its counter's shared input, and the SPEF on every net. The rings come out
faster than the tables said, 0.65 to 1.01 ns at tt. The finding holds: at tt
only 18 of the 256 rings can be seen at the shared input. For the rest it
just sits at 1.

    corner        seen   in between   stuck at 1
    tt              18            7          231
    sf              12            6          238
    fs              57           61          138
    ss              16            6          234
    ff              23           23          210
    all five        12                       138

A counter stuck at 1 counts every clock. Two of those reach 65535 on the same
edge, and on a tie the arbiter leaves the output bit as it was. So for most
challenges this PUF gives back its previous answer.

For the rings that are seen, every bit's flop was followed too, because the 16
bits sample the ring at different moments and the counter skips. It can go
faster than one count a clock that way. `race_model.py` runs that clock by
clock. It was checked against two whole counters in SPICE with their real
flops, 24 clocks each: 44 of 48 steps the same, the other 4 within 12 ps of an
edge.

## The predictions for TT07

In `TT07_PREDICTIONS.json`, made before any TT07 chip was read. 8 output bits
times 256 challenges:

    keeps its old value, at all five corners     612
    keeps its old value, at tt                  1109
    reads 1, at every corner run                  15
    reads 0 or 1, at tt                           75
    no call                                      237

`tt_um_PUF` should read `0x00` for every challenge out of reset.

How it gets scored is in the file. Short version: read each challenge twice,
once with the bit at 1 before it and once at 0. A PUF that compares ring
speeds answers the same both times. This one should follow what was there.

What this leaves out: mismatch inside a gate is a guess of 12 ps an edge, the
supply is ideal with all 256 rings running, and coupling goes to ground.
