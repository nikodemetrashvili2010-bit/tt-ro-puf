#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
# SPDX-License-Identifier: Apache-2.0
"""Flip one register bit and see what the chip does next."""
import collections
import csv
import os
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
RTL = ["src/ro_macro_sim.v", "src/ro_armc_sim.v", "src/ro_puf_core.v",
       "src/ro_puf.v", "test/ro_macro_hard_sim.v", "src/tt_um_ro_puf.v"]
CORE = "dut.u_puf.u_core."
# name, path, width
REGS = [("reset_sync", "dut.reset_sync", 2), ("ui_meta", "dut.ui_meta", 11),
        ("ui_sync", "dut.ui_sync", 11),
        ("start_sync_d", "dut.start_sync_d", 1)]
REGS += [(name, CORE + name, width) for name, width in (
    ("en_window", 1), ("wtimer", 16), ("active_sel", 6), ("state", 2),
    ("settle_timer", 3), ("stable_samples", 2), ("count_latched", 16),
    ("cnt_meta", 17), ("cnt_sync", 17), ("cnt_sync_prev", 17), ("done", 1),
    ("overflow", 1), ("wrapped", 1))]
REGS += [("ripple", CORE + "g_ripple[%d].q" % b, 1) for b in range(16)]
PHASES = ["idle", "run", "settle", "held"]
WINDOW = 256
LONG_WAIT = 70000     # clocks, past one wrap of the 16 bit window timer

BITS = []            # (group, bit label, path, mask)
for name, path, width in REGS:
    for b in range(width):
        label = "%s[%d]" % (name, b) if width > 1 else (
            path.split("u_core.")[-1] if name == "ripple" else name)
        BITS.append((name, label, path, 1 << b))

TB = r"""`timescale 1ps/1ps
module tb_upset;
  reg [7:0] ui_in = 0, uio_in = 0;
  wire [7:0] uo_out, uio_out, uio_oe;
  reg ena = 1, clk = 0, rst_n = 0;
  tt_um_nikodemetrashvili20_ro_puf dut (.ui_in(ui_in), .uo_out(uo_out),
    .uio_in(uio_in), .uio_out(uio_out), .uio_oe(uio_oe), .ena(ena),
    .clk(clk), .rst_n(rst_n));
  always #10000 clk = ~clk;

  integer inj, phase, meas = 0, guard, saw_low, high, timeout;
  integer max_en = 0, n, injected = 0, glimit, still;
  reg [15:0] count;
  reg [31:0] tmp;
  reg armed = 0;

  // how many of the 48 ring enables are high at once
  wire [47:0] en;
  genvar i;
  generate for (i = 0; i < 16; i = i + 1) begin : g_en
    assign en[i]      = dut.u_puf.u_core.g_ro_bank[i].u_ro.en;
    assign en[16 + i] = dut.armb_en[i];
    assign en[32 + i] = dut.u_puf.u_core.g_armc[i].u_roc.en;
  end endgenerate
  always @(en) begin
    n = $countones(en);
    if (n > max_en) max_en = n;
  end

  function [7:0] word(input integer arm, input integer idx,
                      input integer hi, input integer strt);
    word = (strt & 1) | ((arm & 1) << 1) | ((idx & 15) << 2)
         | ((hi & 1) << 6) | (((arm >> 1) & 1) << 7);
  endfunction

  task flip;
    begin
      case (inj)
%(cases)s
        default: ;
      endcase
      injected = 1;
    end
  endtask

  task measure(input integer arm, input integer idx);
    begin
      meas = meas + 1;
      @(negedge clk) ui_in = word(arm, idx, 0, 0);
      repeat (3) @(posedge clk);
      if (meas == 2 && phase == 0) begin #5000; flip; end
      @(negedge clk) ui_in = word(arm, idx, 0, 1);
      repeat (3) @(posedge clk);
      @(negedge clk) ui_in = word(arm, idx, 0, 0);
      guard = 0; saw_low = 0; high = 0;
      while ((!saw_low || !uio_out[0])
             && guard < (meas == 2 ? glimit : %(window)d + 64)) begin
        @(posedge clk); #1;
        guard = guard + 1;
        if (!uio_out[0]) saw_low = 1;
        if (uio_out[5]) high = high + 1;
        if (meas == 2 && phase == 1 && high == 100 && !injected)
          begin #5000; flip; end
        if (meas == 2 && phase == 2 && saw_low && high > 0 && !uio_out[5]
            && !armed) begin
          armed = 1;
          @(posedge clk); #5000; flip;
        end
      end
      timeout = !(saw_low && uio_out[0] === 1'b1);
      still = uio_out[5];
      if (meas == 2 && phase == 3) begin @(posedge clk); #5000; flip; end
      repeat (3) @(posedge clk);
      @(negedge clk) count[7:0] = uo_out;
      @(negedge clk) ui_in = word(arm, idx, 1, 0);
      repeat (3) @(posedge clk);
      @(negedge clk) count[15:8] = uo_out;
      ui_in = word(arm, idx, 0, 0);
      $display("R%%0d %%0d %%0d %%0d %%0d %%0d", meas, count, timeout, high,
               uio_out[4], still);
    end
  endtask

  initial begin
    if (!$value$plusargs("inj=%%d", inj)) inj = -1;
    if (!$value$plusargs("phase=%%d", phase)) phase = -1;
    if (!$value$plusargs("wait=%%d", glimit)) glimit = %(window)d + 64;
    uio_in = 8'b0;                 // window select 0, 256 cycles
    repeat (4) @(posedge clk);
    @(negedge clk) rst_n = 1;
    repeat (4) @(posedge clk);
    measure(0, 3);
    measure(2, 9);
    measure(0, 12);
    @(negedge clk) rst_n = 0;
    repeat (2) @(posedge clk);
    @(negedge clk) rst_n = 1;
    repeat (4) @(posedge clk);
    measure(2, 2);
    $display("E %%0d %%0d", max_en, injected);
    $finish;
  end
endmodule
"""


