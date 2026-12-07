// opensky_riscv2 technology binding of the PULP tech_cells_generic clock cells (design copy of
// ip_pool/common/tech_cells_generic/v0.2.14/rtl/src/rtl/tc_clk.sv, listed in the spec under
// ips[].overrides; the pool file is not edited). tech_cells_generic is the behavioural model a
// target replaces: tc_clk_gating is bound to the sky130 ICG (sky130_fd_sc_hd__dlclkp_1) and
// tc_clk_mux2 to sky130_fd_sc_hd__mux2_1, as prim_clock_gating; the other cells are as upstream.
// Copyright 2019 ETH Zurich and University of Bologna (upstream cells); CBflow for the binding.
// Licensed under the Solderpad Hardware License, Version 0.51.
// SPDX-License-Identifier: SHL-0.51

// compiled after pool IPs that set a timescale (ef_qspi_xip_ctrl): match it (TIMESCALEMOD)
`timescale 1ns/1ps

`ifdef VERILATOR
 `ifndef OSR2_ICG_BEHAV
  `define OSR2_ICG_BEHAV
 `endif
`endif

module tc_clk_and2 (
  input  logic clk0_i,
  input  logic clk1_i,
  output logic clk_o
);

  assign clk_o = clk0_i & clk1_i;

endmodule

module tc_clk_buffer (
  input  logic clk_i,
  output logic clk_o
);

  assign clk_o = clk_i;

endmodule

// Integrated clock-gating cell -> sky130_fd_sc_hd__dlclkp_1 (GATE latched while CLK is low,
// GCLK = CLK & latched GATE); test_en_i forces the clock on.
module tc_clk_gating #(
  parameter bit IS_FUNCTIONAL = 1'b1 // gates of clk_int_div / clk_mux_glitch_free are functional
)(
   input  logic clk_i,
   input  logic en_i,
   input  logic test_en_i,
   output logic clk_o
);

`ifdef CBFLOW_CDC
  // CDC: the gated clock is clk_i gated by an enable of its own domain, i.e. the clk_i domain;
  // opencdc does not propagate a clock through the latch + AND, so the clock passes through.
  logic unused_en;
  assign unused_en = en_i ^ test_en_i;
  assign clk_o = clk_i;
`elsif OSR2_ICG_BEHAV
  // Simulation (Verilator: the sky130 cell model is UDP-based): the upstream behavioural ICG.
  logic clk_en;
  /* verilator lint_off COMBDLY */
  always_latch begin
    if (clk_i == 1'b0) clk_en <= en_i | test_en_i;
  end
  /* verilator lint_on COMBDLY */
  assign clk_o = clk_i & clk_en;
`else
  sky130_fd_sc_hd__dlclkp_1 u_icg (
    .CLK  (clk_i),
    .GATE (en_i | test_en_i),
    .GCLK (clk_o)
  );
`endif

  logic unused_param;
  assign unused_param = IS_FUNCTIONAL;

endmodule

module tc_clk_inverter (
  input  logic clk_i,
  output logic clk_o
);

  assign clk_o = ~clk_i;

endmodule

// Clock mux for quasi-static switching (not glitch free: clk_mux_glitch_free wraps it)
// -> sky130_fd_sc_hd__mux2_1 so synthesis keeps one cell on the clock path.
module tc_clk_mux2 (
  input  logic clk0_i,
  input  logic clk1_i,
  input  logic clk_sel_i,
  output logic clk_o
);

`ifdef CBFLOW_CDC
  assign clk_o = (clk_sel_i) ? clk1_i : clk0_i;
`elsif OSR2_ICG_BEHAV
  assign clk_o = (clk_sel_i) ? clk1_i : clk0_i;
`else
  sky130_fd_sc_hd__mux2_1 u_mux (
    .A0 (clk0_i),
    .A1 (clk1_i),
    .S  (clk_sel_i),
    .X  (clk_o)
  );
`endif

endmodule

module tc_clk_xor2 (
  input  logic clk0_i,
  input  logic clk1_i,
  output logic clk_o
);

  assign clk_o = clk0_i ^ clk1_i;

endmodule

module tc_clk_or2 (
  input logic clk0_i,
  input logic clk1_i,
  output logic clk_o
);

  assign clk_o = clk0_i | clk1_i;

endmodule

`ifndef SYNTHESIS
module tc_clk_delay #(
  parameter int unsigned Delay = 300ps
) (
  input  logic in_i,
  output logic out_o
);

// pragma translate_off
`ifndef VERILATOR
  assign #(Delay) out_o = in_i;
`endif
// pragma translate_on

endmodule
`endif
