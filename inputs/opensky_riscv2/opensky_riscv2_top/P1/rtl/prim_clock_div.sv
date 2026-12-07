// opensky_riscv2 technology binding of the OpenTitan abstract primitives the pool IPs instantiate
// (upstream generates them with FuseSoC primgen). Design copy of the CBflow generic binding
// (ip_pool/recipes/ot_prim/cbf_ot_prim_abstract.svh: prim_<x> -> prim_generic_<x>, ports and
// parameters from OpenTitan earlgrey_1.0.0, explicit net / parameter types), one unit per file.
// Copyright lowRISC contributors (OpenTitan project) for the copied headers; CBflow for the glue.
// Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module prim_clock_div

#(

  parameter int unsigned Divisor = 2,
  parameter logic ResetValue = 0

) (
  input wire clk_i,
  input wire rst_ni,
  input wire step_down_req_i, // step down divisor by 2x
  output logic step_down_ack_o, // step down acknowledge
  input wire test_en_i,
  output logic clk_o
);

  if (1) begin : gen_generic
    prim_generic_clock_div #(
      .Divisor(Divisor),
      .ResetValue(ResetValue)
    ) u_impl_generic (
      .*
    );

  end

endmodule

`default_nettype wire
