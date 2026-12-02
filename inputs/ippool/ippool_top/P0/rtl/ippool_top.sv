// ippool_top — container top of the CBflow IP-pool qualification project (never implemented)
module ippool_top (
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
    ipq_common_cells_fifo_v3 u_ipq_common_cells_fifo_v3 (.*);
endmodule
