// ibex_override_eqv — equivalence harness for the two approved Ibex design-local overrides
// (spec ips[u_core].overrides, uarch.md 13 changes E / F): the upstream pool module (renamed
// *_gold when read, see ibex_override_eqv.sby) and the override side by side on the same free
// inputs; every output must be equal in every cycle after reset.
//   ibex_alu             : combinational, all inputs free (RV32B = RV32BNone, as the design).
//   ibex_prefetch_buffer : sequential, all inputs free; ResetAll = 1 in both copies so both start
//                          from the same state (the override touches only fetch_addr_d, which
//                          does not depend on ResetAll); proven unbounded with abc pdr.
`default_nettype none
module ibex_override_eqv (
    input wire logic clk_i,
    input wire logic rst_ni,
    // ALU
    input wire ibex_pkg::alu_op_e alu_operator,
    input wire logic [31:0]       alu_a, alu_b,
    input wire logic              alu_first,
    input wire logic [32:0]       alu_md_a, alu_md_b,
    input wire logic              alu_md_sel,
    input wire logic [31:0]       alu_imd0, alu_imd1,
    // prefetch buffer
    input wire logic        pf_req, pf_branch, pf_ready, pf_gnt, pf_err, pf_rvalid,
    input wire logic [31:0] pf_addr, pf_rdata
);
    // ── ALU ──
    logic [31:0] r_imd_d [2];
    logic [63:0] g_imd_d;     // the gold copy is read as an extern module: its unpacked array
                              // ports are flattened (element [0] in the upper half, as a
                              // bit-stream cast); RV32BNone drives imd_val_d_o = 0, ignores q
    logic [31:0] imd_q [2];
    logic [1:0]  g_imd_we, r_imd_we;
    logic [31:0] g_add, r_add, g_res, r_res;
    logic [33:0] g_ext, r_ext;
    logic        g_cmp, r_cmp, g_eq, r_eq;
    assign imd_q[0] = alu_imd0;
    assign imd_q[1] = alu_imd1;

    ibex_alu_gold u_alu_gold (
        .operator_i(alu_operator), .operand_a_i(alu_a), .operand_b_i(alu_b),
        .instr_first_cycle_i(alu_first), .multdiv_operand_a_i(alu_md_a),
        .multdiv_operand_b_i(alu_md_b), .multdiv_sel_i(alu_md_sel), .imd_val_q_i({alu_imd0, alu_imd1}),
        .imd_val_d_o(g_imd_d), .imd_val_we_o(g_imd_we), .adder_result_o(g_add),
        .adder_result_ext_o(g_ext), .result_o(g_res), .comparison_result_o(g_cmp),
        .is_equal_result_o(g_eq));
    ibex_alu #(.RV32B(ibex_pkg::RV32BNone)) u_alu_rev (
        .operator_i(alu_operator), .operand_a_i(alu_a), .operand_b_i(alu_b),
        .instr_first_cycle_i(alu_first), .multdiv_operand_a_i(alu_md_a),
        .multdiv_operand_b_i(alu_md_b), .multdiv_sel_i(alu_md_sel), .imd_val_q_i(imd_q),
        .imd_val_d_o(r_imd_d), .imd_val_we_o(r_imd_we), .adder_result_o(r_add),
        .adder_result_ext_o(r_ext), .result_o(r_res), .comparison_result_o(r_cmp),
        .is_equal_result_o(r_eq));

    // ── prefetch buffer ──
    logic        g_valid, r_valid, g_err, r_err, g_err2, r_err2, g_ireq, r_ireq, g_busy, r_busy;
    logic [31:0] g_rdata, r_rdata, g_addr, r_addr, g_iaddr, r_iaddr;
    ibex_prefetch_buffer_gold u_pf_gold (
        .clk_i, .rst_ni, .req_i(pf_req), .branch_i(pf_branch), .addr_i(pf_addr),
        .ready_i(pf_ready), .valid_o(g_valid), .rdata_o(g_rdata), .addr_o(g_addr), .err_o(g_err),
        .err_plus2_o(g_err2), .instr_req_o(g_ireq), .instr_gnt_i(pf_gnt), .instr_addr_o(g_iaddr),
        .instr_rdata_i(pf_rdata), .instr_err_i(pf_err), .instr_rvalid_i(pf_rvalid),
        .busy_o(g_busy));
    ibex_prefetch_buffer #(.ResetAll(1'b1)) u_pf_rev (
        .clk_i, .rst_ni, .req_i(pf_req), .branch_i(pf_branch), .addr_i(pf_addr),
        .ready_i(pf_ready), .valid_o(r_valid), .rdata_o(r_rdata), .addr_o(r_addr), .err_o(r_err),
        .err_plus2_o(r_err2), .instr_req_o(r_ireq), .instr_gnt_i(pf_gnt), .instr_addr_o(r_iaddr),
        .instr_rdata_i(pf_rdata), .instr_err_i(pf_err), .instr_rvalid_i(pf_rvalid),
        .busy_o(r_busy));

    // reset in the first cycle, checks from the cycle after it
    logic init_q = 1'b0;
    always_ff @(posedge clk_i) init_q <= 1'b1;
    always_comb begin
        if (!init_q) assume (!rst_ni);
    end
    always_comb begin
        // combinational ALU: every cycle
        assert (g_add == r_add);
        assert (g_ext == r_ext);
        assert (g_res == r_res);
        assert (g_cmp == r_cmp);
        assert (g_eq == r_eq);
        assert (g_imd_we == r_imd_we);
        assert (g_imd_d == {r_imd_d[0], r_imd_d[1]});
        if (init_q && rst_ni) begin
            assert (g_valid == r_valid);
            assert (g_rdata == r_rdata);
            assert (g_addr  == r_addr);
            assert (g_err   == r_err);
            assert (g_err2  == r_err2);
            assert (g_ireq  == r_ireq);
            assert (g_iaddr == r_iaddr);
            assert (g_busy  == r_busy);
        end
    end
endmodule
`default_nettype wire
