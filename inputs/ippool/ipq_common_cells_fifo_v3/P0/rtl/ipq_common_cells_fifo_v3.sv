// ipq_common_cells_fifo_v3 — CBflow IP-pool qualification block (project ippool)
// Wraps pool IP common_cells fifo_v3 (32 x 8 bit) with flat ports so the IP runs
// through RTL_SPEC -> RTL_LINT -> SYNTH as a CBflow block.
module ipq_common_cells_fifo_v3 (
    input  logic       clk_i,
    input  logic       rst_ni,
    input  logic       flush_i,
    input  logic       testmode_i,
    output logic       full_o,
    output logic       empty_o,
    output logic [4:0] usage_o,
    input  logic [7:0] data_i,
    input  logic       push_i,
    output logic [7:0] data_o,
    input  logic       pop_i
);
    fifo_v3 #(
        .FALL_THROUGH(1'b0),
        .DATA_WIDTH  (8),
        .DEPTH       (32)
    ) u_fifo (
        .clk_i, .rst_ni, .flush_i, .testmode_i,
        .full_o, .empty_o, .usage_o,
        .data_i, .push_i, .data_o, .pop_i
    );
endmodule
