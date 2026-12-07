// sr_plic protocol checks (spec2rtl): immediate assertions with $past.
// Simulation: bound to sr_plic (verilator --assert). Formal: sr_plic_ftop + sr_plic.sby.
module sr_plic_sva (
    input wire clk,
    input wire rst,
    input wire s_apb_psel,
    input wire s_apb_penable,
    input wire s_apb_pwrite,
    input wire [2:0] s_apb_pprot,
    input wire [21:0] s_apb_paddr,
    input wire [31:0] s_apb_pwdata,
    input wire [3:0] s_apb_pstrb,
    input wire s_apb_pready,
    input wire [31:0] s_apb_prdata,
    input wire s_apb_pslverr,
    input wire [15:0] src,
    input wire irq_mei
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
bind sr_plic sr_plic_sva u_sva (.*);
`endif
