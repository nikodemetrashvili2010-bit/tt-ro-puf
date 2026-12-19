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

    python3 check_tolerances.py                                # print the frozen numbers
    python3 check_tolerances.py --freeze-check
    python3 check_tolerances.py --reference spef.csv --candidate pipeline.csv

    python3 spef_census.py --verify-archive        # the JSONs against each other
    python3 ring_topology.py --verify-archive      # the same, for the topology

    python3 fetch_inputs.py      --selftest
    python3 verify_inputs.py     --selftest
    python3 ring_census.py       --selftest
    python3 gds_census.py        --selftest
    python3 check_tolerances.py  --selftest
    python3 spef_census.py       --selftest
    python3 ring_topology.py     --selftest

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

Nothing here compares one ring with another yet.
