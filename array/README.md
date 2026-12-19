# Arm B on its own

Sixteen copies of the hardened macro on a 4x4 grid, as a separate test build.
The real chip is in `dualarm/`.

- `gen_array.py` writes the RTL and the LibreLane config
- `pdnfix4_final/` is the finished build. DRC, XOR, LVS, antenna and power
  grid are clean, with one max-slew violation at the slow corner
- `met4only_debug/` is from working out how to power the macros with met4
  alone. Its files come from different steps, so don't compare them
