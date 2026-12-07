// osr2_tcm — opensky_riscv2 tightly-coupled memories: 8 KB ITCM + 8 KB DTCM, each 8 x
// sky130_sram_1kbyte_1rw1r_32x256_8 (256 x 32, port 0 read / write with byte mask, port 1 read;
// csb / web active low, read data one cycle after the address — the macro reads on the falling
// edge and drives dout until just after the next rising edge).
//   ITCM p1 : instruction fetch (OBI subordinate fetch_*; Ibex instruction port, ITCM window
//             diverted ahead of the crossbar)
//   ITCM p0 : data side (OBI subordinate itcm_*, crossbar S2: core load / store, debug SBA) and
//             the Wishbone loader (sr_wbs ld_*). The loader has priority: its request is a
//             one-cycle pulse that cannot wait (sr_wbs issues it only while the core is held in
//             reset); a crossbar request in the same cycle is granted one cycle later.
//   DTCM p0 : core load / store, debug SBA (OBI subordinate dtcm_*); DTCM p1 unused (csb1 high).
// Bank = address [12:10], word = [9:2]. Every port is always ready (gnt does not depend on req,
// as OBI allows; ITCM p0: not while the loader owns it) and returns rvalid one cycle after the
// grant (no extra register in P0, uarch 4).
// Loader reads: the word is registered once more, so ld_rdata is valid two cycles after ld_req
// (the sr_wbs P3 contract). Writes to the fetch port cannot happen (Ibex fetches are reads).
`default_nettype none

module osr2_tcm
    import osr2_pkg::*;
(
    input  wire              clk_i,
    input  wire              rst_ni,
    // ITCM instruction fetch (port 1)
    input  osr2_obi_req_t    fetch_req_i,
    output osr2_obi_rsp_t    fetch_rsp_o,
    // ITCM data side (port 0)
    input  osr2_obi_req_t    itcm_req_i,
    output osr2_obi_rsp_t    itcm_rsp_o,
    // DTCM (port 0)
    input  osr2_obi_req_t    dtcm_req_i,
    output osr2_obi_rsp_t    dtcm_rsp_o,
    // Wishbone loader (sr_wbs), ITCM port 0
    input  wire              ld_req_i,
    input  wire              ld_we_i,
    input  wire [10:0]       ld_addr_i,
    input  wire [31:0]       ld_wdata_i,
    output logic [31:0]      ld_rdata_o
);
    // ── ITCM port 1: instruction fetch ──
    logic [7:0]       i_csb1;
    logic [7:0]       i_addr1;
    logic [7:0][31:0] i_dout1;
    logic             f_rvalid_q, f_rid_q;
    logic [2:0]       f_bank_q;
    always_comb begin
        i_csb1 = 8'hFF;
        if (fetch_req_i.req) i_csb1[fetch_req_i.a.addr[12:10]] = 1'b0;
    end
    assign i_addr1 = fetch_req_i.a.addr[9:2];
    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            f_rvalid_q <= 1'b0;
            f_bank_q   <= 3'd0;
            f_rid_q    <= 1'b0;
        end else begin
            f_rvalid_q <= fetch_req_i.req;
            if (fetch_req_i.req) begin
                f_bank_q <= fetch_req_i.a.addr[12:10];
                f_rid_q  <= fetch_req_i.a.aid;
            end
        end
    end
    always_comb begin
        fetch_rsp_o          = '0;
        fetch_rsp_o.gnt      = 1'b1;
        fetch_rsp_o.rvalid   = f_rvalid_q;
        fetch_rsp_o.r.rdata  = i_dout1[f_bank_q];
        fetch_rsp_o.r.rid    = f_rid_q;
    end

    // ── ITCM port 0: loader (priority) or crossbar data side ──
    logic [7:0]       i_csb0;
    logic             i_web0;
    logic [3:0]       i_wmask0;
    logic [7:0]       i_addr0;
    logic [31:0]      i_din0;
    logic [7:0][31:0] i_dout0;
    logic             i_gnt;
    logic [10:0]      i_word;
    logic             i_rvalid_q, i_rid_q, ld_rd_q;
    logic [2:0]       i_bank_q;
    logic [31:0]      ld_rdata_q;

    assign i_gnt  = ~ld_req_i;                       // port 0 free (loader has priority)
    assign i_word = ld_req_i ? ld_addr_i : itcm_req_i.a.addr[12:2];
    always_comb begin
        i_csb0 = 8'hFF;
        if (ld_req_i || itcm_req_i.req) i_csb0[i_word[10:8]] = 1'b0;
    end
    assign i_web0   = ld_req_i ? ~ld_we_i : ~itcm_req_i.a.we;
    assign i_wmask0 = ld_req_i ? 4'hF : itcm_req_i.a.be;
    assign i_addr0  = i_word[7:0];
    assign i_din0   = ld_req_i ? ld_wdata_i : itcm_req_i.a.wdata;

    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            i_rvalid_q <= 1'b0;
            i_bank_q   <= 3'd0;
            i_rid_q    <= 1'b0;
            ld_rd_q    <= 1'b0;
            ld_rdata_q <= 32'd0;
        end else begin
            i_rvalid_q <= itcm_req_i.req & i_gnt;
            ld_rd_q    <= ld_req_i & ~ld_we_i;
            if (ld_req_i || itcm_req_i.req) i_bank_q <= i_word[10:8];
            if (itcm_req_i.req && i_gnt)    i_rid_q  <= itcm_req_i.a.aid;
            if (ld_rd_q)           ld_rdata_q <= i_dout0[i_bank_q];
        end
    end
    always_comb begin
        itcm_rsp_o          = '0;
        itcm_rsp_o.gnt      = i_gnt;
        itcm_rsp_o.rvalid   = i_rvalid_q;
        itcm_rsp_o.r.rdata  = i_dout0[i_bank_q];
        itcm_rsp_o.r.rid    = i_rid_q;
    end
    assign ld_rdata_o = ld_rdata_q;

    // ── DTCM port 0 ──
    logic [7:0]       d_csb0;
    logic             d_web0;
    logic [3:0]       d_wmask0;
    logic [7:0]       d_addr0;
    logic [31:0]      d_din0;
    logic [7:0][31:0] d_dout0, d_dout1;
    logic             d_rvalid_q, d_rid_q;
    logic [2:0]       d_bank_q;
    always_comb begin
        d_csb0 = 8'hFF;
        if (dtcm_req_i.req) d_csb0[dtcm_req_i.a.addr[12:10]] = 1'b0;
    end
    assign d_web0   = ~dtcm_req_i.a.we;
    assign d_wmask0 = dtcm_req_i.a.be;
    assign d_addr0  = dtcm_req_i.a.addr[9:2];
    assign d_din0   = dtcm_req_i.a.wdata;
    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            d_rvalid_q <= 1'b0;
            d_bank_q   <= 3'd0;
            d_rid_q    <= 1'b0;
        end else begin
            d_rvalid_q <= dtcm_req_i.req;
            if (dtcm_req_i.req) begin
                d_bank_q <= dtcm_req_i.a.addr[12:10];
                d_rid_q  <= dtcm_req_i.a.aid;
            end
        end
    end
    always_comb begin
        dtcm_rsp_o          = '0;
        dtcm_rsp_o.gnt      = 1'b1;
        dtcm_rsp_o.rvalid   = d_rvalid_q;
        dtcm_rsp_o.r.rdata  = d_dout0[d_bank_q];
        dtcm_rsp_o.r.rid    = d_rid_q;
    end

    // ── memory macros (instance names = spec memories u_tcm.u_itcm_N / u_tcm.u_dtcm_N) ──
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_0 (
        .clk0(clk_i), .csb0(i_csb0[0]), .web0(i_web0), .wmask0(i_wmask0),
        .addr0(i_addr0), .din0(i_din0), .dout0(i_dout0[0]),
        .clk1(clk_i), .csb1(i_csb1[0]), .addr1(i_addr1), .dout1(i_dout1[0])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_1 (
        .clk0(clk_i), .csb0(i_csb0[1]), .web0(i_web0), .wmask0(i_wmask0),
        .addr0(i_addr0), .din0(i_din0), .dout0(i_dout0[1]),
        .clk1(clk_i), .csb1(i_csb1[1]), .addr1(i_addr1), .dout1(i_dout1[1])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_2 (
        .clk0(clk_i), .csb0(i_csb0[2]), .web0(i_web0), .wmask0(i_wmask0),
        .addr0(i_addr0), .din0(i_din0), .dout0(i_dout0[2]),
        .clk1(clk_i), .csb1(i_csb1[2]), .addr1(i_addr1), .dout1(i_dout1[2])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_3 (
        .clk0(clk_i), .csb0(i_csb0[3]), .web0(i_web0), .wmask0(i_wmask0),
        .addr0(i_addr0), .din0(i_din0), .dout0(i_dout0[3]),
        .clk1(clk_i), .csb1(i_csb1[3]), .addr1(i_addr1), .dout1(i_dout1[3])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_4 (
        .clk0(clk_i), .csb0(i_csb0[4]), .web0(i_web0), .wmask0(i_wmask0),
        .addr0(i_addr0), .din0(i_din0), .dout0(i_dout0[4]),
        .clk1(clk_i), .csb1(i_csb1[4]), .addr1(i_addr1), .dout1(i_dout1[4])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_5 (
        .clk0(clk_i), .csb0(i_csb0[5]), .web0(i_web0), .wmask0(i_wmask0),
        .addr0(i_addr0), .din0(i_din0), .dout0(i_dout0[5]),
        .clk1(clk_i), .csb1(i_csb1[5]), .addr1(i_addr1), .dout1(i_dout1[5])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_6 (
        .clk0(clk_i), .csb0(i_csb0[6]), .web0(i_web0), .wmask0(i_wmask0),
        .addr0(i_addr0), .din0(i_din0), .dout0(i_dout0[6]),
        .clk1(clk_i), .csb1(i_csb1[6]), .addr1(i_addr1), .dout1(i_dout1[6])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_itcm_7 (
        .clk0(clk_i), .csb0(i_csb0[7]), .web0(i_web0), .wmask0(i_wmask0),
        .addr0(i_addr0), .din0(i_din0), .dout0(i_dout0[7]),
        .clk1(clk_i), .csb1(i_csb1[7]), .addr1(i_addr1), .dout1(i_dout1[7])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_0 (
        .clk0(clk_i), .csb0(d_csb0[0]), .web0(d_web0), .wmask0(d_wmask0),
        .addr0(d_addr0), .din0(d_din0), .dout0(d_dout0[0]),
        .clk1(clk_i), .csb1(1'b1), .addr1(8'd0), .dout1(d_dout1[0])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_1 (
        .clk0(clk_i), .csb0(d_csb0[1]), .web0(d_web0), .wmask0(d_wmask0),
        .addr0(d_addr0), .din0(d_din0), .dout0(d_dout0[1]),
        .clk1(clk_i), .csb1(1'b1), .addr1(8'd0), .dout1(d_dout1[1])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_2 (
        .clk0(clk_i), .csb0(d_csb0[2]), .web0(d_web0), .wmask0(d_wmask0),
        .addr0(d_addr0), .din0(d_din0), .dout0(d_dout0[2]),
        .clk1(clk_i), .csb1(1'b1), .addr1(8'd0), .dout1(d_dout1[2])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_3 (
        .clk0(clk_i), .csb0(d_csb0[3]), .web0(d_web0), .wmask0(d_wmask0),
        .addr0(d_addr0), .din0(d_din0), .dout0(d_dout0[3]),
        .clk1(clk_i), .csb1(1'b1), .addr1(8'd0), .dout1(d_dout1[3])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_4 (
        .clk0(clk_i), .csb0(d_csb0[4]), .web0(d_web0), .wmask0(d_wmask0),
        .addr0(d_addr0), .din0(d_din0), .dout0(d_dout0[4]),
        .clk1(clk_i), .csb1(1'b1), .addr1(8'd0), .dout1(d_dout1[4])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_5 (
        .clk0(clk_i), .csb0(d_csb0[5]), .web0(d_web0), .wmask0(d_wmask0),
        .addr0(d_addr0), .din0(d_din0), .dout0(d_dout0[5]),
        .clk1(clk_i), .csb1(1'b1), .addr1(8'd0), .dout1(d_dout1[5])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_6 (
        .clk0(clk_i), .csb0(d_csb0[6]), .web0(d_web0), .wmask0(d_wmask0),
        .addr0(d_addr0), .din0(d_din0), .dout0(d_dout0[6]),
        .clk1(clk_i), .csb1(1'b1), .addr1(8'd0), .dout1(d_dout1[6])
    );
    sky130_sram_1kbyte_1rw1r_32x256_8 u_dtcm_7 (
        .clk0(clk_i), .csb0(d_csb0[7]), .web0(d_web0), .wmask0(d_wmask0),
        .addr0(d_addr0), .din0(d_din0), .dout0(d_dout0[7]),
        .clk1(clk_i), .csb1(1'b1), .addr1(8'd0), .dout1(d_dout1[7])
    );

    // the 8 KB windows: upper address bits are decoded by the crossbar / fetch demux
    logic unused_tcm;
    assign unused_tcm = ^{fetch_req_i.a.addr[31:13], fetch_req_i.a.addr[1:0], fetch_req_i.a.we,
                          fetch_req_i.a.be, fetch_req_i.a.wdata, fetch_req_i.a.a_optional,
                          itcm_req_i.a.addr[31:13], itcm_req_i.a.addr[1:0], itcm_req_i.a.a_optional,
                          dtcm_req_i.a.addr[31:13], dtcm_req_i.a.addr[1:0], dtcm_req_i.a.a_optional,
                          d_dout1};
endmodule

`default_nettype wire
