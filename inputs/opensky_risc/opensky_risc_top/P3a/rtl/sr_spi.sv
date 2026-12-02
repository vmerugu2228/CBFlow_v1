// sr_spi — generated scaffold (spec2rtl): ports, register block and memories from
// sr_spi.spec.yaml. Fill the logic; keep the port list as the spec defines it.
`default_nettype none
module sr_spi
    import sr_spi_regs_pkg::*;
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
    output wire         irq,  // level interrupt = |(IP & IE)
    output wire         sck,  // serial clock (idle = CTRL.cpol)
    output wire         mosi,  // master out
    input  wire         miso,  // master in (asynchronous pad input)
    output wire [3:0]   csn  // chip selects, active low
);

    // ── registers (generated register block) ──
    sr_spi_regs__in_t  hwif_in;
    sr_spi_regs__out_t hwif_out;

    // Offsets above the register block's 5-bit map (0x020-0xFFF) are steered to
    // the unmapped offset 0x1C: they read 0, ignore writes, no pslverr.
    wire [4:0] regs_paddr = (s_apb_paddr[11:5] != 7'd0) ? 5'h1C : s_apb_paddr[4:0];

    sr_spi_regs u_regs (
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
    // ── miso pad synchroniser (2 flops) ──
    logic miso_meta, miso_s;
    always_ff @(posedge clk) begin
        if (rst) begin
            miso_meta <= 1'b0;
            miso_s    <= 1'b0;
        end else begin
            miso_meta <= miso;
            miso_s    <= miso_meta;
        end
    end

    // ── control ──
    wire        ctl_en   = hwif_out.CTRL.enable.value;
    wire        ctl_cpol = hwif_out.CTRL.cpol.value;
    wire        ctl_cpha = hwif_out.CTRL.cpha.value;
    wire        ctl_lsb  = hwif_out.CTRL.lsb_first.value;
    wire [1:0]  ctl_frm  = hwif_out.CTRL.frame.value;
    wire [1:0]  ctl_cs   = hwif_out.CTRL.cs.value;
    wire        ctl_hold = hwif_out.CTRL.cs_hold.value;
    wire [15:0] ctl_div  = hwif_out.DIV.div.value;

    // ── FIFOs ──
    // TXDATA: the written word is in the register one cycle after swmod
    logic tx_push;
    always_ff @(posedge clk) begin
        if (rst) tx_push <= 1'b0;
        else     tx_push <= hwif_out.TXDATA.data.swmod;
    end

    logic        tx_pop;
    wire  [31:0] tx_head;
    wire         tx_empty, tx_full;
    sr_spi_fifo u_tx_fifo (
        .clk(clk), .rst(rst),
        .push(tx_push), .wdata(hwif_out.TXDATA.data.value),
        .pop(tx_pop), .rdata(tx_head),
        .empty(tx_empty), .full(tx_full)
    );

    logic        rx_done;           // last bit of a frame shifted in
    logic [31:0] rx_word;
    wire  [31:0] rx_head;
    wire         rx_empty, rx_full;
    wire         rx_pop = hwif_out.RXDATA.data.swacc;
    sr_spi_fifo u_rx_fifo (
        .clk(clk), .rst(rst),
        .push(rx_done), .wdata(rx_word),
        .pop(rx_pop), .rdata(rx_head),
        .empty(rx_empty), .full(rx_full)
    );
    assign hwif_in.RXDATA.data.next = rx_empty ? 32'd0 : rx_head;

    // ── frame engine ──
    typedef enum logic [2:0] {
        S_IDLE,     // chip selects high, sck = cpol
        S_SHIFT,    // chip select low; an sck edge every half period
        S_TRAIL,    // half a period after the last edge; wait for the last miso bit
        S_HOLD,     // cs_hold: chip select kept low, waiting for the next frame
        S_GAP       // chip select high for half a period
    } state_t;

    state_t      state;
    logic [15:0] hcnt;          // half-period down counter
    logic [5:0]  edge_cnt;      // sck edge number inside the frame (0 .. 2 x bits - 1)
    logic        f_cpha, f_lsb;
    logic [1:0]  f_frm;
    logic [31:0] tx_sh;
    logic        sck_q, mosi_q;
    logic [3:0]  csn_q;
    logic        rx_wait;       // the frame's last miso bit is still in the sample pipe

    wire        half_tick  = (hcnt == 16'd0);
    // a frame starts from idle only once sck shows the programmed idle level
    wire        start_idle = (state == S_IDLE) & ctl_en & ~tx_empty & (sck_q == ctl_cpol);
    wire        start_hold = (state == S_HOLD) & ctl_en & ctl_hold & ~tx_empty;
    wire        frame_load = start_idle | start_hold;
    assign tx_pop = frame_load;

    // frame word aligned so that the next bit to send is tx_sh[31] (MSB first)
    // or tx_sh[0] (LSB first)
    logic [31:0] load_word;
    always_comb begin
        load_word = tx_head;
        if (!ctl_lsb) begin
            case (ctl_frm)
                2'd0:    load_word = {tx_head[7:0], 24'd0};
                2'd1:    load_word = {tx_head[15:0], 16'd0};
                default: load_word = tx_head;
            endcase
        end
    end
    wire [31:0] load_shifted = ctl_lsb ? {1'b0, load_word[31:1]} : {load_word[30:0], 1'b0};
    wire        load_bit     = ctl_lsb ? load_word[0] : load_word[31];
    wire [31:0] tx_shifted   = f_lsb ? {1'b0, tx_sh[31:1]} : {tx_sh[30:0], 1'b0};
    wire        tx_bit       = f_lsb ? tx_sh[0] : tx_sh[31];

    logic [5:0] last_edge;
    always_comb begin
        case (f_frm)
            2'd0:    last_edge = 6'd15;
            2'd1:    last_edge = 6'd31;
            default: last_edge = 6'd63;
        endcase
    end
    wire do_edge     = (state == S_SHIFT) & half_tick;
    wire edge_sample = do_edge & (edge_cnt[0] == f_cpha);
    wire edge_shift  = do_edge & (edge_cnt[0] != f_cpha) & ~(edge_cnt == last_edge);
    wire edge_last   = do_edge & (edge_cnt == last_edge);

    always_ff @(posedge clk) begin
        if (rst) begin
            state    <= S_IDLE;
            hcnt     <= 16'd0;
            edge_cnt <= 6'd0;
            f_cpha   <= 1'b0;
            f_lsb    <= 1'b0;
            f_frm    <= 2'd0;
            tx_sh    <= 32'd0;
            sck_q    <= 1'b0;
            mosi_q   <= 1'b0;
            csn_q    <= 4'hF;
        end else begin
            if (half_tick) hcnt <= ctl_div;
            else           hcnt <= hcnt - 16'd1;

            if (frame_load) begin
                state    <= S_SHIFT;
                hcnt     <= ctl_div;
                edge_cnt <= 6'd0;
                f_cpha   <= ctl_cpha;
                f_lsb    <= ctl_lsb;
                f_frm    <= ctl_frm;
                if (ctl_cpha) begin
                    tx_sh <= load_word;
                end else begin
                    tx_sh  <= load_shifted;
                    mosi_q <= load_bit;
                end
                if (start_idle) begin
                    csn_q <= ~(4'b0001 << ctl_cs);
                end
            end else begin
                case (state)
                    S_IDLE: begin
                        sck_q <= ctl_cpol;
                        hcnt  <= ctl_div;
                    end
                    S_SHIFT: begin
                        if (do_edge) begin
                            sck_q    <= ~sck_q;
                            edge_cnt <= edge_cnt + 6'd1;
                            if (edge_shift) begin
                                mosi_q <= tx_bit;
                                tx_sh  <= tx_shifted;
                            end
                            if (edge_last) state <= S_TRAIL;
                        end
                    end
                    S_TRAIL: begin
                        // stay until the half period is over and the last miso
                        // bit has left the synchroniser pipe
                        if (half_tick && !rx_wait) begin
                            if (ctl_en && ctl_hold) begin
                                state <= S_HOLD;
                            end else begin
                                state <= S_GAP;
                                csn_q <= 4'hF;
                            end
                        end else if (half_tick) begin
                            hcnt <= 16'd0;
                        end
                    end
                    S_HOLD: begin
                        hcnt <= ctl_div;
                        if (!ctl_en || !ctl_hold) begin
                            state <= S_GAP;
                            csn_q <= 4'hF;
                        end
                    end
                    S_GAP: begin
                        if (half_tick) state <= S_IDLE;
                    end
                    default: state <= S_IDLE;
                endcase
            end
        end
    end
    assign sck  = sck_q;
    assign mosi = mosi_q;
    assign csn  = csn_q;

    // ── receive: the sample strobe is delayed 3 cycles so that the bit shifted
    // in is the miso pin one clk cycle after the sampling sck edge left the block
    logic [2:0]  samp_d, last_d;
    logic        r_lsb;
    logic [1:0]  r_frm;
    logic [31:0] rx_sh;
    wire         samp_last = edge_sample & ((edge_cnt == last_edge) | (edge_cnt == last_edge
        - 6'd1));
    wire [31:0]  rx_nxt    = r_lsb ? {miso_s, rx_sh[31:1]} : {rx_sh[30:0], miso_s};

    always_comb begin
        rx_word = rx_nxt;
        if (r_lsb) begin
            case (r_frm)
                2'd0:    rx_word = {24'd0, rx_nxt[31:24]};
                2'd1:    rx_word = {16'd0, rx_nxt[31:16]};
                default: rx_word = rx_nxt;
            endcase
        end
    end
    assign rx_done = samp_d[2] & last_d[2];

    always_ff @(posedge clk) begin
        if (rst) begin
            samp_d  <= 3'd0;
            last_d  <= 3'd0;
            r_lsb   <= 1'b0;
            r_frm   <= 2'd0;
            rx_sh   <= 32'd0;
            rx_wait <= 1'b0;
        end else begin
            samp_d <= {samp_d[1:0], edge_sample};
            last_d <= {last_d[1:0], samp_last};
            if (frame_load) begin
                // the previous frame's last bit is in before a new frame loads
                r_lsb   <= ctl_lsb;
                r_frm   <= ctl_frm;
                rx_wait <= 1'b1;
            end
            if (samp_d[2]) rx_sh <= rx_done ? 32'd0 : rx_nxt;
            if (rx_done)   rx_wait <= 1'b0;
        end
    end

    // ── status and interrupts ──
    wire engine_busy = (state == S_SHIFT) | (state == S_TRAIL) | (state == S_GAP);
    assign hwif_in.STATUS.busy.next     = engine_busy | (ctl_en & ~tx_empty);
    assign hwif_in.STATUS.tx_full.next  = tx_full;
    assign hwif_in.STATUS.tx_empty.next = tx_empty;
    assign hwif_in.STATUS.rx_full.next  = rx_full;
    assign hwif_in.STATUS.rx_empty.next = rx_empty;

    assign hwif_in.IP.tx_empty.hwset = ctl_en & tx_empty;
    assign hwif_in.IP.rx_avail.hwset = ctl_en & ~rx_empty;
    assign hwif_in.IP.rx_ovf.hwset   = rx_done & rx_full;

    assign irq = (hwif_out.IP.tx_empty.value & hwif_out.IE.tx_empty.value)
               | (hwif_out.IP.rx_avail.value & hwif_out.IE.rx_avail.value)
               | (hwif_out.IP.rx_ovf.value   & hwif_out.IE.rx_ovf.value);

endmodule
`default_nettype wire
