// gcd — IP-pool pilot (CBflow, P3_ippilot): the P3 gcd accelerator (gcd_core) with a pool
// IP on its response stream: common_cells fifo_v3 (4 x 16 bit) decouples resp_rdy back-pressure
// from the engine. Same ports and behaviour as P3 gcd (responses in order), plus buffering.
`default_nettype none
module gcd
    import gcd_regs_pkg::*;
(
    input  wire        clk,
    input  wire        reset,
    input  wire        req_val,
    output wire        req_rdy,
    input  wire [31:0] req_msg,
    output wire        resp_val,
    input  wire        resp_rdy,
    output wire [15:0] resp_msg,
    input  wire        s_apb_psel,
    input  wire        s_apb_penable,
    input  wire        s_apb_pwrite,
    input  wire [2:0]  s_apb_pprot,
    input  wire [5:0]  s_apb_paddr,
    input  wire [31:0] s_apb_pwdata,
    input  wire [3:0]  s_apb_pstrb,
    output wire        s_apb_pready,
    output wire [31:0] s_apb_prdata,
    output wire        s_apb_pslverr,
    output wire        irq
);
    wire        c_val, c_rdy, f_full, f_empty;
    wire [15:0] c_msg;
    /* verilator lint_off UNUSEDSIGNAL */
    wire [1:0]  f_usage;                // FIFO fill level: not needed by the block
    /* verilator lint_on UNUSEDSIGNAL */

    gcd_core u_core (
        .clk(clk), .reset(reset),
        .req_val(req_val), .req_rdy(req_rdy), .req_msg(req_msg),
        .resp_val(c_val), .resp_rdy(c_rdy), .resp_msg(c_msg),
        .s_apb_psel(s_apb_psel), .s_apb_penable(s_apb_penable), .s_apb_pwrite(s_apb_pwrite),
        .s_apb_pprot(s_apb_pprot), .s_apb_paddr(s_apb_paddr), .s_apb_pwdata(s_apb_pwdata),
        .s_apb_pstrb(s_apb_pstrb), .s_apb_pready(s_apb_pready), .s_apb_prdata(s_apb_prdata),
        .s_apb_pslverr(s_apb_pslverr), .irq(irq)
    );

    // pool IP: common_cells fifo_v3 (spec ips: u_resp_fifo)
    assign c_rdy    = !f_full;
    assign resp_val = !f_empty;
    fifo_v3 #(.DATA_WIDTH(16), .DEPTH(4)) u_resp_fifo (
        .clk_i(clk), .rst_ni(!reset), .flush_i(1'b0), .testmode_i(1'b0),
        .full_o(f_full), .empty_o(f_empty), .usage_o(f_usage),
        .data_i(c_msg), .push_i(c_val && !f_full),
        .data_o(resp_msg), .pop_i(resp_val && resp_rdy)
    );
endmodule
`default_nettype wire
