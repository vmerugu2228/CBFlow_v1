// opensky_riscv2 technology binding of the OpenTitan abstract primitives the pool IPs instantiate
// (upstream generates them with FuseSoC primgen). Design copy of the CBflow generic binding
// (ip_pool/recipes/ot_prim/cbf_ot_prim_abstract.svh: prim_<x> -> prim_generic_<x>, ports and
// parameters from OpenTitan earlgrey_1.0.0, explicit net / parameter types), one unit per file.
// Copyright lowRISC contributors (OpenTitan project) for the copied headers; CBflow for the glue.
// Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module prim_pad_wrapper
import prim_pad_wrapper_pkg::*;
#(

  // These parameters are ignored in this model.
  parameter pad_type_e PadType = BidirStd,
  parameter scan_role_e ScanRole = NoScan

) (
  // This is only used for scanmode (not used in generic models)
  input              wire clk_scan_i,
  input              wire scanmode_i,
  // Power sequencing signals (not used in generic models)
  input wire pad_pok_t    pok_i,
  // Main Pad signals
  inout wire         inout_io, // bidirectional pad
  output logic       in_o,     // input data
  output logic       in_raw_o, // uninverted output data
  input              wire ie_i,     // input enable
  input              wire out_i,    // output data
  input              wire oe_i,     // output enable
  input wire pad_attr_t   attr_i    // additional pad attributes
);

  if (1) begin : gen_generic
    prim_generic_pad_wrapper #(
      .PadType(PadType),
      .ScanRole(ScanRole)
    ) u_impl_generic (
      .*
    );

  end

endmodule

`default_nettype wire