def testbench():
    cases = []
    for k, (_, _, path, mask) in enumerate(BITS):
        cases.append("        %d: begin tmp = %s; force %s = tmp ^ %d; "
                     "release %s; end" % (k, path, path, mask, path))
    return TB % {"cases": "\n".join(cases), "window": WINDOW}


def run(vvp_file, inj, phase, wait=WINDOW + 64):
    out = subprocess.run(["vvp", "-n", vvp_file, "+inj=%d" % inj,
                          "+phase=%d" % phase, "+wait=%d" % wait],
                         capture_output=True, text=True, timeout=300).stdout
    r = {}
    for line in out.splitlines():
        t = line.split()
        if t and t[0][0] == "R" and t[0][1:].isdigit():
            r[int(t[0][1:])] = tuple(int(x) for x in t[1:])
        elif t and t[0] == "E":
            r["max_en"], r["injected"] = int(t[1]), int(t[2])
    if len(r) != 6:
        raise SystemExit("run %d/%d did not finish:\n%s" % (inj, phase, out))
    return r


def verdict(r, ref):
    def reading(m):
        count, timeout = r[m][:2]
        if timeout:
            return "no done"
        return "right" if abs(count - ref[m][0]) <= 1 else "wrong"
    return reading(2), reading(3), r[3][3], reading(4), r[4][3]


