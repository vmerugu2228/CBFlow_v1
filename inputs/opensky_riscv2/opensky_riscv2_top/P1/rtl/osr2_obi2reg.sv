// osr2_obi2reg — OBI subordinate -> register interface of the pulp CLINT (opensky_riscv2 glue).
// The pool clint (pulp_clint v0.3.0) takes its register port as APB4 request / response structs
// (type parameters apb_req_t / apb_rsp_t); this bridge gives the CLINT its own OBI target in
// osr2_periph (64 KB window 0x0200_0000: msip 0x0, mtimecmp 0x4000, mtime 0xBFF8) through one
// osr2_obi2apb (1 outstanding, PSLVERR -> OBI err) and presents the 64 KB offset only.
`default_nettype none

module osr2_obi2reg
    import osr2_pkg::*;
(
    input  wire              clk_i,
    input  wire              rst_ni,
    input  osr2_obi_req_t    obi_req_i,
    output osr2_obi_rsp_t    obi_rsp_o,
    output osr2_apb_req_t    reg_req_o,
    input  osr2_apb_resp_t   reg_rsp_i
);
    osr2_apb_req_t apb_req;

    osr2_obi2apb u_bridge (
        .clk_i(clk_i), .rst_ni(rst_ni),
        .obi_req_i(obi_req_i), .obi_rsp_o(obi_rsp_o),
        .apb_req_o(apb_req), .apb_rsp_i(reg_rsp_i)
    );

    always_comb begin
        reg_req_o       = apb_req;
        reg_req_o.paddr = {16'd0, apb_req.paddr[15:0]};
    end
endmodule

`default_nettype wire
