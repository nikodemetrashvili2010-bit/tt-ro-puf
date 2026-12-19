# A second extractor

All predictions come from one extractor, OpenRCX. This runs magic over the
same layout, with and without metal fill, and puts the loads into the same
ring decks. October 2026, release build, typical corner.

Separation of each pair in percent, positive when the even ring is faster:

| pair | OpenRCX | magic | magic with fill, four positions |
|---|---:|---:|---:|
| A 0/1 | +1.083 | -0.015 | -0.033 to -0.328 |
| A 2/3 | +0.212 | -0.058 | -0.000 to +0.126 |
| A 4/5 | +2.037 | +1.628 | +1.641 to +1.825 |
| A 6/7 | -1.423 | -2.428 | -1.753 to -1.957 |
| A 8/9 | -0.316 | -1.520 | -1.254 to -1.494 |
| A 10/11 | -2.291 | -0.964 | -0.685 to -0.975 |
| A 12/13 | -2.878 | -2.258 | -2.052 to -2.225 |
| A 14/15 | -1.840 | -2.992 | -1.044 to -1.168 |
| C 12/13 | +1.201 | +2.220 | -0.075 to -0.164 |

All pairs are in `results/compare_base_fill0.txt` and
`results/phase_bits.txt`.

- Five of Arm A's pairs hold in every version. Pair 0/1 does not, and this
  can't say which extractor is right
- Because of that, `chip/PREREG_AMENDMENT_2.json` only scores pairs that both
  extractors put over the line with the same sign
- Arm B spreads 0.495% here and not 0.0033%. Some top-level wires cross the
  macros and only magic sees them
- magic sees 17 to 20 fF more per ring, mostly inside the cells
- Fill adds 2.4 to 5.8 fF per ring. With it the rings run at 452 to 482 MHz
- Arm C's standard deviation over Arm A's is 0.36 in OpenRCX, 0.47 in magic
  and 0.20 to 0.23 with fill

Not known: whether the foundry's fill reaches inside a tile, and with what
settings. Neither tool is a field solver.

## Running it

magic 8.3.685, ngspice 42, open_pdks `8afc8346`. `run_fill.sh` does
everything, about two hours. Run it in a copy without the `decks_*` folders,
finished decks are skipped.

    python3 tabulate.py --selftest
    python3 tabulate.py --csv /tmp/magic_rings.csv
    diff /tmp/magic_rings.csv magic_rings.csv

`magic_rings.csv` has the 48 frequencies, `decks_*/` the decks and logs,
`results/` the loads and tables.
