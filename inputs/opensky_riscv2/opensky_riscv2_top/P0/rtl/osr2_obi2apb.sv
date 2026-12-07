// osr2_obi2apb — OBI subordinate -> APB4 manager bridge (opensky_riscv2 glue).
// One transaction at a time: the bridge grants while idle; a request is registered
// (address, write, byte enables, write data, ID); then one APB transfer (SETUP, ACCESS until
// PREADY); the response (PRDATA, PSLVERR -> OBI err) is registered and returned as rvalid one
// cycle after the access completes. Latency: grant + 3 cycles + slave wait states.
//   pstrb = OBI be on writes, 0 on reads (APB4); pprot = 3'b000 (normal, secure, data).
// FSM: IDLE -(req)-> SETUP -> ACCESS -(pready)-> RESP -> IDLE.
`default_nettype none

module osr2_obi2apb
    import osr2_pkg::*;
(
    input  wire              clk_i,
    input  wire              rst_ni,
    input  osr2_obi_req_t    obi_req_i,
    output osr2_obi_rsp_t    obi_rsp_o,
    output osr2_apb_req_t    apb_req_o,
    input  osr2_apb_resp_t   apb_rsp_i
);
    typedef enum logic [1:0] {S_IDLE, S_SETUP, S_ACCESS, S_RESP} state_e;
    state_e      state_q;
    logic [31:0] addr_q, wdata_q, rdata_q;
    logic [3:0]  be_q;
    logic        we_q, err_q, aid_q;
    logic        gnt;

    assign gnt = (state_q == S_IDLE);                // ready when idle (independent of req)

    always_ff @(posedge clk_i or negedge rst_ni) begin
        if (!rst_ni) begin
            state_q <= S_IDLE;
            addr_q  <= 32'd0;
            wdata_q <= 32'd0;
            be_q    <= 4'd0;
            we_q    <= 1'b0;
            aid_q   <= 1'b0;
            rdata_q <= 32'd0;
            err_q   <= 1'b0;
        end else begin
            unique case (state_q)
                S_IDLE: if (obi_req_i.req) begin
                    addr_q  <= obi_req_i.a.addr;
                    wdata_q <= obi_req_i.a.wdata;
                    be_q    <= obi_req_i.a.be;
                    we_q    <= obi_req_i.a.we;
                    aid_q   <= obi_req_i.a.aid;
                    state_q <= S_SETUP;
                end
                S_SETUP:  state_q <= S_ACCESS;
                S_ACCESS: if (apb_rsp_i.pready) begin
                    rdata_q <= we_q ? 32'd0 : apb_rsp_i.prdata;
                    err_q   <= apb_rsp_i.pslverr;
                    state_q <= S_RESP;
                end
                default:  state_q <= S_IDLE;        // S_RESP
            endcase
        end
    end

    always_comb begin
        apb_req_o         = '0;
        apb_req_o.paddr   = {addr_q[31:2], 2'b00};
        apb_req_o.pprot   = 3'b000;
        apb_req_o.psel    = (state_q == S_SETUP) || (state_q == S_ACCESS);
        apb_req_o.penable = (state_q == S_ACCESS);
        apb_req_o.pwrite  = we_q;
        apb_req_o.pwdata  = wdata_q;
        apb_req_o.pstrb   = we_q ? be_q : 4'b0000;
    end

    always_comb begin
        obi_rsp_o          = '0;
        obi_rsp_o.gnt      = gnt;
        obi_rsp_o.rvalid   = (state_q == S_RESP);
        obi_rsp_o.r.rdata  = rdata_q;
        obi_rsp_o.r.err    = err_q;
        obi_rsp_o.r.rid    = aid_q;
    end

    logic unused_obi2apb;
    assign unused_obi2apb = ^{obi_req_i.a.a_optional, addr_q[1:0]};
endmodule

`default_nettype wire
