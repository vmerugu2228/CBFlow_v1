// =============================================================================
// sr_wdt — SR-E1 watchdog: 32-bit down counter, key-protected configuration,
// window mode, early interrupt, 16-cycle subsystem reset request, sticky reset
// cause that survives rst (cleared by por or by software).
// Spec: ../spec/sr_wdt.spec.yaml; registers: ../spec/sr_wdt_regs.rdl (the
// register block sr_wdt_regs + sr_wdt_regs_pkg is generated, PeakRDL APB4).
// Two reset inputs: rst resets everything except the reset cause and the
// wdt_rst pulse, which por resets. The port list is the spec's: keep it.
// =============================================================================
`default_nettype none
module sr_wdt
    import sr_wdt_regs_pkg::*;
(
    input  wire         clk,  // 50 MHz system clock
    // system reset, synchronous active high (includes the watchdog's own reset): resets everything
    // except STATUS[0] and the wdt_rst pulse
    input  wire         rst,
    // pin reset, synchronous active high: clears STATUS[0] and the wdt_rst pulse (the top level
    // asserts rst with it)
    input  wire         por,
    input  wire         s_apb_psel,
    input  wire         s_apb_penable,
    input  wire         s_apb_pwrite,
    input  wire [2:0]   s_apb_pprot,
    // byte address inside the block; offsets without a register read 0 and ignore writes
    input  wire [11:0]  s_apb_paddr,
    input  wire [31:0]  s_apb_pwdata,
    input  wire [3:0]   s_apb_pstrb,
    output wire         s_apb_pready,
    output wire [31:0]  s_apb_prdata,
    output wire         s_apb_pslverr,  // always 0
    output wire         irq,  // level interrupt: CTRL.enable & CTRL.irq_en & (COUNT < LOAD / 2)
    // subsystem reset request: high for 16 clock cycles after an expiry / window violation
    // (registered)
    output wire         wdt_rst
);

    // ── registers (generated register block) ──
    sr_wdt_regs__in_t  hwif_in;
    sr_wdt_regs__out_t hwif_out;

    // The register block decodes paddr[4:0]; the rest of the 4 KB page has no
    // register: such an access completes at once, reads 0 and writes nothing.
    wire        apb_hit = (s_apb_paddr[11:5] == 7'd0);
    wire        reg_pready;
    wire [31:0] reg_prdata;
    wire        reg_pslverr;

    sr_wdt_regs u_regs (
        .clk(clk), .rst(rst),
        .s_apb_psel(s_apb_psel & apb_hit),
        .s_apb_penable(s_apb_penable),
        .s_apb_pwrite(s_apb_pwrite),
        .s_apb_pprot(s_apb_pprot),
        .s_apb_paddr(s_apb_paddr[4:0]),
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

    localparam logic [31:0] KeyUnlock = 32'h5AFE_C0DE;
    localparam logic [31:0] KeyKick   = 32'hFEED_D060;

    wire        en        = hwif_out.CTRL.enable.value;
    wire        window_en = hwif_out.CTRL.window_en.value;
    wire        irq_en    = hwif_out.CTRL.irq_en.value;
    wire [31:0] load      = hwif_out.LOAD.value.value;
    wire [31:0] window    = hwif_out.WINDOW.value.value;

    // ── KEY (external, write-only, no storage): full 32-bit writes only ──
    wire key_wr     = hwif_out.KEY.req & hwif_out.KEY.req_is_wr & (&hwif_out.KEY.wr_biten.key);
    wire key_unlock = key_wr & (hwif_out.KEY.wr_data.key == KeyUnlock);
    wire key_kick   = key_wr & (hwif_out.KEY.wr_data.key == KeyKick);
    assign hwif_in.KEY.wr_ack = hwif_out.KEY.req & hwif_out.KEY.req_is_wr;

    // ── lock: one write to CTRL / LOAD / WINDOW after the unlock key ──
    logic unlocked;
    wire  cfg_wr = hwif_out.CTRL.enable.swmod | hwif_out.LOAD.value.swmod
        | hwif_out.WINDOW.value.swmod;

    always_ff @(posedge clk) begin
        if (rst)             unlocked <= 1'b0;
        else if (key_unlock) unlocked <= 1'b1;
        else if (cfg_wr)     unlocked <= 1'b0;
    end

    assign hwif_in.CTRL.enable.swwe    = unlocked;
    assign hwif_in.CTRL.window_en.swwe = unlocked;
    assign hwif_in.CTRL.irq_en.swwe    = unlocked;
    assign hwif_in.LOAD.value.swwe     = unlocked;
    assign hwif_in.WINDOW.value.swwe   = unlocked;

    // ── down counter ──
    logic [31:0] count;
    wire kick      = en & key_kick;
    wire violation = kick & window_en & (count > window);          // kicked too early
    wire fire      = en & ~rst & ((count == 32'd0) | violation);   // expiry or violation

    always_ff @(posedge clk) begin
        if (rst)              count <= 32'd0;
        else if (!en)         count <= load;          // disabled: follow LOAD
        else if (fire | kick) count <= load;          // reload
        else                  count <= count - 32'd1; // count != 0 here (fire covers 0)
    end

    assign hwif_in.COUNT.value.next = count;
    assign irq = en & irq_en & (count < {1'b0, load[31:1]});

    // ── reset request: 16 cycles; reset cause. Both reset by por, not by rst ──
    logic       wdt_rst_q;
    logic [3:0] rst_cnt;            // remaining cycles - 1
    logic       cause;

    wire status_clr = hwif_out.STATUS.req & hwif_out.STATUS.req_is_wr
                    & hwif_out.STATUS.wr_data.wdt_reset & hwif_out.STATUS.wr_biten.wdt_reset;

    always_ff @(posedge clk) begin
        if (por) begin
            wdt_rst_q <= 1'b0;
            rst_cnt   <= 4'd0;
            cause     <= 1'b0;
        end else begin
            if (fire) begin
                wdt_rst_q <= 1'b1;
                rst_cnt   <= 4'd15;
            end else if (wdt_rst_q) begin
                if (rst_cnt == 4'd0) wdt_rst_q <= 1'b0;
                else                 rst_cnt   <= rst_cnt - 4'd1;
            end
            if (fire)            cause <= 1'b1;
            else if (status_clr) cause <= 1'b0;
        end
    end

    assign wdt_rst = wdt_rst_q;

    // STATUS (external): read the cause bit, write 1 clears it
    assign hwif_in.STATUS.rd_ack  = hwif_out.STATUS.req & ~hwif_out.STATUS.req_is_wr;
    assign hwif_in.STATUS.wr_ack  = hwif_out.STATUS.req & hwif_out.STATUS.req_is_wr;
    assign hwif_in.STATUS.rd_data._reserved_31_1 = 31'd0;
    assign hwif_in.STATUS.rd_data.wdt_reset      = cause;

endmodule
`default_nettype wire
