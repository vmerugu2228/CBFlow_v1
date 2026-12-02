// =============================================================================
// sr_gpio — SR-E1 GPIO: 16 pins (output / direction / pulls), 2-flop input
// synchronisers, level / edge interrupts on pins 0-7, PWM pin mux on pins 14-15.
// Spec: ../spec/sr_gpio.spec.yaml; registers: ../spec/sr_gpio_regs.rdl (the
// register block sr_gpio_regs + sr_gpio_regs_pkg is generated, PeakRDL APB4).
// The port list is the spec's: keep it.
// =============================================================================
`default_nettype none
module sr_gpio
    import sr_gpio_regs_pkg::*;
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
    input  wire [15:0]  gpio_i,  // pad inputs (asynchronous; 2-flop synchroniser inside)
    // pad output value: OUT, or pwm_i[n] on pin 14+n when PINMUX[n] = 1
    output wire [15:0]  gpio_o,
    output wire [15:0]  gpio_oe,  // pad output enable: OE, forced 1 on pin 14+n when PINMUX[n] = 1
    output wire [15:0]  gpio_pu,  // pad pull-up enable = PU
    output wire [15:0]  gpio_pd,  // pad pull-down enable = PD
    input  wire [1:0]   pwm_i,  // timer PWM outputs (synchronous to clk)
    output wire [7:0]   irq  // level interrupts, pins 0-7: irq[n] = IE[n] & IP[n]
);

    // ── registers (generated register block) ──
    sr_gpio_regs__in_t  hwif_in;
    sr_gpio_regs__out_t hwif_out;

    // The register block decodes paddr[5:0]; the rest of the 4 KB page has no
    // register: such an access completes at once, reads 0 and writes nothing.
    wire        apb_hit = (s_apb_paddr[11:6] == 6'd0);
    wire        reg_pready;
    wire [31:0] reg_prdata;
    wire        reg_pslverr;

    sr_gpio_regs u_regs (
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

    // ── pad inputs: 2-flop synchroniser, plus one stage for edge detection ──
    logic [15:0] sync_meta, sync_pin;
    logic [7:0]  pin_prev;

    always_ff @(posedge clk) begin
        if (rst) begin
            sync_meta <= 16'd0;
            sync_pin  <= 16'd0;
            pin_prev  <= 8'd0;
        end else begin
            sync_meta <= gpio_i;
            sync_pin  <= sync_meta;
            pin_prev  <= sync_pin[7:0];
        end
    end

    assign hwif_in.IN.pins.next = sync_pin;

    // ── pad outputs ──
    wire [1:0] pinmux = hwif_out.PINMUX.pwm.value;

    assign gpio_o  = {pinmux[1] ? pwm_i[1] : hwif_out.OUT.data.value[15],
                      pinmux[0] ? pwm_i[0] : hwif_out.OUT.data.value[14],
                      hwif_out.OUT.data.value[13:0]};
    assign gpio_oe = {hwif_out.OE.en.value[15:14] | pinmux, hwif_out.OE.en.value[13:0]};
    assign gpio_pu = hwif_out.PU.en.value;
    assign gpio_pd = hwif_out.PD.en.value;

    // ── interrupts, pins 0-7 ──
    wire [7:0] ie    = hwif_out.IE.en.value;
    wire [7:0] itype = hwif_out.ITYPE.edge_sel.value;   // 1 edge, 0 level
    wire [7:0] ipol  = hwif_out.IPOL.pol.value;         // 1 high / rising, 0 low / falling

    wire [7:0] level_act = ~(sync_pin[7:0] ^ ipol);                      // pin at the active level
    // moved to the active level
    wire [7:0] edge_act  = (sync_pin[7:0] ^ pin_prev) & ~(sync_pin[7:0] ^ ipol);

    // IP is an external register: read = raw pending, write 1 clears the sticky edge bits
    wire       ip_wr  = hwif_out.IP.req & hwif_out.IP.req_is_wr;
    wire [7:0] ip_clr = {8{ip_wr}} & hwif_out.IP.wr_data.pend & hwif_out.IP.wr_biten.pend;

    logic [7:0] edge_pend;          // sticky edge pending (held at 0 for level-type pins)
    always_ff @(posedge clk) begin
        if (rst) edge_pend <= 8'd0;
        else     edge_pend <= itype & ((edge_pend & ~ip_clr) | edge_act);
    end

    wire [7:0] ip_raw = (itype & edge_pend) | (~itype & level_act);

    assign hwif_in.IP.rd_ack  = hwif_out.IP.req & ~hwif_out.IP.req_is_wr;
    assign hwif_in.IP.wr_ack  = ip_wr;
    assign hwif_in.IP.rd_data._reserved_31_8 = 24'd0;
    assign hwif_in.IP.rd_data.pend           = ip_raw;

    assign irq = ie & ip_raw;

    // not used: pprot (no protection levels), the reserved bits of the IP write
    wire unused_ok = &{1'b0, hwif_out.IP.wr_data._reserved_31_8,
        hwif_out.IP.wr_biten._reserved_31_8};

endmodule
`default_nettype wire
