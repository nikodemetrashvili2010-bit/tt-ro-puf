# tt-ro-puf

A ring-oscillator PUF on Tiny Tapeout, SkyWater 130 nm. The chip has 48
copies of one oscillator, laid out three different ways, to see how many of
its secret bits can be read off the public layout files before it is made.

**Status:** taped out on TTSKY26d, chips due in mid 2027. All numbers for this
chip are simulation until then. The method has been tried on [one real
chip](#tried-on-a-real-chip).

![block diagram of the three-arm chip](docs/figures/chip_block_3arm.png)

## The chip

| arm | placement | routing |
|---|---|---|
| A | by the flow | by the flow |
| B | one hardened macro, sixteen times | same in every copy |
| C | by hand, one template sixteen times | by the flow |

Each arm is sixteen 31-stage rings and gives eight bits, ring 0 against 1, 2
against 3 and so on. The chip gives out counts, the comparing is done after.
Pinout and protocol are in [docs/info.md](docs/info.md).

![where the three arms sit on the die](docs/figures/floorplan_3arm.png)

## Results

How many bits someone gets right with only the files in this repo. Guessing
gets 4.

| arm | frequency spread | called of 8 | entropy left of 8 |
|---|---:|---:|---:|
| A | 5.88% | 7.39 (7.28 to 7.56) | 1.86 (1.50 to 2.19) |
| B | 0.0033% | 4.01 | 8.00 |
| C | 2.19% | 7.23 (6.92 to 7.61) | 3.00 (1.75 to 3.96) |

This is for 0.345% random mismatch per ring, the brackets are for 0.24% to
0.44%.

![how often each bit is called](sim/spice/gono/release_bits.png)

- The wires decide most of Arm A. Sorting its rings by extracted capacitance
  gives the same eight bits as the full simulation.
- Placing by hand isn't enough. The spread drops to about a third but the
  bits are nearly as easy to call.
  Its bits, `11010110`, come out the same at ss, tt and ff.
- Using one macro sixteen times works.
- A prediction is only good for one layout. Arm A's cells didn't move
  between the two builds, only the wires did, and two bits flipped:
  `01101000` on the baseline, `11100000` on the release build.
- It can also be brought down after the count. On the baseline, pairing rings
  of similar speed takes a reader from 7.21 to 5.38, and subtracting the
  predicted part takes it to 5.09.

**Correction, 19 December 2026.** Older versions said 7.99 for Arm A. The
mismatch I used, 0.062%, was 5.6 times too small. Details are in section 3
of the [paper](docs/paper/SILICON_paper.pdf).

## Tried on a real chip

There already is a ring-oscillator PUF on an older shuttle, Tiny Tapeout TT07.
From its public files it looks like for most challenges its two counters tie
and it gives back its previous answer. I archived that prediction first
([DOI](https://doi.org/10.5281/zenodo.25575461)) and then read a chip, on 24
December 2026.

![predicted and measured, five outputs](docs/figures/paper_tt07.png)

- All 430 sure predictions that could be tested were right. For 415 of them
  the prediction was "keeps the old bit", and a PUF that compares speeds would
  get every one of those wrong.
- Of the less sure ones 633 of 697 were right.
- For 225 of the 256 challenges the output never changed, in 1055 reads.

What was wrong and what couldn't be tested is in
[extraction/README.md](extraction/README.md).

## Limits

- nothing is measured on my own chip yet, and TT07 only tests how I read the
  files, not the frequencies above
- a second extractor (magic) flips two of Arm A's eight bits, so the
  preregistered test only scores pairs both agree on
  ([amendment](docs/phaseG_prereg_amendment_2.md))
- eight bits per arm is small

## Running it

```sh
make                                                # RTL testbenches, needs iverilog
cd sim/spice/gono
python3 predictable_bits.py --rc rc_validation_3arm.csv \
    --par ../../../dualarm/build_armc/dualarm_par_out.txt   # Arm A
python3 verify_predictability.py                    # rechecks it from the raw files
```

Only the Python standard library is needed. The SPICE side is in
[REPRODUCIBILITY.md](REPRODUCIBILITY.md).

## Folders

    src/         what Tiny Tapeout builds
    test/ tb/    cocotb tests and testbenches
    chip/        placement, tapeout records, frozen predictions
    dualarm/     build_armc is the chip, build_current the baseline
    macro/       the Arm B macro
    sim/         SPICE decks, logs, analysis
    extraction/  two PUFs on Tiny Tapeout TT07, read from their public files
    firmware/    scripts for measuring the chips
    docs/        paper, datasheet, notes

More: [paper](docs/paper/SILICON_paper.pdf), [signoff](SIGNOFF.md),
[predictions](chip/PREDICTIONS.json), [TT07 predictions](extraction/README.md),
[docs](docs/README.md).

Apache 2.0, see [LICENSE](LICENSE). To cite it use DOI
[10.5281/zenodo.25575460](https://doi.org/10.5281/zenodo.25575460) or
[CITATION.cff](CITATION.cff).
