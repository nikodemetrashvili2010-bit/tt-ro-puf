# Measuring the chips

Written before the chips exist. The pins were checked against the RTL, the
board side still has to be tried on real hardware.

- `measure_puf.py` runs on the Tiny Tapeout demo board (MicroPython, SDK v3).
  It reads all 48 rings in random order, 60 rounds, and prints one CSV row
  per reading
- `analyze_counts.py` runs on a PC, standard library only
- `test_*.py` run in CI, against a fake board
- `cosim/` runs the firmware against the chip's RTL, about half an hour

## Taking a measurement

1. `pip install mpremote`
2. Turn the DIP switches off. Edit the CONFIG block in `measure_puf.py`:
   `CHIP_ID`, `CONDITION`, `MEAS_VDD_V`, `MEAS_CLK_HZ`, `TEMP_METHOD`,
   `MEAS_TEMP_C`. Put in what you measured and not what you set
3. Run it:

       mpremote run measure_puf.py > chip03_room_1v8.csv

   If it stops, the file ends in a `# ERROR:` line and the analyzer refuses
   it
4. Do that for every chip and condition, then:

       python3 analyze_counts.py *.csv \
           --positions ../dualarm/build_armc/dualarm_positions.csv

5. Once per chip, set `CLK_SWEEP_HZ = (48_000_000, 52_000_000)` and run again.
   A ring that the clock pulls will disagree with itself

On another board, drive `uio[1]`, `uio[2]` and `uio[3]` yourself. The chip has
no pulls.

## What the analyzer gives

- mean, spread and repeat noise per chip and condition
- how well Arm A's pattern repeats between chips against Arm B's, from three
  chips up
- uniqueness and bit reliability, enrolled on the first half of the rounds
  and scored on the second
- a warning if a selection pin never reached the chip
- two extra looks, labelled exploratory: drift, and rings pulled by the clock

It won't mix runs that differ by more than 0.1% in clock, 0.02 V or 3 C.

## Good to know

- A ring moves about 1% for 10 mV, so the order is random to spread out
  drift
- The window is 2048 cycles at 50 MHz, 41 us. The fastest simulated ring
  reads 37318 of 65535. A wrap goes in the `overflow` column
- Every ring is started twice. `count` is the second one, `count_first` can
  read one high
- A count of -1 is a timeout and gets skipped
- The script checks the version bytes, 2 and 0x1A, before it starts
- Eight bits per arm means Hamming distance moves in steps of 12.5%. The
  frequencies say more
- If all chips are read on one board, chip and board can't be told apart
- What gets tested is fixed in `chip/PREREGISTRATION.json` and its three
  amendments. Anything else is exploratory
