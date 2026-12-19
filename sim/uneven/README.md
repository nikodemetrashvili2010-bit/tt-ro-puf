# Uneven silicon

Runs where every cell or transistor gets its own error. Not in CI, they need
ngspice, the PDK and minutes to hours.

| question | answer |
|---|---|
| random mismatch of one ring | 0.24% to 0.44% |
| does it change with supply and heat | 0.67 to 1.67 times |
| one register bit flips | the next start reads right, 564 of 564 |
| hold, when cells speed up differently | no failure in 20000 dies up to 20% a cell |
| the last pulse, every transistor off | the count moves by one, 113 decks |

## Why 0.062% was wrong

`sim/spice/mc/` gives 0.345% from run to run. I divided that by the square
root of 31, thinking all transistors of one kind share a draw in a run. They
don't (`pdk_switch.py`):

- 200 identical inverters in one deck get 200 different thresholds
- the same ring twice in one deck reads 0.09% to 0.66% apart

So 0.345% was already one ring. Two reruns gave 0.365% and 0.438%. A second
method, `vt_mm.py`, puts an offset on each of the 68 transistors of one Arm A
ring and gives 0.237% over 40 dies (0.194% to 0.305%), from thresholds alone.

## Running it

PDK: `sky130_fd_pr` at `403964dc`, `sky130_fd_sc_hd` at `5a42fd01`, every
`cells/*/*.spice` joined into one file. ngspice 42.

    export PDK_ROOT=/path/to/pdks
    python3 vt_mm.py --selftest
    python3 vt_mm.py bits 0.237 0.345 0.438
    python3 vt_mm.py run vt_mm.csv 0,-1,-2,1-12       # about 50 minutes
    python3 mm_sum.py mm_ff_log.txt mm_ss_log.txt

- `vt_mm.py`, `vt_mm.csv`: one ring, an offset on every transistor
- `pdk_switch.py`: what the PDK's mismatch switch does
- `upset.py`: flips every register bit in the RTL at four moments
- `hold_mc.py`, `hold/`: hold with every cell at its own speed
- `mm_deck.py`, `mm_run.py`, `mm_sum.py`: the last pulse before a stop
- `reset_probe.v`: when the counter clear moves
