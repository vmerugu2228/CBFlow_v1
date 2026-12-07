// opensky_riscv2 technology binding of the OpenTitan abstract primitives the pool IPs instantiate
// (upstream generates them with FuseSoC primgen). Design copy of the CBflow generic binding
// (ip_pool/recipes/ot_prim/cbf_ot_prim_abstract.svh: prim_<x> -> prim_generic_<x>, ports and
// parameters from OpenTitan earlgrey_1.0.0, explicit net / parameter types), one unit per file.
// Copyright lowRISC contributors (OpenTitan project) for the copied headers; CBflow for the glue.
// Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module prim_rom
import prim_rom_pkg::*;
#(

  parameter  int Width       = 32,
  parameter  int Depth       = 2048, // 8kB default
  parameter string MemInitFile = "", // VMEM file to initialize the memory with

  localparam int Aw          = $clog2(Depth)

) (
  input  wire logic             clk_i,
  input  wire logic             req_i,
  input  wire logic [Aw-1:0]    addr_i,
  output logic [Width-1:0] rdata_o,
  input wire rom_cfg_t          cfg_i
);

  if (1) begin : gen_generic
    prim_generic_rom #(
      .Depth(Depth),
      .MemInitFile(MemInitFile),
      .Width(Width)
    ) u_impl_generic (
      .*
    );

  end

endmodule

`default_nettype wire
