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
| `inputs/` | the downloaded bytes, not committed, the manifest reproduces them |

## Running it

    python3 fetch_inputs.py                                    # needs network
    python3 verify_inputs.py --inputs inputs                   # full check
    python3 verify_inputs.py                                   # manifest only
    python3 ring_census.py --json RING_CENSUS.json inputs/*/projects/*/*.v
    python3 gds_census.py --json GDS_CENSUS.json inputs/*/projects/tt_um_*
    python3 spef_census.py --json SPEF_CENSUS.json inputs/*/projects/tt_um_*
    python3 ring_topology.py --fetch-library                   # needs network
    python3 ring_topology.py --json RING_TOPOLOGY.json inputs/*/projects/tt_um_*
    python3 response_paths.py --json RESPONSE_PATHS.json

    python3 check_tolerances.py                                # print the frozen numbers
    python3 check_tolerances.py --freeze-check
    python3 check_tolerances.py --reference spef.csv --candidate pipeline.csv

    python3 spef_census.py --verify-archive        # the JSONs against each other
    python3 ring_topology.py --verify-archive      # the same, for the topology
    python3 response_paths.py --verify-archive     # and for the paths

    python3 fetch_inputs.py      --selftest
    python3 verify_inputs.py     --selftest
    python3 ring_census.py       --selftest
    python3 gds_census.py        --selftest
    python3 check_tolerances.py  --selftest
    python3 spef_census.py       --selftest
    python3 ring_topology.py     --selftest
    python3 response_paths.py    --selftest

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
