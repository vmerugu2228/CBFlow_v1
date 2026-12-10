// sr_uart — generated scaffold (spec2rtl): ports, register block and memories from
// sr_uart.spec.yaml. Fill the logic; keep the port list as the spec defines it.
`default_nettype none
module sr_uart
    import sr_uart_regs_pkg::*;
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
    output wire         irq,  // level interrupt: OR of the enabled pending sources
    output wire         tx,  // serial transmit data (idle high)
    input  wire         rx  // serial receive data (asynchronous pad input, idle high)
);

    // ── registers (generated register block) ──
    sr_uart_regs__in_t  hwif_in;
    sr_uart_regs__out_t hwif_out;

    // Offsets above the register block's 5-bit map (0x020-0xFFF) are steered to
    // the unmapped offset 0x10: they read 0, ignore writes, no pslverr.
    wire [4:0] regs_paddr = (s_apb_paddr[11:5] != 7'd0) ? 5'h10 : s_apb_paddr[4:0];

    sr_uart_regs u_regs (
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

    // ── rx pad synchroniser (2 flops, idle high) ──
    logic rx_meta, rx_s, rx_s_q;
    always_ff @(posedge clk) begin
        if (rst) begin
            rx_meta <= 1'b1;
            rx_s    <= 1'b1;
            rx_s_q  <= 1'b1;
        end else begin
            rx_meta <= rx;
            rx_s    <= rx_meta;
            rx_s_q  <= rx_s;
        end
    end

    // ── line control ──
    wire [1:0] lcr_wls  = hwif_out.LCR.wls.value;
    wire       lcr_stb  = hwif_out.LCR.stb.value;
    wire       lcr_pen  = hwif_out.LCR.pen.value;
    wire       lcr_eps  = hwif_out.LCR.eps.value;
    wire       lcr_dlab = hwif_out.LCR.dlab.value;
    wire [2:0] last_bit = 3'd4 + {1'b0, lcr_wls};      // index of the last data bit

    // ── external registers: RBR / THR / DLL @ 0x00, IER / DLM @ 0x04 ──
    logic [2:0] ier;
    logic [7:0] dll, dlm;

    wire        data_req = hwif_out.DATA.req;
    wire        data_wr  = data_req &  hwif_out.DATA.req_is_wr;
    wire        data_rd  = data_req & ~hwif_out.DATA.req_is_wr;
    wire [7:0]  data_wd  = hwif_out.DATA.wr_data.data;
    wire [7:0]  data_be  = hwif_out.DATA.wr_biten.data;
    wire        ier_req  = hwif_out.IER.req;
    wire        ier_wr   = ier_req &  hwif_out.IER.req_is_wr;
    wire        ier_rd   = ier_req & ~hwif_out.IER.req_is_wr;
    wire [7:0]  ier_wd   = hwif_out.IER.wr_data.data;
    wire [7:0]  ier_be   = hwif_out.IER.wr_biten.data;

    wire        dll_wr   = data_wr &  lcr_dlab & data_be[0];
    wire        dlm_wr   = ier_wr  &  lcr_dlab & ier_be[0];
    wire        thr_push = data_wr & ~lcr_dlab & data_be[0];
    wire        rbr_pop  = data_rd & ~lcr_dlab;

    always_ff @(posedge clk) begin
        if (rst) begin
            ier <= 3'd0;
            dll <= 8'd1;
            dlm <= 8'd0;
        end else begin
            if (dll_wr) dll <= data_wd;
            if (dlm_wr) dlm <= ier_wd;
            if (ier_wr && !lcr_dlab && ier_be[0]) ier <= ier_wd[2:0];
        end
    end

    // ── FIFOs (depth 8; depth 1 when FCR.fifo_en = 0) ──
    wire        fifo_en = hwif_out.FCR.fifo_en.value;
    logic       fifo_en_q;
    always_ff @(posedge clk) begin
        if (rst) fifo_en_q <= 1'b0;
        else     fifo_en_q <= fifo_en;
    end
    wire        fifo_mode_chg = (fifo_en != fifo_en_q);

    logic       tx_pop;
    wire [7:0]  tx_head;
    wire        tx_empty, tx_full;
    wire [3:0]  tx_level;
    sr_uart_fifo u_tx_fifo (
        .clk(clk), .rst(rst),
        .clr(hwif_out.FCR.tx_clr.value | fifo_mode_chg),
        .deep(fifo_en),
        .push(thr_push), .wdata(data_wd),
        .pop(tx_pop), .rdata(tx_head),
        .empty(tx_empty), .full(tx_full), .level(tx_level)
    );

    logic       rx_push;
    logic [7:0] rx_char;
    wire [7:0]  rx_head;
    wire        rx_empty, rx_full;
    wire [3:0]  rx_level;
    sr_uart_fifo u_rx_fifo (
        .clk(clk), .rst(rst),
        .clr(hwif_out.FCR.rx_clr.value | fifo_mode_chg),
        .deep(fifo_en),
        .push(rx_push), .wdata(rx_char),
        .pop(rbr_pop), .rdata(rx_head),
        .empty(rx_empty), .full(rx_full), .level(rx_level)
    );

    assign hwif_in.DATA.rd_ack                  = data_rd;
    assign hwif_in.DATA.wr_ack                  = data_wr;
    assign hwif_in.DATA.rd_data._reserved_31_8  = 24'd0;
    assign hwif_in.DATA.rd_data.data            = lcr_dlab ? dll : (rx_empty ? 8'd0 : rx_head);
    assign hwif_in.IER.rd_ack                   = ier_rd;
    assign hwif_in.IER.wr_ack                   = ier_wr;
    assign hwif_in.IER.rd_data._reserved_31_8   = 24'd0;
    assign hwif_in.IER.rd_data.data             = lcr_dlab ? dlm : {5'd0, ier};

    // ── baud generator: one tick every {DLM, DLL} clk cycles (16 per bit) ──
    wire [15:0] divisor  = {dlm, dll};
    logic [15:0] baud_cnt;
    wire [16:0] baud_inc = {1'b0, baud_cnt} + 17'd1;
    wire        baud_wrap = (baud_inc >= {1'b0, divisor});
    wire        tick16   = baud_wrap & (divisor != 16'd0);
    always_ff @(posedge clk) begin
        if (rst)                         baud_cnt <= 16'd0;
        else if (dll_wr | dlm_wr)        baud_cnt <= 16'd0;
        else if (baud_wrap)              baud_cnt <= 16'd0;
        else                             baud_cnt <= baud_inc[15:0];
    end

    // ── transmitter ──
    typedef enum logic [2:0] {
        T_IDLE,     // tx high, wait for a character
        T_START,    // start bit (0)
        T_DATA,     // data bits, LSB first
        T_PAR,      // parity bit
        T_STOP      // 1 or 2 stop bits (1)
    } tx_state_t;

    tx_state_t  tx_state;
    logic [3:0] tx_tick;        // 16x tick inside the bit
    logic [2:0] tx_bit;         // data bit index
    logic [7:0] tx_sh;
    logic       tx_par;         // running XOR of the data bits sent
    logic       tx_stop2;       // in the second stop bit
    logic       tx_q;

    wire tx_bit_end = tick16 & (tx_tick == 4'd15);
    wire tx_load    = tick16 & ~tx_empty &
                      ((tx_state == T_IDLE) |
                       ((tx_state == T_STOP) & (tx_tick == 4'd15) & (tx_stop2 | ~lcr_stb)));
    assign tx_pop = tx_load;

    always_ff @(posedge clk) begin
        if (rst) begin
            tx_state <= T_IDLE;
            tx_tick  <= 4'd0;
            tx_bit   <= 3'd0;
            tx_sh    <= 8'd0;
            tx_par   <= 1'b0;
            tx_stop2 <= 1'b0;
            tx_q     <= 1'b1;
        end else begin
            if (tick16 && tx_state != T_IDLE) tx_tick <= tx_tick + 4'd1;
            if (tx_load) begin
                tx_state <= T_START;
                tx_tick  <= 4'd0;
                tx_bit   <= 3'd0;
                tx_sh    <= tx_head;
                tx_par   <= 1'b0;
                tx_stop2 <= 1'b0;
                tx_q     <= 1'b0;
            end else if (tx_bit_end) begin
                case (tx_state)
                    T_START: begin
                        tx_state <= T_DATA;
                        tx_q     <= tx_sh[0];
                        tx_par   <= tx_sh[0];
                        tx_sh    <= {1'b0, tx_sh[7:1]};
                    end
                    T_DATA: begin
                        if (tx_bit == last_bit) begin
                            if (lcr_pen) begin
                                tx_state <= T_PAR;
                                tx_q     <= lcr_eps ? tx_par : ~tx_par;
                            end else begin
                                tx_state <= T_STOP;
                                tx_q     <= 1'b1;
                            end
                        end else begin
                            tx_bit <= tx_bit + 3'd1;
                            tx_q   <= tx_sh[0];
                            tx_par <= tx_par ^ tx_sh[0];
                            tx_sh  <= {1'b0, tx_sh[7:1]};
                        end
                    end
                    T_PAR: begin
                        tx_state <= T_STOP;
                        tx_q     <= 1'b1;
                    end
                    T_STOP: begin
                        if (lcr_stb && !tx_stop2) tx_stop2 <= 1'b1;
                        else                      tx_state <= T_IDLE;
                    end
                    default: tx_state <= T_IDLE;
                endcase
            end
        end
    end
    assign tx = tx_q;

    // ── receiver ──
    typedef enum logic [2:0] {
        R_IDLE,     // wait for a falling edge on rx
        R_START,    // confirm the start bit at mid-bit (tick 8)
        R_DATA,     // sample each data bit at its middle
        R_PAR,      // sample the parity bit
        R_STOP      // sample the first stop bit, push the character
    } rx_state_t;

    rx_state_t  rx_state;
    logic [3:0] rx_tick;
    logic [2:0] rx_bit;
    logic [7:0] rx_sh;
    logic       rx_par;         // running XOR of data bits (+ parity bit)
    logic       rx_done;        // one cycle: character complete
    logic       rx_fe, rx_pe;

    wire rx_sample = tick16 & (rx_tick == 4'd15);

    always_ff @(posedge clk) begin
        if (rst) begin
            rx_state <= R_IDLE;
            rx_tick  <= 4'd0;
            rx_bit   <= 3'd0;
            rx_sh    <= 8'd0;
            rx_par   <= 1'b0;
            rx_done  <= 1'b0;
            rx_fe    <= 1'b0;
            rx_pe    <= 1'b0;
        end else begin
            rx_done <= 1'b0;
            if (tick16 && rx_state != R_IDLE) rx_tick <= rx_tick + 4'd1;
            case (rx_state)
                R_IDLE: begin
                    if (rx_s_q && !rx_s && divisor != 16'd0) begin
                        rx_state <= R_START;
                        rx_tick  <= 4'd0;
                    end
                end
                R_START: begin
                    if (tick16 && rx_tick == 4'd7) begin
                        rx_tick <= 4'd0;
                        rx_bit  <= 3'd0;
                        rx_sh   <= 8'd0;
                        rx_par  <= 1'b0;
                        rx_state <= rx_s ? R_IDLE : R_DATA;
                    end
                end
                R_DATA: begin
                    if (rx_sample) begin
                        rx_sh  <= {rx_s, rx_sh[7:1]};
                        rx_par <= rx_par ^ rx_s;
                        if (rx_bit == last_bit) rx_state <= lcr_pen ? R_PAR : R_STOP;
                        else                    rx_bit   <= rx_bit + 3'd1;
                    end
                end
                R_PAR: begin
                    if (rx_sample) begin
                        rx_par   <= rx_par ^ rx_s;
                        rx_state <= R_STOP;
                    end
                end
                R_STOP: begin
                    if (rx_sample) begin
                        rx_done  <= 1'b1;
                        rx_fe    <= ~rx_s;
                        // even parity: XOR of data + parity = 0; odd: 1
                        rx_pe    <= lcr_pen & (rx_par ^ ~lcr_eps);
                        rx_state <= R_IDLE;
                    end
                end
                default: rx_state <= R_IDLE;
            endcase
        end
    end

    // right-align the character (bits arrive LSB first into the top of rx_sh)
    always_comb begin
        case (lcr_wls)
            2'd0:    rx_char = {3'd0, rx_sh[7:3]};
            2'd1:    rx_char = {2'd0, rx_sh[7:2]};
            2'd2:    rx_char = {1'd0, rx_sh[7:1]};
            default: rx_char = rx_sh;
        endcase
    end
    assign rx_push = rx_done & ~rx_full;

    // ── character timeout: RX data waiting, no push / pop for 4 character times ──
    wire [3:0]  frame_bits = 4'd7 + {2'd0, lcr_wls} + {3'd0, lcr_pen} + {3'd0, lcr_stb};
    wire [9:0]  to_limit   = {frame_bits, 6'd0};        // 4 x 16 x frame_bits ticks
    logic [9:0] to_cnt;
    wire        rx_timeout = (to_cnt >= to_limit);
    always_ff @(posedge clk) begin
        if (rst)                                           to_cnt <= 10'd0;
        else if (!fifo_en || rx_empty || rx_done || rbr_pop) to_cnt <= 10'd0;
        else if (tick16 && !rx_timeout)                    to_cnt <= to_cnt + 10'd1;
    end

    // ── line status ──
    wire lsr_oe = hwif_out.LSR.oe.value;
    wire lsr_pe = hwif_out.LSR.pe.value;
    wire lsr_fe = hwif_out.LSR.fe.value;
    wire tx_idle = tx_empty & (tx_state == T_IDLE);

    assign hwif_in.LSR.dr.next   = ~rx_empty;
    assign hwif_in.LSR.oe.hwset  = rx_done & rx_full;
    assign hwif_in.LSR.pe.hwset  = rx_push & rx_pe;
    assign hwif_in.LSR.fe.hwset  = rx_push & rx_fe;
    assign hwif_in.LSR.thre.next = tx_empty;
    assign hwif_in.LSR.temt.next = tx_idle;

    // ── interrupts ──
    logic [3:0] rx_trig;
    always_comb begin
        case ({fifo_en, hwif_out.FCR.rx_trig.value})
            3'b101:  rx_trig = 4'd2;
            3'b110:  rx_trig = 4'd4;
            3'b111:  rx_trig = 4'd6;
            default: rx_trig = 4'd1;
        endcase
    end
    wire int_ls   = ier[2] & (lsr_oe | lsr_pe | lsr_fe);
    wire int_rda  = ier[0] & (rx_level >= rx_trig);
    wire int_to   = ier[0] & rx_timeout;
    wire int_thre = ier[1] & tx_empty;

    logic [2:0] iir_id;
    always_comb begin
        if (int_ls)        iir_id = 3'd3;
        else if (int_rda)  iir_id = 3'd2;
        else if (int_to)   iir_id = 3'd6;
        else if (int_thre) iir_id = 3'd1;
        else               iir_id = 3'd0;
    end
    assign irq = int_ls | int_rda | int_to | int_thre;
    assign hwif_in.IIR.nint.next = ~irq;
    assign hwif_in.IIR.id.next   = iir_id;

    // byte lane 0 only (8-bit registers); TX FIFO full / level are not exported
    logic unused_uart;
    assign unused_uart = ^{data_be[7:1], ier_be[7:1], tx_full, tx_level};
endmodule
`default_nettype wire
