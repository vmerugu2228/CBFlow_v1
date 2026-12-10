// SR-E1 multiplier, stage 1 (EX): 33 x 33 signed product in carry-save form.
// P1 timing: no carry-propagate adder in EX. The 34 partial-product rows are
// reduced by 3:2 compressors (8 levels: 34 23 16 11 8 6 4 3 2) to two 66-bit
// vectors with ps + pc = a * b (mod 2^66); MEM adds them (sr_add).
//   b = -b[32] * 2^32 + sum_j b[j] * 2^j, so
//   a * b = sum_{j<32} b[j] * (a << j) + b[32] * (~a << 32) + b[32] * 2^32
//   (-(a << 32) = (~a << 32) + (1 << 32) mod 2^66, a sign-extended to 66 bits).
`default_nettype none

module sr_mul (
    input  wire logic [32:0] a,      // signed (sign-extended by the core per MUL variant)
    input  wire logic [32:0] b,      // signed
    output logic      [65:0] ps,
    output logic      [65:0] pc
);
    localparam int R = 34;           // rows
    localparam int NL = 8;           // compressor levels
    // rows left after l levels: 34 23 16 11 8 6 4 3 2
    function automatic int nrows(input int l);
        nrows = R;
        for (int i = 0; i < l; i++) nrows = 2 * (nrows / 3) + nrows % 3;
    endfunction

    logic [65:0] ax;
    logic [NL:0][R-1:0][65:0] lv;

    assign ax = {{33{a[32]}}, a};

    always_comb begin
        for (int l = 0; l <= NL; l++)
            for (int r = 0; r < R; r++)
                lv[l][r] = 66'd0;
        // partial products
        for (int j = 0; j < 32; j++)
            lv[0][j] = b[j] ? (ax << j) : 66'd0;
        lv[0][32] = b[32] ? ((~ax) << 32) : 66'd0;
        lv[0][33] = {33'd0, b[32], 32'd0};
        // 3:2 compressor tree: every group of three rows becomes a sum and a carry row
        for (int l = 0; l < NL; l++) begin
            for (int k = 0; k < nrows(l) / 3; k++) begin
                lv[l + 1][2 * k]     = lv[l][3 * k] ^ lv[l][3 * k + 1] ^ lv[l][3 * k + 2];
                lv[l + 1][2 * k + 1] = ((lv[l][3 * k] & lv[l][3 * k + 1])
                                      | (lv[l][3 * k] & lv[l][3 * k + 2])
                                      | (lv[l][3 * k + 1] & lv[l][3 * k + 2])) << 1;
            end
            for (int k = 0; k < nrows(l) % 3; k++)
                lv[l + 1][2 * (nrows(l) / 3) + k] = lv[l][3 * (nrows(l) / 3) + k];
        end
    end

    assign ps = lv[NL][0];
    assign pc = lv[NL][1];
endmodule

`default_nettype wire
