// opensky_riscv2 technology binding of the OpenTitan abstract primitives the pool IPs instantiate
// (upstream generates them with FuseSoC primgen). Design copy of the CBflow generic binding
// (ip_pool/recipes/ot_prim/cbf_ot_prim_abstract.svh: prim_<x> -> prim_generic_<x>, ports and
// parameters from OpenTitan earlgrey_1.0.0, explicit net / parameter types), one unit per file.
// Copyright lowRISC contributors (OpenTitan project) for the copied headers; CBflow for the glue.
// Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module prim_pad_attr
import prim_pad_wrapper_pkg::*;
#(

  parameter pad_type_e PadType = BidirStd // currently ignored in the generic model

) (
  output pad_attr_t attr_warl_o
);

  if (1) begin : gen_generic
    prim_generic_pad_attr #(
      .PadType(PadType)
    ) u_impl_generic (
      .*
    );

  end

endmodule

`default_nettype wire
