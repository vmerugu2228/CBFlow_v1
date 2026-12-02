// sr_wbs protocol checks (spec2rtl): immediate assertions with $past.
// Simulation: bound to sr_wbs (verilator --assert). Formal: sr_wbs_ftop + sr_wbs.sby.
module sr_wbs_sva (
    input wire clk,
    input wire rst,
    input wire s_apb_psel,
    input wire s_apb_penable,
    input wire s_apb_pwrite,
    input wire [2:0] s_apb_pprot,
    input wire [11:0] s_apb_paddr,
    input wire [31:0] s_apb_pwdata,
    input wire [3:0] s_apb_pstrb,
    input wire s_apb_pready,
    input wire [31:0] s_apb_prdata,
    input wire s_apb_pslverr,
    input wire core_hold,
    input wire st_core_reset,
    input wire st_halted,
    input wire st_wdt,
    input wire st_wfi,
    input wire ld_req,
    input wire ld_we,
    input wire [10:0] ld_addr,
    input wire [31:0] ld_wdata,
    input wire [31:0] ld_rdata
);
    reg past_ok;
    initial past_ok = 1'b0;
    always @(posedge clk) past_ok <= 1'b1;
    always @(posedge clk) begin
        if (past_ok && !rst && !$past(rst)) begin
            // csr: APB slave — setup then access; held while not ready
            if ($past(s_apb_psel && !s_apb_penable)) assume (s_apb_psel && s_apb_penable);
            if ($past(s_apb_psel && s_apb_penable && !s_apb_pready)) assume (s_apb_psel && s_apb_penable && s_apb_paddr == $past(s_apb_paddr) && s_apb_pwrite == $past(s_apb_pwrite));
            if (!s_apb_psel) assume (!s_apb_penable);
            // loader: a request only while the core is held, one pulse per access,
            // only during an APB access phase
            if (ld_req) assert (core_hold);
            if ($past(ld_req)) assert (!ld_req);
            if (ld_req) assert (s_apb_psel && s_apb_penable);
        end
    end
endmodule
`ifndef FORMAL
bind sr_wbs sr_wbs_sva u_sva (.*);
`endif
