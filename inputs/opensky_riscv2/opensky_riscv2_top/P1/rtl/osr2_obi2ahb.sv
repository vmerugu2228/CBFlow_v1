// osr2_obi2ahb — OBI subordinate -> AHB-Lite manager bridge for the QSPI XIP controller
// (EF_QSPI_XIP_CTRL_AHBL, read-only, no HRESP) (opensky_riscv2 glue).
// One transaction at a time: the bridge grants while idle; a read is registered, then one single
// NONSEQ word read: the address phase is held until HREADY (= the slave's HREADYOUT, single
// slave), the data phase waits for HREADYOUT, HRDATA is registered and returned as rvalid in the
// next cycle. Writes (XIP is read / execute only) are granted and answered with an OBI error
// without an AHB transfer.
// FSM: IDLE -(read)-> ADDR -(hready)-> DATA -(hready)-> RESP -> IDLE;  IDLE -(write)-> RESP (err).
`default_nettype none

module osr2_obi2ahb
    import osr2_pkg::*;
(
    input  wire              clk_i,
    input  wire              rst_ni,
    input  osr2_obi_req_t    obi_req_i,
    output osr2_obi_rsp_t    obi_rsp_o,
    // AHB-Lite manager (single subordinate)
    output logic             hsel_o,
    output logic [31:0]      haddr_o,
    output logic [1:0]       htrans_o,
    output logic             hwrite_o,
    output logic             hready_o,
    input  wire              hreadyout_i,
    input  wire  [31:0]      hrdata_i
);
    typedef enum logic [1:0] {S_IDLE, S_ADDR, S_DATA, S_RESP} state_e;
    state_e      state_q;
    logic [31:0] addr_q, rdata_q;
    logic        err_q, aid_q, gnt;

    assign gnt = (state_q == S_IDLE);                // ready when idle (independent of req)

    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            state_q <= S_IDLE;
            addr_q  <= 32'd0;
            rdata_q <= 32'd0;
            err_q   <= 1'b0;
            aid_q   <= 1'b0;
        end else begin
            unique case (state_q)
                S_IDLE: if (obi_req_i.req) begin
                    addr_q  <= {obi_req_i.a.addr[31:2], 2'b00};
                    aid_q   <= obi_req_i.a.aid;
                    err_q   <= obi_req_i.a.we;
                    rdata_q <= 32'd0;
                    state_q <= obi_req_i.a.we ? S_RESP : S_ADDR;
                end
                S_ADDR: if (hreadyout_i) state_q <= S_DATA;
                S_DATA: if (hreadyout_i) begin
                    rdata_q <= hrdata_i;
                    state_q <= S_RESP;
                end
                default: state_q <= S_IDLE;         // S_RESP
            endcase
        end
    end

    assign hsel_o   = (state_q == S_ADDR);
    assign htrans_o = (state_q == S_ADDR) ? 2'b10 : 2'b00;   // NONSEQ / IDLE
    assign haddr_o  = addr_q;
    assign hwrite_o = 1'b0;
    assign hready_o = hreadyout_i;

    always_comb begin
        obi_rsp_o          = '0;
        obi_rsp_o.gnt      = gnt;
        obi_rsp_o.rvalid   = (state_q == S_RESP);
        obi_rsp_o.r.rdata  = rdata_q;
        obi_rsp_o.r.err    = err_q;
        obi_rsp_o.r.rid    = aid_q;
    end

    logic unused_obi2ahb;
    assign unused_obi2ahb = ^{obi_req_i.a.be, obi_req_i.a.wdata, obi_req_i.a.a_optional};
endmodule

`default_nettype wire
