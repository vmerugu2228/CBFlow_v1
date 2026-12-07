// opensky_riscv2: pulp_clock_gating (apb_adv_timer) bound to the sky130 ICG.
`default_nettype none

// pulp_clock_gating — the pre-tc_ PULP clock-gate name apb_adv_timer instantiates
// (tech_cells_generic src/deprecated/pulp_clk_cells.sv, not in the pool) -> sky130 ICG.
module pulp_clock_gating (
  input  wire  clk_i,
  input  wire  en_i,
  input  wire  test_en_i,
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
endmodule

`default_nettype wire
