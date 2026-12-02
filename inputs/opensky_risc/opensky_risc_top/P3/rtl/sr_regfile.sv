// SR-E1 register file: 31 x 32 flip-flops, 2 read ports, 1 write port.
// P3 timing: the write enables arrive one-hot (decoded one stage earlier and
// registered by the core), and the write-first bypass of the read ports takes a
// separate, registered value (the WB result without the CSR read mux, which the
// core keeps off this path by stalling a CSR consumer one cycle).
`default_nettype none

module sr_regfile (
    input  wire logic        clk,
    input  wire logic [4:0]  raddr1,
    input  wire logic [4:0]  raddr2,
    output logic [31:0]      rdata1,
    output logic [31:0]      rdata2,
    input  wire logic [31:1] wsel,          // one-hot write enables (x1..x31)
    input  wire logic [31:0] wdata,
    input  wire logic        byp_v,         // write-first bypass: a write to byp_addr this cycle
    input  wire logic [4:0]  byp_addr,
    input  wire logic [31:0] byp_data
);
    logic [31:0] regs [1:31];

    always_ff @(posedge clk) begin
        for (int i = 1; i < 32; i++) begin
            if (wsel[i]) regs[i] <= wdata;
        end
    end

    always_comb begin
        rdata1 = 32'd0;
        rdata2 = 32'd0;
        if (raddr1 != 5'd0) rdata1 = (byp_v && byp_addr == raddr1) ? byp_data : regs[raddr1];
        if (raddr2 != 5'd0) rdata2 = (byp_v && byp_addr == raddr2) ? byp_data : regs[raddr2];
    end
endmodule

`default_nettype wire
