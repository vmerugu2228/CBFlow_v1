// SR-E1 Wishbone (classic, synchronous) slave to APB4 master: one APB access
// per Wishbone cycle; wbs_ack_o for one clock when the access completes.
`default_nettype none

module sr_wb2apb (
    input  wire logic        clk,
    input  wire logic        rst,
    // Wishbone slave
    input  wire logic        wbs_cyc_i,
    input  wire logic        wbs_stb_i,
    input  wire logic        wbs_we_i,
    input  wire logic [3:0]  wbs_sel_i,
    input  wire logic [31:0] wbs_adr_i,
    input  wire logic [31:0] wbs_dat_i,
    output logic             wbs_ack_o,
    output logic [31:0]      wbs_dat_o,
    // APB4 master
    output logic             psel,
    output logic             penable,
    output logic [11:0]      paddr,
    output logic             pwrite,
    output logic [31:0]      pwdata,
    output logic [3:0]       pstrb,
    output logic [2:0]       pprot,
    input  wire logic [31:0] prdata,
    input  wire logic        pready
);
    typedef enum logic [1:0] {W_IDLE, W_SETUP, W_ACCESS, W_ACK} state_e;
    state_e state_q;

    always_ff @(posedge clk) begin
        if (rst) begin
            state_q   <= W_IDLE;
            wbs_dat_o <= 32'd0;
        end else begin
            unique case (state_q)
                W_IDLE:   if (wbs_cyc_i && wbs_stb_i) state_q <= W_SETUP;
                W_SETUP:  state_q <= W_ACCESS;
                W_ACCESS: if (pready) begin
                    wbs_dat_o <= prdata;
                    state_q   <= W_ACK;
                end
                default:  state_q <= W_IDLE;     // W_ACK
            endcase
        end
    end

    // the Wishbone master holds address / data / we / sel until the acknowledge
    assign psel      = (state_q == W_SETUP) || (state_q == W_ACCESS);
    assign penable   = (state_q == W_ACCESS);
    assign paddr     = {wbs_adr_i[11:2], 2'b00};
    assign pwrite    = wbs_we_i;
    assign pwdata    = wbs_dat_i;
    assign pstrb     = wbs_we_i ? wbs_sel_i : 4'b0000;
    assign pprot     = 3'b001;
    assign wbs_ack_o = (state_q == W_ACK);
    // a 4 KB register window, word addressed
    logic unused_wb;
    assign unused_wb = ^{wbs_adr_i[31:12], wbs_adr_i[1:0]};
endmodule

`default_nettype wire
