// opensky_riscv2 technology binding of the OpenTitan abstract primitives the pool IPs instantiate
// (upstream generates them with FuseSoC primgen). Design copy of the CBflow generic binding
// (ip_pool/recipes/ot_prim/cbf_ot_prim_abstract.svh: prim_<x> -> prim_generic_<x>, ports and
// parameters from OpenTitan earlgrey_1.0.0, explicit net / parameter types), one unit per file.
// Copyright lowRISC contributors (OpenTitan project) for the copied headers; CBflow for the glue.
// Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module prim_clock_mux2

#(

  parameter bit NoFpgaBufG = 1'b0 // this parameter serves no function in the generic model

) (
  input        wire clk0_i,
  input        wire clk1_i,
  input        wire sel_i,
  output logic clk_o
);

  if (1) begin : gen_generic
    prim_generic_clock_mux2 #(
      .NoFpgaBufG(NoFpgaBufG)
    ) u_impl_generic (
      .*
    );

  end

endmodule

`default_nettype wire
