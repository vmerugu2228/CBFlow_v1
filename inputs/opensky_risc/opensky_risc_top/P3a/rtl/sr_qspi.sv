// sr_qspi — generated scaffold (spec2rtl): ports, register block and memories from
// sr_qspi.spec.yaml. Fill the logic; keep the port list as the spec defines it.
`default_nettype none
module sr_qspi
    import sr_qspi_regs_pkg::*;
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
    output wire         irq,  // level interrupt = IE[0] & IP[0] (manual transfer done)
    output wire         sck,  // flash clock (flop output, idle low), clk / (2 x (DIV + 1))
    output wire         csn,  // flash chip select, active low (flop output, reset 1)
    input  wire [3:0]   io_i,  // flash data pads in (asynchronous; io[1] = MISO in single mode)
    output wire [3:0]   io_o,  // flash data pads out (flop outputs; io[0] = MOSI in single mode)
    output wire [3:0]   io_oe,  // flash data pads output enable, 1 = driven (flop outputs)
    input  wire         hsel,  // XIP AHB-Lite slave: select
    input  wire         hready,  // XIP AHB-Lite: bus ready in
    input  wire [31:0]  haddr,  // XIP AHB-Lite: address (bits [23:0] used)
    input  wire [1:0]   htrans,  // XIP AHB-Lite: transfer type (bit 1 = NONSEQ / SEQ)
    input  wire         hwrite,  // XIP AHB-Lite: 1 = write (answered with an error)
    input  wire [2:0]   hsize,  // XIP AHB-Lite: size (ignored: the aligned word is returned)
    output wire [31:0]  hrdata,  // XIP AHB-Lite: read data, the aligned 32-bit word
    output wire         hreadyout,  // XIP AHB-Lite: slave ready (1 when idle)
    output wire         hresp  // XIP AHB-Lite: 1 = error (2-cycle response)
);

    // ── registers (generated register block) ──
    sr_qspi_regs__in_t  hwif_in;
    sr_qspi_regs__out_t hwif_out;

    // The register block decodes paddr[4:0]; the rest of the 4 KB page has no
    // register: such an access completes at once, reads 0 and writes nothing.
    wire        apb_hit = (s_apb_paddr[11:5] == 7'd0);
    wire        reg_pready;
    wire [31:0] reg_prdata;
    wire        reg_pslverr;

    sr_qspi_regs u_regs (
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

    // ── configuration ──
    wire        xip_en   = hwif_out.CTRL.xip_en.value;
    wire [7:0]  cmd      = hwif_out.CTRL.cmd.value;
    // line-read format latched when the read starts: a CTRL write during a read only
    // discards that line (F10); the pins keep the roles of the transfer in flight
    logic [1:0] x_mode;
    logic [3:0] x_dummy;
    logic       x_addr4;
    wire [1:0]  mode     = x_mode;
    wire [3:0]  dummy    = x_dummy;
    wire        m_quad   = mode[1];                         // mode 2 (and 3)
    wire        m_dual   = (mode == 2'd1);
    wire        aq       = m_quad & x_addr4;                // address on 4 lines
    wire        ctrl_wr  = hwif_out.CTRL.xip_en.swmod | hwif_out.CTRL.mode.swmod |
                           hwif_out.CTRL.dummy.swmod  | hwif_out.CTRL.cmd.swmod  |
                           hwif_out.CTRL.addr4.swmod;
    wire [7:0]  div      = hwif_out.DIV.div.value;
    wire [7:0]  man_tx   = hwif_out.MANUAL.tx.value;
    wire        man_keep = hwif_out.MANUAL.keep_cs.value;

    // Pads while no transfer drives them: io[0] low, io[1] input, io[3:2]
    // (WP# / HOLD# of a flash that is not in quad mode) high.
    localparam logic [3:0] IoOIdle  = 4'b1100;
    localparam logic [3:0] IoOeIdle = 4'b1101;

    // SCK cycles of the data phase of a line read (16 bytes)
    wire [7:0]  data_cycles = m_quad ? 8'd32 : (m_dual ? 8'd64 : 8'd128);
    // pads during released dummy cycles and the data phase
    wire [3:0]  rel_oe      = m_quad ? 4'b0000 : (m_dual ? 4'b1100 : 4'b1101);

    // ── serial engine state ──
    typedef enum logic [2:0] {
        S_IDLE  = 3'd0,     // no transfer (csn high, or low after a keep-CS manual byte)
        S_CSH   = 3'd1,     // line read: csn high for one half period (it was left low)
        S_CMD   = 3'd2,     // line read: command byte, io[0]
        S_ADDR  = 3'd3,     // line read: 24-bit address, io[0] or io[3:0]
        S_DUMMY = 3'd4,     // line read: dummy cycles
        S_DATA  = 3'd5,     // line read: 16 data bytes in
        S_MAN   = 3'd6,     // manual byte: out on io[0], in on io[1]
        S_END   = 3'd7      // csn high (unless keep CS), wait for the receive pipeline
    } state_e;

    state_e      state, n_state;
    logic [7:0]  cnt;               // clk cycles in the current SCK half period
    logic [7:0]  bcnt, n_bcnt;      // SCK cycles left in the current phase
    logic [31:0] txsr, n_txsr;      // transmit shift register (MSB first)
    logic        sck_q, csn_q;
    logic [3:0]  io_o_q, io_oe_q, n_io_o, n_io_oe;
    logic        is_man;            // the running / last transfer is a manual byte
    logic        kill;              // the running line read must not be validated
    logic [1:0]  rr, victim;        // round-robin pointer, line being read

    assign sck   = sck_q;
    assign csn   = csn_q;
    assign io_o  = io_o_q;
    assign io_oe = io_oe_q;

    // ── prefetch buffer ──
    logic [3:0]   valid;
    logic [19:0]  tag  [4];
    logic [127:0] line [4];

    // ── AHB-Lite XIP slave ──
    logic        dph;               // a transfer is in its data phase
    logic        dph_first;         // first cycle of the data phase
    logic        dph_err;           // it is answered with an error
    logic        err2;              // second cycle of the error response
    logic [19:0] req_tag;
    logic [1:0]  req_word;
    logic        last_hit;

    // P1 timing: the data phase answers from a registered line match (hv_q), taken
    // from haddr in the address phase and re-checked every cycle while the
    // transfer waits for a line read (the line read's own completion sets its
    // match at the same edge). Lines are only filled, validated or
    // invalidated while no XIP address phase can be in progress (a waiting XIP
    // transfer holds hready low; CTRL writes come through the APB bridge, and the
    // bus runs one transfer at a time), so a match registered in the address phase
    // still holds in the data phase. hreadyout / hrdata no longer go through the
    // tag compares.
    logic [3:0]   hit_vec, hv_a, hv_q;
    logic         fill_done;        // a line read completes: its line becomes valid at this edge
    logic [127:0] hit_line;
    always_comb begin
        hit_line = 128'd0;
        for (int i = 0; i < 4; i++) begin
            hit_vec[i] = valid[i] && (tag[i] == req_tag);
            hv_a[i]    = valid[i] && (tag[i] == haddr[23:4]);
            if (hv_q[i]) hit_line = hit_line | line[i];
        end
    end
    wire        hit      = |hit_vec;
    wire        hit_q    = |hv_q;
    wire [31:0] hit_word = hit_line[{req_word, 5'd0} +: 32];

    wire        acc      = hsel & hready & htrans[1];
    assign hreadyout = !dph ? 1'b1 : (dph_err ? err2 : hit_q);
    assign hresp     = dph & dph_err;
    assign hrdata    = (dph && !dph_err) ? hit_word : 32'd0;

    always_ff @(posedge clk) begin
        if (rst) begin
            dph       <= 1'b0;
            dph_first <= 1'b0;
            dph_err   <= 1'b0;
            err2      <= 1'b0;
            req_tag   <= 20'd0;
            req_word  <= 2'd0;
            last_hit  <= 1'b0;
            hv_q      <= 4'd0;
        end else begin
            dph_first <= 1'b0;
            if (dph && dph_err) err2 <= 1'b1;
            if (dph && !hreadyout) begin
                // waiting: line read or first error cycle. The line being read (tag =
                // req_tag since fill_start) matches at the edge it becomes valid, so
                // a miss answers in the same cycle as before (D7 wait states)
                hv_q      <= hit_vec | ({4{fill_done}} & (4'b0001 << victim));
            end else if (acc) begin
                dph       <= 1'b1;
                dph_first <= 1'b1;
                dph_err   <= hwrite | ~xip_en;
                err2      <= 1'b0;
                req_tag   <= haddr[23:4];
                req_word  <= haddr[3:2];
                hv_q      <= hv_a;
            end else begin
                dph <= 1'b0;
            end
            if (dph_first && !dph_err) last_hit <= hit;
        end
    end

    // ── transfer starts ──
    wire fill_start = dph & ~dph_err & ~hit & (state == S_IDLE);
    wire man_start  = hwif_out.MANUAL.start.value & ~xip_en & (state == S_IDLE) & ~fill_start;
    wire inv        = man_start | ctrl_wr;      // invalidate all lines

    // ── SCK half-period counter and edges ──
    wire tick     = (cnt >= div);
    wire shifting = (state == S_CMD) | (state == S_ADDR) | (state == S_DUMMY) |
                    (state == S_DATA) | (state == S_MAN);
    wire rise     = shifting & tick & ~sck_q;   // sck goes high at the next clk edge
    wire fall     = shifting & tick &  sck_q;   // sck goes low, outputs advance
    wire last     = (bcnt == 8'd1);

    // ── receive pipeline ──
    // sync1 samples the pads at the clk edge at which sck rises (the flash has
    // changed them at the previous falling sck edge, DIV + 1 clk cycles before);
    // the sample is in sync2 one cycle later and is shifted in one cycle after
    // that (smp_d2). No dependence on a pad / board delay.
    logic [3:0] sync1, sync2;
    logic       smp_d1, smp_d2;
    logic [7:0] rxsr, rx_nxt;
    logic [2:0] rxb;                // bits of the current byte already received
    logic       byte_done;
    wire        rx_single = is_man | (mode == 2'd0);
    wire        rx_dual   = ~is_man & m_dual;

    always_comb begin
        if (rx_single) begin
            rx_nxt    = {rxsr[6:0], sync2[1]};
            byte_done = (rxb == 3'd7);
        end else if (rx_dual) begin
            rx_nxt    = {rxsr[5:0], sync2[1:0]};
            byte_done = (rxb == 3'd6);
        end else begin
            rx_nxt    = {rxsr[3:0], sync2[3:0]};
            byte_done = (rxb == 3'd4);
        end
    end

    wire end_exit = (state == S_END) & tick & ~smp_d1 & ~smp_d2;
    assign fill_done = end_exit & ~is_man & ~kill;

    always_ff @(posedge clk) begin
        if (rst) begin
            sync1  <= 4'd0;
            sync2  <= 4'd0;
            smp_d1 <= 1'b0;
            smp_d2 <= 1'b0;
            rxsr   <= 8'd0;
            rxb    <= 3'd0;
        end else begin
            sync1  <= io_i;
            sync2  <= sync1;
            smp_d1 <= rise & ((state == S_DATA) | (state == S_MAN));
            smp_d2 <= smp_d1;
            if (state == S_IDLE) begin
                rxb <= 3'd0;
            end else if (smp_d2) begin
                rxsr <= rx_nxt;
                rxb  <= byte_done ? 3'd0 : (rxb + (rx_single ? 3'd1 : (rx_dual ? 3'd2 : 3'd4)));
            end
        end
    end

    // line data: the bytes arrive lowest address first and are shifted in from
    // the top, so after 16 bytes the first one is in bits [7:0]
    always_ff @(posedge clk) begin
        if (smp_d2 && byte_done && !is_man)
            line[victim] <= {rx_nxt, line[victim][127:8]};
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            valid <= 4'd0;
            for (int i = 0; i < 4; i++) tag[i] <= 20'd0;
        end else begin
            if (fill_start) begin
                valid[rr] <= 1'b0;
                tag[rr]   <= req_tag;
            end
            if (end_exit && !is_man && !kill) valid[victim] <= 1'b1;
            if (inv) valid <= 4'd0;
        end
    end

    // ── next SCK cycle (evaluated at a falling edge) ──
    always_comb begin
        n_state = state;
        n_bcnt  = bcnt - 8'd1;
        n_txsr  = ((state == S_ADDR) && aq) ? {txsr[27:0], 4'd0} : {txsr[30:0], 1'b0};
        if (last) begin
            unique case (state)
                S_CMD: begin
                    n_state = S_ADDR;
                    n_bcnt  = aq ? 8'd6 : 8'd24;
                end
                S_ADDR: begin
                    if (dummy != 4'd0) begin
                        n_state = S_DUMMY;
                        n_bcnt  = {4'd0, dummy};
                    end else begin
                        n_state = S_DATA;
                        n_bcnt  = data_cycles;
                    end
                end
                S_DUMMY: begin
                    n_state = S_DATA;
                    n_bcnt  = data_cycles;
                end
                default: n_state = S_END;       // S_DATA, S_MAN
            endcase
        end
        n_io_o  = IoOIdle;
        n_io_oe = IoOeIdle;
        unique case (n_state)
            S_CMD, S_MAN: n_io_o[0] = n_txsr[31];
            S_ADDR: begin
                if (aq) begin
                    n_io_o  = n_txsr[31:28];
                    n_io_oe = 4'b1111;
                end else begin
                    n_io_o[0] = n_txsr[31];
                end
            end
            S_DUMMY: begin
                // 4-line address: the first two dummy cycles are the mode byte,
                // driven 0xFF (no continuous-read mode); then released
                if (aq && (({1'b0, n_bcnt[3:0]} + 5'd2) > {1'b0, dummy})) begin
                    n_io_o  = 4'b1111;
                    n_io_oe = 4'b1111;
                end else begin
                    n_io_oe = rel_oe;
                end
            end
            S_DATA: n_io_oe = rel_oe;
            default: ;
        endcase
    end

    always_ff @(posedge clk) begin
        if (rst) begin
            state   <= S_IDLE;
            cnt     <= 8'd0;
            bcnt    <= 8'd0;
            txsr    <= 32'd0;
            sck_q   <= 1'b0;
            csn_q   <= 1'b1;
            io_o_q  <= IoOIdle;
            io_oe_q <= IoOeIdle;
            is_man  <= 1'b0;
            kill    <= 1'b0;
            rr      <= 2'd0;
            victim  <= 2'd0;
            x_mode  <= 2'd0;
            x_dummy <= 4'd0;
            x_addr4 <= 1'b0;
        end else begin
            cnt <= tick ? 8'd0 : (cnt + 8'd1);
            if (inv) kill <= 1'b1;
            unique case (state)
                S_IDLE: begin
                    io_o_q  <= IoOIdle;
                    io_oe_q <= IoOeIdle;
                    if (fill_start) begin
                        victim  <= rr;
                        rr      <= rr + 2'd1;
                        x_mode  <= hwif_out.CTRL.mode.value;
                        x_dummy <= hwif_out.CTRL.dummy.value;
                        x_addr4 <= hwif_out.CTRL.addr4.value;
                        kill   <= ctrl_wr;
                        is_man <= 1'b0;
                        cnt    <= 8'd0;
                        bcnt   <= 8'd8;
                        txsr   <= {cmd, req_tag, 4'd0};
                        if (!csn_q) begin
                            csn_q <= 1'b1;          // left low by a keep-CS manual byte
                            state <= S_CSH;
                        end else begin
                            csn_q     <= 1'b0;
                            io_o_q[0] <= cmd[7];
                            state     <= S_CMD;
                        end
                    end else if (man_start) begin
                        is_man    <= 1'b1;
                        cnt       <= 8'd0;
                        bcnt      <= 8'd8;
                        txsr      <= {man_tx, 24'd0};
                        csn_q     <= 1'b0;
                        io_o_q[0] <= man_tx[7];
                        state     <= S_MAN;
                    end
                end
                S_CSH: begin
                    if (tick) begin
                        csn_q     <= 1'b0;
                        io_o_q[0] <= txsr[31];
                        state     <= S_CMD;
                    end
                end
                S_END: begin
                    if (end_exit) state <= S_IDLE;
                end
                default: begin                      // shifting states
                    if (rise) sck_q <= 1'b1;
                    if (fall) begin
                        sck_q <= 1'b0;
                        state <= n_state;
                        bcnt  <= n_bcnt;
                        txsr  <= n_txsr;
                        if (n_state == S_END) begin
                            // pads back to idle with the chip select (F2)
                            if (!(is_man && man_keep)) csn_q <= 1'b1;
                            io_o_q  <= IoOIdle;
                            io_oe_q <= IoOeIdle;
                        end else begin
                            io_o_q  <= n_io_o;
                            io_oe_q <= n_io_oe;
                        end
                    end
                end
            endcase
        end
    end

    // ── status, interrupt ──
    assign hwif_in.STATUS.busy.next  = (state != S_IDLE) | man_start;
    assign hwif_in.STATUS.hit.next   = last_hit;
    assign hwif_in.MANUAL_RX.rx.next = rx_nxt;
    assign hwif_in.MANUAL_RX.rx.we   = smp_d2 & byte_done & is_man;
    assign hwif_in.IP.done.hwset     = end_exit & is_man;
    assign irq = hwif_out.IE.done.value & hwif_out.IP.done.value;

    // XIP decodes 16 MB of word addresses and returns the aligned word; the RX shifter top bit is
    // shifted out
    logic unused_qspi;
    assign unused_qspi = ^{haddr[31:24], haddr[1:0], htrans[0], hsize, rxsr[7]};
endmodule
`default_nettype wire
