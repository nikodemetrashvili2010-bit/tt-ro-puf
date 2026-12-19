# The Arm B macro

One ring hardened into a fixed layout. The chip uses sixteen copies.

- `ro_macro.v` is the ring, `ro_macro_hard.v` the wrapper that gets hardened
- `config.json` is the LibreLane config, power pins on met4, no clock
- `romacro_final/` is the finished build, all checks clean. What is known
  about that run is in [PROVENANCE.md](romacro_final/PROVENANCE.md)

It runs at 566.05 MHz with the full RC network and 570.62 lumped, in
simulation. The sixteen copies with their own routes are within 0.0033%.
