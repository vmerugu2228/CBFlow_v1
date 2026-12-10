// =============================================================================
// sr_timer — SR-E1 timer / PWM: two identical 32-bit timers, each with a 16-bit
// prescaler, RELOAD wrap (periodic / one-shot), compare match, PWM output and a
// level interrupt.
// Spec: ../spec/sr_timer.spec.yaml; registers: ../spec/sr_timer_regs.rdl (the
// register block sr_timer_regs + sr_timer_regs_pkg is generated, PeakRDL APB4).
// COUNT, CTRL.enable and IP live in the register block; this file drives their
// hardware update inputs. The port list is the spec's: keep it.
// =============================================================================
`default_nettype none
module sr_timer
    import sr_timer_regs_pkg::*;
(
    input  wire         clk,  // 50 MHz system clock
    input  wire         rst,  // synchronous active-high reset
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
    output wire [1:0]   pwm_o,  // pwm_o[n] = T[n].CTRL.pwm_en & (T[n].COUNT < T[n].CMP)
    output wire [1:0]   irq  // level interrupts: irq[n] = T[n].CTRL.irq_en & (T[n].IP != 0)
);

    // ── registers (generated register block) ──
    sr_timer_regs__in_t  hwif_in;
    sr_timer_regs__out_t hwif_out;

    // The register block decodes paddr[5:0]; the rest of the 4 KB page has no
    // register: such an access completes at once, reads 0 and writes nothing.
    wire        apb_hit = (s_apb_paddr[11:6] == 6'd0);
    wire        reg_pready;
    wire [31:0] reg_prdata;
    wire        reg_pslverr;

    sr_timer_regs u_regs (
        .clk(clk), .rst(rst),
        .s_apb_psel(s_apb_psel & apb_hit),
        .s_apb_penable(s_apb_penable),
        .s_apb_pwrite(s_apb_pwrite),
        .s_apb_pprot(s_apb_pprot),
        .s_apb_paddr(s_apb_paddr[5:0]),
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

    // ── the two timers ──
    logic [15:0] psc [2];           // prescale counters: a count tick when psc == PRESCALE

    for (genvar n = 0; n < 2; n++) begin : g_timer
        wire        en      = hwif_out.T[n].CTRL.enable.value;
        wire        oneshot = hwif_out.T[n].CTRL.oneshot.value;
        wire        pwm_en  = hwif_out.T[n].CTRL.pwm_en.value;
        wire        irq_en  = hwif_out.T[n].CTRL.irq_en.value;
        wire [15:0] div     = hwif_out.T[n].PRESCALE.div.value;
        wire [31:0] count   = hwif_out.T[n].COUNT.value.value;
        wire [31:0] reload  = hwif_out.T[n].RELOAD.value.value;
        wire [31:0] cmp     = hwif_out.T[n].CMP.value.value;

        wire tick = en & (psc[n] == div);
        wire wrap = tick & (count == reload);

        always_ff @(posedge clk) begin
            if (rst)             psc[n] <= 16'd0;
            else if (!en | tick) psc[n] <= 16'd0;
            else                 psc[n] <= psc[n] + 16'd1;
        end

        // COUNT: +1 per tick, back to 0 after RELOAD (a software write wins in the register block)
        assign hwif_in.T[n].COUNT.value.we   = tick;
        assign hwif_in.T[n].COUNT.value.next = wrap ? 32'd0 : count + 32'd1;
        // one-shot: stop at the wrap
        assign hwif_in.T[n].CTRL.enable.hwclr = wrap & oneshot;
        // interrupt flags (sticky, W1C in the register block; set wins)
        assign hwif_in.T[n].IP.cmp.hwset  = tick & (count == cmp);
        assign hwif_in.T[n].IP.wrap.hwset = wrap;

        assign pwm_o[n] = pwm_en & (count < cmp);
        assign irq[n]   = irq_en & (hwif_out.T[n].IP.cmp.value | hwif_out.T[n].IP.wrap.value);
    end

endmodule
`default_nettype wire
