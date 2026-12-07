// opensky_riscv2 technology binding of the OpenTitan abstract primitives the pool IPs instantiate
// (upstream generates them with FuseSoC primgen). Design copy of the CBflow generic binding
// (ip_pool/recipes/ot_prim/cbf_ot_prim_abstract.svh: prim_<x> -> prim_generic_<x>, ports and
// parameters from OpenTitan earlgrey_1.0.0, explicit net / parameter types), one unit per file.
// Copyright lowRISC contributors (OpenTitan project) for the copied headers; CBflow for the glue.
// Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module prim_usb_diff_rx

#(

  parameter int CalibW = 32

) (
  inout              wire input_pi,      // differential input
  inout              wire input_ni,      // differential input
  input              wire input_en_i,    // input buffer enable
  input              wire core_pok_h_i,  // core power indication at VCC level
  input              wire pullup_p_en_i, // pullup enable for P
  input              wire pullup_n_en_i, // pullup enable for N
  input wire [CalibW-1:0] calibration_i, // calibration input
  output logic       usb_diff_rx_obs_o, // observability output
  output logic       input_o        // output of differential input buffer
);

  if (1) begin : gen_generic
    prim_generic_usb_diff_rx #(
      .CalibW(CalibW)
    ) u_impl_generic (
      .*
    );

  end

endmodule

`default_nettype wire
