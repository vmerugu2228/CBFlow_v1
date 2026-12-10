// SR-E1 PMP match unit: 8 entries, G = 0 (4-byte granularity), OFF / TOR / NA4 / NAPOT.
// The access is one aligned granule (the core traps misaligned accesses first and
// fetches aligned words), so a single address compare decides.
`default_nettype none

module sr_pmp #(
    parameter bit SMEPMP = 1'b0
) (
    input  wire logic [7:0][7:0]  cfg,    // per entry {L, 2'b0, A[1:0], X, W, R}
    input  wire logic [7:0][31:0] addr,   // pmpaddr (address bits [33:2])
    input  wire logic        mml,          // mseccfg.MML
    input  wire logic        mmwp,         // mseccfg.MMWP
    input  wire logic [31:0] acc_addr,     // byte address of the access
    input  wire logic        acc_r,
    input  wire logic        acc_w,
    input  wire logic        acc_x,
    input  wire logic        m_mode,       // effective privilege is M
    output logic             fault
);
    logic [31:0] a;
    logic [7:0]  match;
    logic [7:0][31:0] lo;
    logic        ok_r, ok_w, ok_x;
    logic        hit;
    logic [7:0]  c;

    assign a = {2'b00, acc_addr[31:2]};

    always_comb begin
        for (int i = 0; i < 8; i++) begin
            lo[i] = (i == 0) ? 32'd0 : addr[(i == 0) ? 0 : i - 1];
            unique case (cfg[i][4:3])
                // TOR
                2'b01:   match[i] = (a >= lo[i]) && (a < addr[i]);
                // NA4
                2'b10:   match[i] = (a == addr[i]);
                // NAPOT
                2'b11:   match[i] = (((a ^ addr[i]) & ~(addr[i] ^ (addr[i] + 32'd1))) == 32'd0);
                default: match[i] = 1'b0;
            endcase
        end
    end

    always_comb begin
        hit = 1'b0;
        c   = 8'd0;
        for (int i = 7; i >= 0; i--) begin
            if (match[i]) begin
                hit = 1'b1;
                c   = cfg[i];
            end
        end
    end

    always_comb begin
        // c = {L, 0, 0, A, X, W, R}
        ok_r = 1'b0; ok_w = 1'b0; ok_x = 1'b0;
        if (!hit) begin
            if (m_mode) begin
                ok_r = !(SMEPMP && mmwp);
                ok_w = !(SMEPMP && mmwp);
                ok_x = !(SMEPMP && (mmwp || mml));
            end
        end else if (SMEPMP && mml) begin
            if (!c[0] && c[1]) begin              // shared regions (R = 0, W = 1)
                if (!c[7]) begin
                    ok_r = 1'b1;
                    ok_w = m_mode || c[2];
                end else begin
                    ok_x = 1'b1;
                    ok_r = m_mode && c[2];
                end
            end else if (c[7] && c[2:0] == 3'b111) begin
                ok_r = 1'b1;                      // locked RWX: read-only for both
            end else if (c[7] == m_mode) begin    // locked = M-only rule, unlocked = U-only rule
                ok_r = c[0]; ok_w = c[1]; ok_x = c[2];
            end
        end else begin
            if (m_mode && !c[7]) begin
                ok_r = 1'b1; ok_w = 1'b1; ok_x = 1'b1;
            end else begin
                ok_r = c[0]; ok_w = c[1]; ok_x = c[2];
            end
        end
        fault = (acc_r && !ok_r) || (acc_w && !ok_w) || (acc_x && !ok_x);
    end
    // 4-byte granules; reserved cfg bits and A are not needed after the match
    logic unused_pmp;
    assign unused_pmp = ^{acc_addr[1:0], c[6:3]};
endmodule

`default_nettype wire
