// sr_i2c — generated scaffold (spec2rtl): ports, register block and memories from
// sr_i2c.spec.yaml. Fill the logic; keep the port list as the spec defines it.
`default_nettype none
module sr_i2c
    import sr_i2c_regs_pkg::*;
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
    output wire         irq,  // level interrupt = CTRL.ien & STATUS.done
    input  wire         scl_i,  // SCL pad value (asynchronous)
    output wire         scl_oe,  // 1 = drive SCL low (open drain)
    input  wire         sda_i,  // SDA pad value (asynchronous)
    output wire         sda_oe  // 1 = drive SDA low (open drain)
);

    // ── registers (generated register block) ──
    sr_i2c_regs__in_t  hwif_in;
    sr_i2c_regs__out_t hwif_out;

    // Offsets above the register block's 5-bit map (0x020-0xFFF) are steered to
    // the unmapped offset 0x18: they read 0, ignore writes, no pslverr.
    wire [4:0] regs_paddr = (s_apb_paddr[11:5] != 7'd0) ? 5'h18 : s_apb_paddr[4:0];

    sr_i2c_regs u_regs (
        .clk(clk), .rst(rst),
        .s_apb_psel(s_apb_psel),
        .s_apb_penable(s_apb_penable),
        .s_apb_pwrite(s_apb_pwrite),
        .s_apb_pprot(s_apb_pprot),
        .s_apb_paddr(regs_paddr),
        .s_apb_pwdata(s_apb_pwdata),
        .s_apb_pstrb(s_apb_pstrb),
        .s_apb_pready(s_apb_pready),
        .s_apb_prdata(s_apb_prdata),
        .s_apb_pslverr(s_apb_pslverr),
        .hwif_in(hwif_in), .hwif_out(hwif_out)
    );

    // ── logic ──
    // ── pad synchronisers (2 flops, idle high) + one more stage for edges ──
    logic scl_meta, scl_s, sda_meta, sda_s, sda_s_q;
    always_ff @(posedge clk) begin
        if (rst) begin
            scl_meta <= 1'b1;
            scl_s    <= 1'b1;
            sda_meta <= 1'b1;
            sda_s    <= 1'b1;
            sda_s_q  <= 1'b1;
        end else begin
            scl_meta <= scl_i;
            scl_s    <= scl_meta;
            sda_meta <= sda_i;
            sda_s    <= sda_meta;
            sda_s_q  <= sda_s;
        end
    end

    wire        ctl_en  = hwif_out.CTRL.enable.value;
    wire [15:0] ctl_div = hwif_out.DIV.div.value;

    // ── bus busy: START .. STOP seen on the pads (any master) ──
    logic bus_busy;
    wire  start_det = scl_s &  sda_s_q & ~sda_s;
    wire  stop_det  = scl_s & ~sda_s_q &  sda_s;
    always_ff @(posedge clk) begin
        if (rst)            bus_busy <= 1'b0;
        else if (!ctl_en)   bus_busy <= 1'b0;
        else if (start_det) bus_busy <= 1'b1;
        else if (stop_det)  bus_busy <= 1'b0;
    end

    // ── command engine: every state lasts a quarter SCL period (DIV + 1 clk) ──
    typedef enum logic [3:0] {
        S_IDLE,     // no command (SCL held low while the bus is owned)
        S_RS_A,     // repeated start: SCL low,  SDA released
        S_ST_B,     // start: SCL released (wait high), SDA released
        S_ST_C,     // start: SCL high, SDA low
        S_ST_D,     // start: SCL low,  SDA low
        S_B_LOW,    // bit:   SCL low,  SDA = bit
        S_B_HI1,    // bit:   SCL released (wait high); SDA sampled at the end
        S_B_HI2,    // bit:   SCL high
        S_B_LOW2,   // bit:   SCL low
        S_SP_A,     // stop:  SCL low,  SDA low
        S_SP_B,     // stop:  SCL released (wait high), SDA low
        S_SP_C      // stop:  SCL high, SDA released
    } state_t;

    state_t      state, nstate;
    logic [15:0] qcnt;          // quarter-period down counter
    logic        owned;         // inside a transaction started by this master
    logic        l_stop, l_rd, l_wr, l_nack;
    logic [3:0]  bit_cnt;       // 0-7 data bits, 8 ack bit
    logic [7:0]  sh;
    logic [7:0]  rxdata_q;
    logic        rx_ack_q;
    logic        scl_oe_q, sda_oe_q;

    wire c_start = hwif_out.CMD.start.value;
    wire c_stop  = hwif_out.CMD.stop.value;
    wire c_wr    = hwif_out.CMD.write.value;
    wire c_rd    = hwif_out.CMD.read.value & ~hwif_out.CMD.write.value;
    wire c_nack  = hwif_out.CMD.nack.value;
    wire cmd_go  = ctl_en & (state == S_IDLE) & (c_start | (owned & (c_wr | c_rd | c_stop)));

    wire qtick     = (qcnt == 16'd0);
    wire wait_scl  = (state == S_ST_B) | (state == S_B_HI1) | (state == S_SP_B);
    wire advance   = qtick & (~wait_scl | scl_s);
    wire is_ack    = (bit_cnt == 4'd8);
    // the level this master puts on SDA for the current bit (1 = released)
    wire bit_out   = l_wr ? (is_ack ? 1'b1 : sh[7]) : (is_ack ? l_nack : 1'b1);
    wire sample    = (state == S_B_HI1) & advance;
    wire arb_lost  = sample & bit_out & ~sda_s & (l_wr ? ~is_ack : is_ack);
    wire byte_end  = (state == S_B_LOW2) & advance & is_ack;
    wire cmd_end   = ((state == S_ST_D) & advance & ~(l_wr | l_rd | l_stop))
                   | (byte_end & ~l_stop)
                   | ((state == S_SP_C) & advance);

    always_comb begin
        nstate = state;
        case (state)
            S_IDLE: begin
                if (cmd_go) begin
                    if (c_start)            nstate = owned ? S_RS_A : S_ST_B;
                    else if (c_wr || c_rd)  nstate = S_B_LOW;
                    else                    nstate = S_SP_A;
                end
            end
            S_RS_A:   if (advance) nstate = S_ST_B;
            S_ST_B:   if (advance) nstate = S_ST_C;
            S_ST_C:   if (advance) nstate = S_ST_D;
            S_ST_D:   if (advance) nstate = (l_wr || l_rd) ? S_B_LOW : (l_stop ? S_SP_A : S_IDLE);
            S_B_LOW:  if (advance) nstate = S_B_HI1;
            S_B_HI1:  if (advance) nstate = S_B_HI2;
            S_B_HI2:  if (advance) nstate = S_B_LOW2;
            S_B_LOW2: if (advance) nstate = !is_ack ? S_B_LOW : (l_stop ? S_SP_A : S_IDLE);
            S_SP_A:   if (advance) nstate = S_SP_B;
            S_SP_B:   if (advance) nstate = S_SP_C;
            S_SP_C:   if (advance) nstate = S_IDLE;
            default:  nstate = S_IDLE;
        endcase
        if (arb_lost) nstate = S_IDLE;
    end

    // bit the next S_B_LOW state drives (after the shift at the end of S_B_LOW2)
    wire [3:0] bit_cnt_n = bit_cnt + 4'd1;
    wire       is_ack_n  = (bit_cnt_n == 4'd8);
    wire       bit_out_n = l_wr ? (is_ack_n ? 1'b1 : sh[6]) : (is_ack_n ? l_nack : 1'b1);

    always_ff @(posedge clk) begin
        if (rst) begin
            state    <= S_IDLE;
            qcnt     <= 16'd0;
            owned    <= 1'b0;
            l_stop   <= 1'b0;
            l_rd     <= 1'b0;
            l_wr     <= 1'b0;
            l_nack   <= 1'b0;
            bit_cnt  <= 4'd0;
            sh       <= 8'd0;
            rxdata_q <= 8'd0;
            rx_ack_q <= 1'b0;
            scl_oe_q <= 1'b0;
            sda_oe_q <= 1'b0;
        end else if (!ctl_en || arb_lost) begin
            // disabled, or arbitration lost: let go of the bus at once
            state    <= S_IDLE;
            owned    <= 1'b0;
            scl_oe_q <= 1'b0;
            sda_oe_q <= 1'b0;
        end else begin
            state <= nstate;
            if (nstate != state)  qcnt <= ctl_div;
            else if (!qtick)      qcnt <= qcnt - 16'd1;

            if (cmd_go) begin
                l_stop  <= c_stop;
                l_rd    <= c_rd;
                l_wr    <= c_wr;
                l_nack  <= c_nack;
                bit_cnt <= 4'd0;
                sh      <= hwif_out.TXDATA.data.value;
            end

            if (sample) begin
                if (l_rd && !is_ack) sh       <= {sh[6:0], sda_s};
                if (l_wr && is_ack)  rx_ack_q <= sda_s;
            end
            if (state == S_B_LOW2 && advance) begin
                if (!is_ack) begin
                    bit_cnt <= bit_cnt_n;
                    if (l_wr) sh <= {sh[6:0], 1'b0};
                end else if (l_rd) begin
                    rxdata_q <= sh;
                end
            end

            // pad drives, registered, set on entering each state
            if (nstate != state) begin
                case (nstate)
                    S_RS_A:   begin scl_oe_q <= 1'b1; sda_oe_q <= 1'b0; end
                    S_ST_B:   begin scl_oe_q <= 1'b0; sda_oe_q <= 1'b0; end
                    S_ST_C:   begin scl_oe_q <= 1'b0; sda_oe_q <= 1'b1; owned <= 1'b1; end
                    S_ST_D:   begin scl_oe_q <= 1'b1; sda_oe_q <= 1'b1; end
                    S_B_LOW:  begin
                        scl_oe_q <= 1'b1;
                        // first bit of the byte (cmd_go / after START) or the next one
                        if (state == S_B_LOW2)    sda_oe_q <= ~bit_out_n;
                        else if (state == S_IDLE) sda_oe_q <= c_wr & ~hwif_out.TXDATA.data.value[7];
                        else                      sda_oe_q <= ~bit_out;
                    end
                    S_B_HI1:  scl_oe_q <= 1'b0;
                    S_B_HI2:  scl_oe_q <= 1'b0;
                    S_B_LOW2: scl_oe_q <= 1'b1;
                    S_SP_A:   begin scl_oe_q <= 1'b1; sda_oe_q <= 1'b1; end
                    S_SP_B:   begin scl_oe_q <= 1'b0; sda_oe_q <= 1'b1; end
                    S_SP_C:   begin scl_oe_q <= 1'b0; sda_oe_q <= 1'b0; end
                    S_IDLE:   if (state == S_SP_C) owned <= 1'b0;
                    default:  ;
                endcase
            end
        end
    end
    assign scl_oe = scl_oe_q;
    assign sda_oe = sda_oe_q;

    // ── status ──
    assign hwif_in.RXDATA.data.next      = rxdata_q;
    assign hwif_in.STATUS.busy.next      = bus_busy;
    assign hwif_in.STATUS.tip.next       = (state != S_IDLE);
    assign hwif_in.STATUS.rx_ack.next    = rx_ack_q;
    assign hwif_in.STATUS.arb_lost.hwset = ctl_en & arb_lost;
    assign hwif_in.STATUS.done.hwset     = ctl_en & (arb_lost | cmd_end);

    assign irq = hwif_out.CTRL.ien.value & hwif_out.STATUS.done.value;

endmodule
`default_nettype wire
