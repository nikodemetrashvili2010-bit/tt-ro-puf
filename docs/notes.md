# What happened when

Short version of my working notes. The long ones are in the history, in
[docs/ at cc65fd2](https://github.com/nikodemetrashvili2010-bit/tt-ro-puf/tree/cc65fd2/docs).
Comments in `src/` and `chip/` that say `docs/phase...md` mean those.

**July and August 2026**

- The counter used to be clocked through a gate that could cut the last
  pulse. Now the ring is switched off through its own NAND
- Coupling capacitors were built twice in the first RC decks, 5 to 14% too
  much load. Fixed 30 July
- Tried to mix the two arms on the die, twice. Both times the placer
  stretched one ring into a line, so I kept them apart
- Read two older Tiny Tapeout PUFs from their public files. Both give away
  which wire belongs to which ring
- Picked the third arm, wrote the preregistration

**September**

- Runs 72 to 74 failed at the same step. OpenROAD will not cut a row that
  holds a fixed cell
- Run 75 was the first three-arm GDS, but only 64 of Arm A's 512 cells
  stayed where I put them. Run 76 had 507
- Run 77 named the two cells that pushed them. Fixing Arm A in the power grid
  step held all 512 in run 80
- The flow has no way to keep a group of cells in a region, so Arm C is
  placed cell by cell. Run 83 held all three arms and is the chip
- The selector can add one count after a change of ring. The firmware starts
  twice and keeps the second

**October**

- All 48 paths through the selector checked at three corners, steady and at
  the moment a ring stops
- A second extractor, magic, disagrees on two of Arm A's bits. Second
  amendment to the preregistration
- The chip's RTL ran on a Tang Nano 9K with an ESP32. The protocol worked,
  the jumper wires did not
- Arm B's leftover spread at tt is the solver and not the routes

**November and December**

- Uneven silicon: hold, the last pulse and single flipped bits are fine, see
  [sim/uneven](../sim/uneven/README.md)
- The mismatch was 5.6 times too small. Everything is recalculated
