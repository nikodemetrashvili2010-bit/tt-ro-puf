# Testbenches

Verilog testbenches for `src/`, run with Icarus from the top of the repo. The
rings are behavioral models.

- `make core`: `tb_ro_puf_core.v`, the measurement core
- `make`: `tb_ro_puf.v`, the core with all three arms
- `make tt`: `tb_tt_um_ro_puf.v`, the Tiny Tapeout wrapper
- `make check`: all three

They go through every ring, check the window length and that only one ring is
ever on, and exit nonzero on a failure.
