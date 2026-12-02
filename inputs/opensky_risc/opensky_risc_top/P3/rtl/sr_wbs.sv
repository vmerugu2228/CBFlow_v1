// sr_wbs — generated scaffold (spec2rtl): ports, register block and memories from
// sr_wbs.spec.yaml. Fill the logic; keep the port list as the spec defines it.
`default_nettype none
module sr_wbs
    import sr_wbs_regs_pkg::*;
(
    input  wire         clk,  // 50 MHz system clock
    input  wire         rst,  // synchronous active-high reset
    input  wire         s_apb_psel,
    input  wire         s_apb_penable,
    input  wire         s_apb_pwrite,
    input  wire [2:0]   s_apb_pprot,
    input  wire [11:0]  s_apb_paddr,  // byte address inside the block
    input  wire [31:0]  s_apb_pwdata,
    input  wire [3:0]   s_apb_pstrb,
    output wire         s_apb_pready,
    output wire [31:0]  s_apb_prdata,
    output wire         s_apb_pslverr,
    output wire         core_hold,  // core reset hold = CTRL[0] (reset 0)
    input  wire         st_core_reset,  // core is in reset (synchronous) -> STATUS[0]
    input  wire         st_halted,  // core halted in debug mode (synchronous) -> STATUS[1]
    input  wire         st_wdt,  // watchdog reset seen (synchronous) -> STATUS[2]
    input  wire         st_wfi,  // core waiting in WFI (synchronous) -> STATUS[3]
    // ITCM loader request: one 1-cycle pulse per ITCM_DATA access while CTRL[0] = 1
    output wire         ld_req,
    output wire         ld_we,  // 1 = write, 0 = read (valid with ld_req)
    output wire [10:0]  ld_addr,  // ITCM word address = ITCM_ADDR[12:2] (valid with ld_req)
    output wire [31:0]  ld_wdata,  // write word (valid with ld_req and ld_we)
    input  wire [31:0]  ld_rdata  // read word, valid two cycles after a read ld_req (P3)
);

    // ── registers (generated register block) ──
    sr_wbs_regs__in_t  hwif_in;
    sr_wbs_regs__out_t hwif_out;

    // The register block decodes paddr[3:0]; the rest of the 4 KB page has no
    // register: such an access completes at once, reads 0 and writes nothing.
    wire        apb_hit = (s_apb_paddr[11:4] == 8'd0);
    wire        reg_pready;
    wire [31:0] reg_prdata;
    wire        reg_pslverr;

    sr_wbs_regs u_regs (
        .clk(clk), .rst(rst),
        .s_apb_psel(s_apb_psel & apb_hit),
        .s_apb_penable(s_apb_penable),
        .s_apb_pwrite(s_apb_pwrite),
        .s_apb_pprot(s_apb_pprot),
        .s_apb_paddr(s_apb_paddr[3:0]),
        .s_apb_pwdata(s_apb_pwdata),
        .s_apb_pstrb(s_apb_pstrb),
        .s_apb_pready(reg_pready),
        .s_apb_prdata(reg_prdata),
        .s_apb_pslverr(reg_pslverr),
        .hwif_in(hwif_in), .hwif_out(hwif_out)
    );

    assign s_apb_pready  = apb_hit ? reg_pready  : 1'b1;
    assign s_apb_prdata  = apb_hit ? reg_prdata  : 32'd0;
    assign s_apb_pslverr = apb_hit ? reg_pslverr : 1'b0;

    // ── core hold / status ──
    wire hold = hwif_out.CTRL.hold.value;
    assign core_hold = hold;

    assign hwif_in.STATUS.core_reset.next = st_core_reset;
    assign hwif_in.STATUS.halted.next     = st_halted;
    assign hwif_in.STATUS.wdt.next        = st_wdt;
    assign hwif_in.STATUS.wfi.next        = st_wfi;

    // ── ITCM loader (ITCM_DATA is an external register) ──
    // The register block gives one request pulse per APB access (from its own
    // flops, in the first access-phase cycle).
    //   hold = 1, write: ld_req + ld_we in the request cycle, acknowledged at once.
    //   hold = 1, read : ld_req in the request cycle, ld_rdata is valid two cycles
    //                    later (P3: registered TCM read data) and is acknowledged then
    //                    (two wait states).
    //   hold = 0       : acknowledged at once, no ld_req, read data 0.
    // The address increments in the ld_req cycle (the request uses the old value).
    wire        data_req = hwif_out.ITCM_DATA.req;
    wire        data_wr  = data_req &  hwif_out.ITCM_DATA.req_is_wr;
    wire        data_rd  = data_req & ~hwif_out.ITCM_DATA.req_is_wr;
    wire [10:0] addr     = hwif_out.ITCM_ADDR.addr.value;

    logic rd_pend1, rd_pend;   // a loader read was issued one / two cycles ago
    always_ff @(posedge clk) begin
        if (rst) begin
            rd_pend1 <= 1'b0;
            rd_pend  <= 1'b0;
        end else begin
            rd_pend1 <= data_rd & hold;
            rd_pend  <= rd_pend1;
        end
    end

    assign ld_req   = data_req & hold;
    assign ld_we    = data_wr;
    assign ld_addr  = addr;
    assign ld_wdata = hwif_out.ITCM_DATA.wr_data.data;

    assign hwif_in.ITCM_ADDR.addr.we   = ld_req;
    assign hwif_in.ITCM_ADDR.addr.next = addr + 11'd1;      // wraps after word 2047

    assign hwif_in.ITCM_DATA.wr_ack       = data_wr;
    assign hwif_in.ITCM_DATA.rd_ack       = rd_pend | (data_rd & ~hold);
    assign hwif_in.ITCM_DATA.rd_data.data = rd_pend ? ld_rdata : 32'd0;

endmodule
`default_nettype wire
