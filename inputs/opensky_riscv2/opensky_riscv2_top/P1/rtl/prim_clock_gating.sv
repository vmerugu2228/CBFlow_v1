// opensky_riscv2 technology binding of the OpenTitan abstract primitives the pool IPs instantiate
// (upstream generates them with FuseSoC primgen). Design copy of the CBflow generic binding
// (ip_pool/recipes/ot_prim/cbf_ot_prim_abstract.svh: prim_<x> -> prim_generic_<x>, ports and
// parameters from OpenTitan earlgrey_1.0.0, explicit net / parameter types), one unit per file.
// prim_clock_gating is bound to the sky130 ICG (sky130_fd_sc_hd__dlclkp_1).
// Copyright lowRISC contributors (OpenTitan project) for the copied headers; CBflow for the glue.
// Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
`default_nettype none

// prim_clock_gating -> sky130 integrated clock gate (latch + AND, glitch-free):
// sky130_fd_sc_hd__dlclkp_1 (GATE latched while CLK is low, GCLK = CLK & latched GATE).
// test_en_i forces the clock on (scan), as prim_generic_clock_gating does.
module prim_clock_gating

#(

  parameter bit NoFpgaGate = 1'b0, // this parameter has no function in the sky130 binding
  parameter bit FpgaBufGlobal = 1'b1 // this parameter has no function in the sky130 binding

) (
  input wire        clk_i,
  input wire        en_i,
  input wire        test_en_i,
  output logic clk_o
);

`ifdef VERILATOR
 `ifndef OSR2_ICG_BEHAV
  `define OSR2_ICG_BEHAV
 `endif
`endif
`ifdef CBFLOW_CDC
  // CDC: the gated clock is clk_i gated by an enable of its own domain, i.e. the clk_i domain;
  // opencdc does not propagate a clock through the latch + AND, so the clock passes through.
  logic unused_en;
  assign unused_en = en_i ^ test_en_i;
  assign clk_o = clk_i;
`elsif OSR2_ICG_BEHAV
  // Simulation (Verilator: the sky130 cell model is UDP-based): behavioural ICG.
  // Same function: enable latched while clk_i is low, gated clock = clk_i & latched enable.
  logic en_latched;
  always_latch begin
    if (!clk_i) en_latched = en_i | test_en_i;
  end
  assign clk_o = clk_i & en_latched;
`else
  sky130_fd_sc_hd__dlclkp_1 u_icg (
    .CLK  (clk_i),
    .GATE (en_i | test_en_i),
    .GCLK (clk_o)
  );
`endif

  logic unused_params;
  assign unused_params = NoFpgaGate ^ FpgaBufGlobal;

endmodule

`default_nettype wire
