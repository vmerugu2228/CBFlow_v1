// SR-E1 fast adder: Kogge-Stone parallel prefix, W bits, carry in / out.
// The prefix levels are (* keep *) wires: synthesis maps each level on its own,
// so the carry network stays log2(W) levels deep (ABC otherwise restructures a
// prefix adder into a ripple of majority cells to save area).
`default_nettype none
module sr_add #(
    parameter int W = 32
) (
    input  wire logic [W-1:0] a,
    input  wire logic [W-1:0] b,
    input  wire logic         ci,
    output logic      [W-1:0] s,
    output logic              co
);
    localparam int L = $clog2(W);
    (* keep *) logic [L:0][W-1:0] g;
    (* keep *) logic [L:0][W-1:0] p;
    logic [W-1:0] x;

    assign x    = a ^ b;
    assign g[0] = (a & b) | ({{(W-1){1'b0}}, ci} & {{(W-1){1'b0}}, x[0]});
    assign p[0] = x;
    for (genvar l = 0; l < L; l++) begin : g_lvl
        localparam int D = 1 << l;
        for (genvar i = 0; i < W; i++) begin : g_bit
            if (i >= D) begin : g_op
                assign g[l + 1][i] = g[l][i] | (p[l][i] & g[l][i - D]);
                assign p[l + 1][i] = p[l][i] & p[l][i - D];
            end else begin : g_pass
                assign g[l + 1][i] = g[l][i];
                assign p[l + 1][i] = p[l][i];
            end
        end
    end
    // carry into bit i = group generate of bits i-1..0 (with ci folded into bit 0)
    assign s  = x ^ {g[L][W-2:0], ci};
    assign co = g[L][W-1];
    // the last level's group propagate is not needed
    logic unused_add;
    assign unused_add = ^p[L];
endmodule
`default_nettype wire
