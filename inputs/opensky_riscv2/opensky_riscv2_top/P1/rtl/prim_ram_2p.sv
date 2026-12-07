// opensky_riscv2 technology binding of the OpenTitan abstract primitives the pool IPs instantiate
// (upstream generates them with FuseSoC primgen). Design copy of the CBflow generic binding
// (ip_pool/recipes/ot_prim/cbf_ot_prim_abstract.svh: prim_<x> -> prim_generic_<x>, ports and
// parameters from OpenTitan earlgrey_1.0.0, explicit net / parameter types), one unit per file.
// Copyright lowRISC contributors (OpenTitan project) for the copied headers; CBflow for the glue.
// Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
`default_nettype none

module prim_ram_2p
import prim_ram_2p_pkg::*;
#(

  parameter  int Width           = 32, // bit
  parameter  int Depth           = 128,
  parameter  int DataBitsPerMask = 1, // Number of data bits per bit of write mask
  parameter string MemInitFile     = "", // VMEM file to initialize the memory with

  localparam int Aw              = $clog2(Depth)  // derived parameter

) (
  input wire clk_a_i,
  input wire clk_b_i,

  input                    wire a_req_i,
  input                    wire a_write_i,
  input        wire [Aw-1:0]    a_addr_i,
  input        wire [Width-1:0] a_wdata_i,
  input  wire logic [Width-1:0] a_wmask_i,
  output logic [Width-1:0] a_rdata_o,


  input                    wire b_req_i,
  input                    wire b_write_i,
  input        wire [Aw-1:0]    b_addr_i,
  input        wire [Width-1:0] b_wdata_i,
  input  wire logic [Width-1:0] b_wmask_i,
  output logic [Width-1:0] b_rdata_o,

  input wire ram_2p_cfg_t       cfg_i
);

  if (1) begin : gen_generic
    prim_generic_ram_2p #(
      .DataBitsPerMask(DataBitsPerMask),
      .Depth(Depth),
      .MemInitFile(MemInitFile),
      .Width(Width)
    ) u_impl_generic (
      .*
    );

  end

endmodule

`default_nettype wire
