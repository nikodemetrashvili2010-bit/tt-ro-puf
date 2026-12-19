// SPDX-FileCopyrightText: 2026 Nikoloz Demetrashvili
// SPDX-License-Identifier: Apache-2.0
`timescale 1ps/1ps
// prints, around the first three starts, what the counter reset and
// the state do. Compile next to the testbench with a second top:
//   iverilog -g2012 -s tb_tt_um_ro_puf -s probe ...
module probe;
  wire [1:0] st   = tb_tt_um_ro_puf.dut.u_puf.u_core.state;
  wire       crst = tb_tt_um_ro_puf.dut.u_puf.u_core.cnt_rst_n;
  wire       enw  = tb_tt_um_ro_puf.dut.u_puf.u_core.en_window;
  integer n = 0;
  always @(negedge crst) if (n < 3)
    $display("PROBE %0t cnt_rst_n falls  state=%0d en_window=%b",
             $time, st, enw);
  always @(posedge crst) if (n < 3) begin
    $display("PROBE %0t cnt_rst_n rises  state(before edge settles)=%0d",
             $time, st);
    #1 $display("PROBE %0t   one ps later state=%0d en_window=%b",
                $time, st, enw);
  end
  always @(st) if (n < 3) $display("PROBE %0t state -> %0d", $time, st);
  always @(posedge enw) if (n < 3) begin
    $display("PROBE %0t en_window rises, cnt_rst_n=%b", $time, crst);
    n = n + 1;
  end
endmodule
