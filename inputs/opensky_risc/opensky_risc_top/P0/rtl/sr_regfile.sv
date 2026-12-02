// SR-E1 register file: 31 x 32 flip-flops, 2 read ports, 1 write port, write-first.
`default_nettype none

module sr_regfile (
    input  wire logic        clk,
    input  wire logic [4:0]  raddr1,
    input  wire logic [4:0]  raddr2,
    output logic [31:0]      rdata1,
    output logic [31:0]      rdata2,
    input  wire logic        we,
    input  wire logic [4:0]  waddr,
    input  wire logic [31:0] wdata
);
    logic [31:0] regs [1:31];

    always_ff @(posedge clk) begin
        if (we && waddr != 5'd0) regs[waddr] <= wdata;
    end

    always_comb begin
        rdata1 = 32'd0;
        rdata2 = 32'd0;
        if (raddr1 != 5'd0) rdata1 = (we && waddr == raddr1) ? wdata : regs[raddr1];
        if (raddr2 != 5'd0) rdata2 = (we && waddr == raddr2) ? wdata : regs[raddr2];
    end
endmodule

`default_nettype wire
