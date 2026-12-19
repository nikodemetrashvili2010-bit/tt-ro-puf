# Where this macro came from

There is no `commit_id.json` for this build, so this is what its own files
say. `sim/verify_macro_provenance.py` checks it.

## Known

- OpenROAD commit `dcf36133a369abc8f3c5e5738cd4d82e4903c0e0`, from the SPEF
  header
- Run at 14:48:58 on 22 June 2026. The Magic file has timestamp 1782139740,
  two seconds later
- Technology `sky130A`, all cells `sky130_fd_sc_hd`
- 226 instances, 795.763 square microns, nothing unmapped, no synthesis
  errors, no slew, fanout or capacitance violations

## Not recoverable

- the PDK commit
- the LibreLane version and the container image
- if it ran locally or in an action

So the macro can't be rebuilt bit for bit. The GDS, LEF, netlist and SPEF are
all here, and every Arm B number comes from them.
