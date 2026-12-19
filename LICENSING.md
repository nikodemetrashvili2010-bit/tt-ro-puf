# Licensing

Everything I wrote is Apache 2.0, see `LICENSE`. Two things need a note.

**The PDN recipe isn't mine.** `pdn_cfg.tcl` in `dualarm/src/`, `dualarm/`
and `array/` is a changed copy from
[TinyTapeout/tt06-dffram-example](https://github.com/TinyTapeout/tt06-dffram-example),
which got it from OpenLane. Copyright Efabless Corporation, Apache 2.0. Each
copy has the original header and a list of what I changed. I didn't write
down which commit I took it from.

**Some files have no header.** Build outputs are left exactly as the flow
wrote them. `dualarm/src/ro_macro_hard.nl.v` is one of them, its hash is in
`sim/spice/gono/evidence_manifest.json` and adding a comment would break the
check. They are Apache 2.0 too. `sim/verify_macro_provenance.py` checks that
every other source file has a licence line.

The standard cells are `sky130_fd_sc_hd` from the SkyWater PDK, Apache 2.0,
used by reference. The flow is LibreLane and OpenROAD. None of their code is
copied here.
