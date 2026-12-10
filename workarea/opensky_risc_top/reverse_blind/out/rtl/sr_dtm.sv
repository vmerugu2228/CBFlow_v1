// SR-E1 JTAG debug transport module (RISC-V debug 0.13.2): IEEE 1149.1 TAP with
// IDCODE, DTMCS, DMI and BYPASS, plus the DMI clock-domain crossing.
//
// Clock domains: the TAP runs on tck, the debug module on clk. A DMI request
// crosses as a data bundle {addr, data, op} that is held stable while a toggle
// goes through a 2-flop synchroniser; the response returns the same way.
// The TAP flops use the pin reset asynchronously (tck may not run during reset).
`default_nettype none

module sr_dtm #(
    parameter logic [31:0] IDCODE = 32'h1000_0001
) (
    // JTAG
    input  wire logic        tck,
    input  wire logic        tms,
    input  wire logic        tdi,
    output logic             tdo,
    output logic             tdo_oe,
    input  wire logic        dbg_disable,   // strap: 1 = every instruction is BYPASS
    input  wire logic        rst_a,         // pin reset, used asynchronously in the tck domain

    // DMI, clk domain
    input  wire logic        clk,
    input  wire logic        rst,
    output logic             dmi_req,       // pulse
    output logic [6:0]       dmi_addr,
    output logic [31:0]      dmi_wdata,
    output logic             dmi_write,     // 1 = write, 0 = read
    input  wire logic        dmi_rsp,       // pulse
    input  wire logic [31:0] dmi_rdata
);
    // ---------------------------------------------------------------- TAP
    typedef enum logic [3:0] {
        T_RESET, T_IDLE, T_SEL_DR, T_CAP_DR, T_SHIFT_DR, T_EX1_DR, T_PAUSE_DR, T_EX2_DR, T_UPD_DR,
        T_SEL_IR, T_CAP_IR, T_SHIFT_IR, T_EX1_IR, T_PAUSE_IR, T_EX2_IR, T_UPD_IR
    } tap_e;
    tap_e tap_q, tap_n;

    always_comb begin
        unique case (tap_q)
            T_RESET:    tap_n = tms ? T_RESET  : T_IDLE;
            T_IDLE:     tap_n = tms ? T_SEL_DR : T_IDLE;
            T_SEL_DR:   tap_n = tms ? T_SEL_IR : T_CAP_DR;
            T_CAP_DR:   tap_n = tms ? T_EX1_DR : T_SHIFT_DR;
            T_SHIFT_DR: tap_n = tms ? T_EX1_DR : T_SHIFT_DR;
            T_EX1_DR:   tap_n = tms ? T_UPD_DR : T_PAUSE_DR;
            T_PAUSE_DR: tap_n = tms ? T_EX2_DR : T_PAUSE_DR;
            T_EX2_DR:   tap_n = tms ? T_UPD_DR : T_SHIFT_DR;
            T_UPD_DR:   tap_n = tms ? T_SEL_DR : T_IDLE;
            T_SEL_IR:   tap_n = tms ? T_RESET  : T_CAP_IR;
            T_CAP_IR:   tap_n = tms ? T_EX1_IR : T_SHIFT_IR;
            T_SHIFT_IR: tap_n = tms ? T_EX1_IR : T_SHIFT_IR;
            T_EX1_IR:   tap_n = tms ? T_UPD_IR : T_PAUSE_IR;
            T_PAUSE_IR: tap_n = tms ? T_EX2_IR : T_PAUSE_IR;
            T_EX2_IR:   tap_n = tms ? T_UPD_IR : T_SHIFT_IR;
            default:    tap_n = tms ? T_SEL_DR : T_IDLE;     // T_UPD_IR
        endcase
    end

    localparam logic [4:0] IrIdcode = 5'h01;
    localparam logic [4:0] IrDtmcs  = 5'h10;
    localparam logic [4:0] IrDmi    = 5'h11;

    logic [4:0]  ir_q, ir_sh_q;
    logic [4:0]  ir_eff;
    logic [40:0] dr_q;                 // shift register (DMI is the longest)
    logic [40:0] dmi_bundle_q;         // {addr[6:0], data[31:0], op[1:0]} held for the crossing
    logic        req_tgl_q;            // request toggle (tck)
    logic        busy_q;               // a request is in flight
    logic [1:0]  stat_q;               // sticky dmistat (0 ok, 3 busy)
    logic [31:0] rsp_data_tck_q;
    logic        ack_s1_q, ack_s2_q, ack_s3_q;   // response toggle synchronised into tck
    logic        dmi_reset, dmi_start;

    assign ir_eff = dbg_disable ? 5'h1F : ir_q;

    // response bundle from the clk domain (stable before its toggle arrives)
    logic        rsp_tgl_q;
    logic [31:0] rsp_data_q;

    assign dmi_reset = (tap_q == T_UPD_DR) && (ir_eff == IrDtmcs) && (dr_q[16] || dr_q[17]);
    assign dmi_start = (tap_q == T_UPD_DR) && (ir_eff == IrDmi) && (dr_q[1:0] == 2'b01
        || dr_q[1:0] == 2'b10)
                     && !busy_q && (stat_q == 2'b00);

    always_ff @(posedge tck or posedge rst_a) begin
        if (rst_a) begin
            tap_q          <= T_RESET;
            ir_q           <= IrIdcode;
            ir_sh_q        <= 5'd0;
            dr_q           <= 41'd0;
            dmi_bundle_q   <= 41'd0;
            req_tgl_q      <= 1'b0;
            busy_q         <= 1'b0;
            stat_q         <= 2'b00;
            rsp_data_tck_q <= 32'd0;
            ack_s1_q       <= 1'b0;
            ack_s2_q       <= 1'b0;
            ack_s3_q       <= 1'b0;
        end else begin
            tap_q    <= tap_n;
            ack_s1_q <= rsp_tgl_q;
            ack_s2_q <= ack_s1_q;
            ack_s3_q <= ack_s2_q;

            // response arrived: capture its data, the request is finished
            if (ack_s2_q != ack_s3_q) begin
                busy_q         <= 1'b0;
                rsp_data_tck_q <= rsp_data_q;
            end

            unique case (tap_q)
                T_RESET:    ir_q <= IrIdcode;
                T_CAP_IR:   ir_sh_q <= 5'b00001;
                T_SHIFT_IR: ir_sh_q <= {tdi, ir_sh_q[4:1]};
                T_UPD_IR:   ir_q <= ir_sh_q;
                T_CAP_DR: begin
                    unique case (ir_eff)
                        IrIdcode: dr_q <= {9'd0, IDCODE};
                        // idle hint 5: the DMI round trip through both synchronisers
                        IrDtmcs:  dr_q <= {9'd0, 17'd0, 3'd5, stat_q, 6'd7, 4'd1};
                        IrDmi: begin
                            // a capture while busy reports busy (sticky) and keeps the old data
                            if (busy_q && !(ack_s2_q != ack_s3_q)) begin
                                dr_q   <= {dmi_bundle_q[40:34], rsp_data_tck_q, 2'b11};
                                stat_q <= 2'b11;
                            end else begin
                                dr_q <= {dmi_bundle_q[40:34],
                                    (ack_s2_q != ack_s3_q) ? rsp_data_q : rsp_data_tck_q, stat_q};
                            end
                        end
                        default:   dr_q <= 41'd0;
                    endcase
                end
                T_SHIFT_DR: begin
                    unique case (ir_eff)
                        IrIdcode, IrDtmcs: dr_q <= {9'd0, tdi, dr_q[31:1]};
                        IrDmi:              dr_q <= {tdi, dr_q[40:1]};
                        default:             dr_q <= {40'd0, tdi};
                    endcase
                end
                T_UPD_DR: begin
                    if (dmi_reset) stat_q <= 2'b00;
                    if (dmi_start) begin
                        dmi_bundle_q <= dr_q;
                        req_tgl_q    <= !req_tgl_q;
                        busy_q       <= 1'b1;
                    end else if ((ir_eff == IrDmi) && (dr_q[1:0] != 2'b00) && busy_q) begin
                        stat_q <= 2'b11;
                    end
                end
                default: ;
            endcase
        end
    end

    // TDO changes on the falling edge of tck
    always_ff @(negedge tck or posedge rst_a) begin
        if (rst_a) begin
            tdo    <= 1'b0;
            tdo_oe <= 1'b0;
        end else begin
            tdo    <= (tap_q == T_SHIFT_IR) ? ir_sh_q[0] : dr_q[0];
            tdo_oe <= (tap_q == T_SHIFT_IR) || (tap_q == T_SHIFT_DR);
        end
    end

    // ---------------------------------------------------------------- clk domain
    logic req_s1_q, req_s2_q, req_s3_q;

    always_ff @(posedge clk) begin
        if (rst) begin
            req_s1_q   <= 1'b0;
            req_s2_q   <= 1'b0;
            req_s3_q   <= 1'b0;
            dmi_req    <= 1'b0;
            dmi_addr   <= 7'd0;
            dmi_wdata  <= 32'd0;
            dmi_write  <= 1'b0;
            rsp_tgl_q  <= 1'b0;
            rsp_data_q <= 32'd0;
        end else begin
            req_s1_q <= req_tgl_q;
            req_s2_q <= req_s1_q;
            req_s3_q <= req_s2_q;
            dmi_req  <= (req_s2_q != req_s3_q);
            if (req_s2_q != req_s3_q) begin
                // the bundle has been stable for at least two clk cycles
                dmi_addr  <= dmi_bundle_q[40:34];
                dmi_wdata <= dmi_bundle_q[33:2];
                dmi_write <= (dmi_bundle_q[1:0] == 2'b10);
            end
            if (dmi_rsp) begin
                rsp_data_q <= dmi_rdata;
                rsp_tgl_q  <= !rsp_tgl_q;
            end
        end
    end
endmodule

`default_nettype wire
