// formal harness: free inputs, gcd + gcd_sva (spec2rtl style)
module gcd_ftop (
    input wire        clk,
    input wire        reset,
    input wire        req_val,
    input wire [31:0] req_msg,
    input wire        resp_rdy,
    input wire        s_apb_psel,
    input wire        s_apb_penable,
    input wire        s_apb_pwrite,
    input wire [2:0]  s_apb_pprot,
    input wire [5:0]  s_apb_paddr,
    input wire [31:0] s_apb_pwdata,
    input wire [3:0]  s_apb_pstrb
);
    wire        req_rdy, resp_val, s_apb_pready, s_apb_pslverr, irq;
    wire [15:0] resp_msg;
    wire [31:0] s_apb_prdata;
    // start in reset
    reg init = 1'b1;
    always @(posedge clk) init <= 1'b0;
    always @(*) if (init) assume (reset);
    gcd u_dut (.clk, .reset, .req_val, .req_rdy, .req_msg, .resp_val, .resp_rdy, .resp_msg,
               .s_apb_psel, .s_apb_penable, .s_apb_pwrite, .s_apb_pprot, .s_apb_paddr, .s_apb_pwdata,
               .s_apb_pstrb, .s_apb_pready, .s_apb_prdata, .s_apb_pslverr, .irq);
    gcd_sva u_sva (.clk, .reset, .req_val, .req_rdy, .req_msg, .resp_val, .resp_rdy, .resp_msg);
endmodule
