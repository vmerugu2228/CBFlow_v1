// gcd protocol checks (spec2rtl style): immediate assertions with $past.
// Simulation: bound to gcd (verilator --assert). Formal: gcd_ftop + gcd.sby (RTL_LINT formal1).
module gcd_sva (
    input wire        clk,
    input wire        reset,
    input wire        req_val,
    input wire        req_rdy,
    input wire [31:0] req_msg,
    input wire        resp_val,
    input wire        resp_rdy,
    input wire [15:0] resp_msg
);
    reg past_ok;
    initial past_ok = 1'b0;
    always @(posedge clk) past_ok <= 1'b1;
    always @(posedge clk) begin
        if (past_ok && !reset && !$past(reset)) begin
            // resp (out): valid held until ready, data stable while waiting
            if ($past(resp_val && !resp_rdy)) assert (resp_val);
            if ($past(resp_val && !resp_rdy)) assert (resp_msg == $past(resp_msg));
            // req (in): the environment holds valid / data until ready
            if ($past(req_val && !req_rdy)) assume (req_val);
            if ($past(req_val && !req_rdy)) assume (req_msg == $past(req_msg));
        end
    end
endmodule
`ifndef FORMAL
bind gcd gcd_sva u_sva (.*);
`endif
