# Tests

cocotb tests for the three-arm chip in `../src`. The rings are behavioral
models here: `ro_macro_sim.v` for Arm A, `ro_macro_hard_sim.v` for Arm B,
`ro_armc_sim.v` for Arm C.

- `test.py`: all 48 selections, both bytes, the windows, restart, reset and
  deselect
- `test_e2.py`: the 21 rows of `../chip/e2_tb_plan.csv`, RTL only

```sh
python -m pip install -r requirements.txt
make clean && make            # test.py
make clean && make E2=yes     # test_e2.py
```

The gate-level run covers Arm B only. Arms A and C are zero-delay loops in
sky130's gate models, so simulated time would stop. Tiny Tapeout's workflow
runs it. To do it yourself copy the netlist to `gate_level_netlist.v`, set
`PDK_ROOT`, and:

```sh
make clean && make GATES=yes
```
