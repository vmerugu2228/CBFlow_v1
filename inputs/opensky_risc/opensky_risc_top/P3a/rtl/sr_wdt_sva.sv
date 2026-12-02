// sr_wdt protocol checks (spec2rtl): immediate assertions with $past.
// Simulation: bound to sr_wdt (verilator --assert). Formal: sr_wdt_ftop + sr_wdt.sby.
module sr_wdt_sva (
    input wire clk,
    input wire rst,
    input wire por,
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
    input wire irq,
    input wire wdt_rst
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
        end
    end
endmodule
`ifndef FORMAL
bind sr_wdt sr_wdt_sva u_sva (.*);
`endif