def main():
    with tempfile.TemporaryDirectory() as d:
        tb = os.path.join(d, "tb_upset.v")
        open(tb, "w").write(testbench())
        vvp = os.path.join(d, "upset.vvp")
        r = subprocess.run(["iverilog", "-g2012", "-o", vvp] +
                           [os.path.join(ROOT, f) for f in RTL] + [tb],
                           capture_output=True, text=True)
        noise = "procedural continuous assignments are not yet fully"
        left = [x for x in r.stderr.splitlines() if noise not in x]
        if r.returncode or left:
            raise SystemExit("\n".join(left) or "iverilog failed")
        ref = run(vvp, -1, -1)
        again = run(vvp, -1, -1)
        assert ref == again and ref["injected"] == 0, (ref, again)
        assert not any(ref[m][1] or ref[m][3] for m in (1, 2, 3, 4)), ref
        assert all(ref[m][2] == WINDOW for m in (1, 2, 3, 4)), ref
        print("clean run: counts %s, window %d clocks each, one enable at "
              "most: %s" % ([ref[m][0] for m in (1, 2, 3, 4)], WINDOW,
                            ref["max_en"] == 1))
        rows, late = [], []
        for k, (group, label, _, _) in enumerate(BITS):
            for p, pname in enumerate(PHASES):
                r = run(vvp, k, p)
                assert r["injected"] == 1, (label, pname)
                assert r[1] == ref[1], (label, pname, r[1])
                row = (group, label, pname) + verdict(r, ref) + (
                    r[2][2], r["max_en"])
                rows.append(row)
                if row[3] == "no done":
                    # nobody restarts it: does the window ever close
                    w = run(vvp, k, p, LONG_WAIT)
                    assert not w[3][1] and abs(w[3][0] - ref[3][0]) <= 1
                    late.append((label, pname, w[2][1], w[2][2], w[2][4]))
    print("register bits %d, runs %d" % (len(BITS), len(rows)))
    tab = collections.Counter((row[2], row[3]) for row in rows)
    print("\nthe reading that was hit, by when:")
    for pname in PHASES:
        print("  %-7s right %3d  wrong %3d  no done %3d" % (
            pname, tab[(pname, "right")], tab[(pname, "wrong")],
            tab[(pname, "no done")]))
    nxt = collections.Counter(row[4] for row in rows)
    print("the next reading, no reset: %s" % dict(nxt))
    stuck = sorted({row[1] for row in rows if row[5]})
    print("overflow flag left set after the next reading: %d runs, bits %s"
          % (sum(1 for row in rows if row[5]), stuck))
    after = collections.Counter((row[6], row[7]) for row in rows)
    print("after a reset (reading, flag): %s" % dict(after))
    print("most ring enables high at once in any run: %d"
          % max(row[9] for row in rows))
    print("longest window in a hit reading: %d clocks (asked for %d)"
          % (max(row[8] for row in rows), WINDOW))
    print("no done in time, then left alone for %d clocks:" % LONG_WAIT)
    for label, pname, timeout, high, still in late:
        what = ("ring still running" if still else
                "window closed after %d clocks, %s" % (
                    high, "no done" if timeout else "done came late"))
        print("  %-14s %-7s %s" % (label, pname, what))
    bad = [row for row in rows if row[4] != "right"]
    for row in bad:
        print("  next reading %s: %s at %s" % (row[4], row[1], row[2]))
    print("\nby register, runs where the hit reading was not right:")
    by = collections.defaultdict(lambda: [0, 0])
    for row in rows:
        by[row[0]][0] += 1
        by[row[0]][1] += row[3] != "right"
    for name in [x[0] for x in REGS[:17]] + ["ripple"]:
        print("  %-15s %3d of %3d" % (name, by[name][1], by[name][0]))
    if "--csv" in sys.argv:
        with open(sys.argv[sys.argv.index("--csv") + 1], "w",
                  newline="") as h:
            w = csv.writer(h, lineterminator="\n")
            w.writerow(["register", "bit", "when", "hit_reading",
                        "next_reading", "flag_after_next", "after_reset",
                        "flag_after_reset", "window_clocks", "max_enables"])
            w.writerows(rows)
    ok = (not bad and max(row[9] for row in rows) <= 1
          and all(row[6] == "right" and row[7] == 0 for row in rows))
    print("\n%s" % ("a new start always reads right, a reset always clears"
                    if ok else "LOOK AT THE LINES ABOVE"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
