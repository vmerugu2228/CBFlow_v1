// sr_clint — generated scaffold (spec2rtl): ports, register block and memories from
// sr_clint.spec.yaml. Fill the logic; keep the port list as the spec defines it.
`default_nettype none
module sr_clint
    import sr_clint_regs_pkg::*;
(
    input  wire         clk,  // 50 MHz system clock
    input  wire         rst,  // synchronous active-high reset
    input  wire         s_apb_psel,
    input  wire         s_apb_penable,
    input  wire         s_apb_pwrite,
    input  wire [2:0]   s_apb_pprot,
    input  wire [15:0]  s_apb_paddr,  // byte address inside the block
    input  wire [31:0]  s_apb_pwdata,
    input  wire [3:0]   s_apb_pstrb,
    output wire         s_apb_pready,
    output wire [31:0]  s_apb_prdata,
    output wire         s_apb_pslverr,
    output wire         irq_msi,  // machine software interrupt = msip[0]
    output wire         irq_mti,  // machine timer interrupt = registered (mtime >= mtimecmp)
    output wire [63:0]  mtime  // current mtime value
);

    // ── registers (generated register block) ──
    sr_clint_regs__in_t  hwif_in;
    sr_clint_regs__out_t hwif_out;

    sr_clint_regs u_regs (
        .clk(clk), .rst(rst),
        .s_apb_psel(s_apb_psel),
        .s_apb_penable(s_apb_penable),
        .s_apb_pwrite(s_apb_pwrite),
        .s_apb_pprot(s_apb_pprot),
        .s_apb_paddr(s_apb_paddr),
        .s_apb_pwdata(s_apb_pwdata),
        .s_apb_pstrb(s_apb_pstrb),
        .s_apb_pready(s_apb_pready),
        .s_apb_prdata(s_apb_prdata),
        .s_apb_pslverr(s_apb_pslverr),
        .hwif_in(hwif_in), .hwif_out(hwif_out)
    );

    // ── logic ──
    // Tick prescaler: one tick every TICKDIV.div clk cycles (0 or 1: every
    // cycle). Free running; >= so a divider lowered below the current count
    // ticks at once instead of wrapping the 16-bit counter.
    logic [15:0] div_cnt;
    wire  [16:0] div_cnt_inc = {1'b0, div_cnt} + 17'd1;
    wire         tick        = (div_cnt_inc >= {1'b0, hwif_out.TICKDIV.div.value});

    always_ff @(posedge clk) begin
        if (rst)       div_cnt <= 16'd0;
        else if (tick) div_cnt <= 16'd0;
        else           div_cnt <= div_cnt_inc[15:0];
    end

    // mtime: +1 on a tick. A software write to either half wins: the whole
    // 64-bit increment of that cycle is dropped (the written half takes the bus
    // value inside the register block, the other half holds).
    wire [63:0] mtime_q    = {hwif_out.MTIMEH.value.value, hwif_out.MTIME.value.value};
    wire [63:0] mtime_inc  = mtime_q + 64'd1;
    // a write with no byte strobe is not a write (decisions.md)
    wire        mtime_swwr = (hwif_out.MTIME.value.swmod | hwif_out.MTIMEH.value.swmod)
        & (|s_apb_pstrb);
    wire        mtime_we   = tick & ~mtime_swwr;

    assign hwif_in.MTIME.value.next  = mtime_inc[31:0];
    assign hwif_in.MTIME.value.we    = mtime_we;
    assign hwif_in.MTIMEH.value.next = mtime_inc[63:32];
    assign hwif_in.MTIMEH.value.we   = mtime_we;

    assign mtime = mtime_q;

    // Timer interrupt: registered unsigned compare. mtimecmp resets to all
    // ones, so no interrupt after reset.
    wire [63:0] mtimecmp_q = {hwif_out.MTIMECMPH.value.value, hwif_out.MTIMECMP.value.value};
    logic       mti_q;

    always_ff @(posedge clk) begin
        if (rst) mti_q <= 1'b0;
        else     mti_q <= (mtime_q >= mtimecmp_q);
    end

    assign irq_mti = mti_q;
    assign irq_msi = hwif_out.MSIP.msip.value;

endmodule
`default_nettype wire
