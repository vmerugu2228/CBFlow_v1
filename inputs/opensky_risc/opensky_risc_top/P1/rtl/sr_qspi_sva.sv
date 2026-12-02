// sr_qspi protocol checks (spec2rtl): immediate assertions with $past.
// Simulation: bound to sr_qspi (verilator --assert). Formal: sr_qspi_ftop + sr_qspi.sby.
module sr_qspi_sva (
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
    input wire irq,
    input wire sck,
    input wire csn,
    input wire [3:0] io_i,
    input wire [3:0] io_o,
    input wire [3:0] io_oe,
    input wire hsel,
    input wire hready,
    input wire [31:0] haddr,
    input wire [1:0] htrans,
    input wire hwrite,
    input wire [2:0] hsize,
    input wire [31:0] hrdata,
    input wire hreadyout,
    input wire hresp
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
            // flash: SCK idles low while CS is high
            if (csn) assert (!sck);
            // AHB: error response is two cycles (hreadyout low, then high), hresp held
            if ($past(hresp && !hreadyout)) assert (hresp && hreadyout);
            if (!hreadyout) assume (hready == hreadyout);
        end
    end
endmodule
`ifndef FORMAL
bind sr_qspi sr_qspi_sva u_sva (.*);
`endif
