// sr_plic — generated scaffold (spec2rtl): ports, register block and memories from
// sr_plic.spec.yaml. Fill the logic; keep the port list as the spec defines it.
`default_nettype none
module sr_plic
    import sr_plic_regs_pkg::*;
(
    input  wire         clk,  // 50 MHz system clock
    input  wire         rst,  // synchronous active-high reset
    input  wire         s_apb_psel,
    input  wire         s_apb_penable,
    input  wire         s_apb_pwrite,
    input  wire [2:0]   s_apb_pprot,
    input  wire [21:0]  s_apb_paddr,  // byte address inside the block
    input  wire [31:0]  s_apb_pwdata,
    input  wire [3:0]   s_apb_pstrb,
    output wire         s_apb_pready,
    output wire [31:0]  s_apb_prdata,
    output wire         s_apb_pslverr,
    input  wire [16:1]  src,  // interrupt sources 16..1, level, active high, synchronous to clk
    output wire         irq_mei  // machine external interrupt (registered)
);

    // ── registers (generated register block) ──
    sr_plic_regs__in_t  hwif_in;
    sr_plic_regs__out_t hwif_out;

    sr_plic_regs u_regs (
        .clk(clk), .rst(rst),
        .s_apb_psel(s_apb_psel),
        .s_apb_penable(s_apb_penable),
        .s_apb_pwrite(s_apb_pwrite),
        .s_apb_pprot(s_apb_pprot),
        .s_apb_paddr(s_apb_paddr),
        .s_apb_pwdata(s_apb_pwdata),
        .s_apb_pstrb(s_apb_pstrb),
        .s_apb_pready(s_apb_pready),
        .s_apb_prdata(s_apb_prdata),
        .s_apb_pslverr(s_apb_pslverr),
        .hwif_in(hwif_in), .hwif_out(hwif_out)
    );

    // ── logic ──
    // Per-source state: pending (gateway request latched) and in service
    // (claimed, not yet completed). Index = interrupt source id 1..16.
    logic [16:1] ip_q;
    logic [16:1] insvc_q;

    wire  [16:1] ie = hwif_out.ENABLE.ie.value;
    logic [2:0]  prio [1:16];
    for (genvar g = 1; g <= 16; g++) begin : g_prio
        assign prio[g] = hwif_out.PRIORITY[g-1].prio.value;
    end

    // Claim candidate: highest priority among pending & enabled sources with
    // priority > 0; the strict compare in ascending id order keeps the lowest
    // id on a tie. The threshold does not take part (RISC-V PLIC).
    logic [4:0] best_id;
    logic [2:0] best_prio;
    always_comb begin
        best_id   = 5'd0;
        best_prio = 3'd0;
        for (int unsigned i = 1; i <= 16; i++) begin
            if (ip_q[i] && ie[i] && (prio[i] > best_prio)) begin
                best_id   = i[4:0];
                best_prio = prio[i];
            end
        end
    end

    // Claim / complete register (external register of the register block):
    // one req pulse per APB access, acknowledged in the same cycle.
    wire        cc_req     = hwif_out.CLAIM.req;
    wire        claim_fire = cc_req & ~hwif_out.CLAIM.req_is_wr;
    wire        compl_fire = cc_req &  hwif_out.CLAIM.req_is_wr;
    // bytes not strobed count as 0
    wire [31:0] compl_data = hwif_out.CLAIM.wr_data.id & hwif_out.CLAIM.wr_biten.id;
    wire        compl_inrange = (compl_data[31:5] == 27'd0);

    assign hwif_in.CLAIM.rd_ack     = claim_fire;
    assign hwif_in.CLAIM.rd_data.id = {27'd0, best_id};
    assign hwif_in.CLAIM.wr_ack     = compl_fire;

    logic [16:1] claim_oh;
    logic [16:1] compl_oh;
    always_comb begin
        claim_oh = 16'd0;
        compl_oh = 16'd0;
        for (int unsigned i = 1; i <= 16; i++) begin
            claim_oh[i] = claim_fire && (best_id == i[4:0]);
            compl_oh[i] = compl_fire && compl_inrange && (compl_data[4:0] == i[4:0])
                          && insvc_q[i] && ie[i];
        end
    end

    // Level gateway + pending: a request is forwarded (pending set) while the
    // input is high and the source is not in service; the claim clears it and
    // wins over the set of the same cycle.
    always_ff @(posedge clk) begin
        if (rst) begin
            ip_q    <= 16'd0;
            insvc_q <= 16'd0;
        end else begin
            ip_q    <= (ip_q | (src & ~insvc_q)) & ~claim_oh;
            insvc_q <= (insvc_q | claim_oh) & ~compl_oh;
        end
    end

    assign hwif_in.PENDING.ip.next = ip_q;

    // Interrupt to the hart: some pending & enabled source above the threshold.
    logic [16:1] above;
    always_comb begin
        above = 16'd0;
        for (int unsigned i = 1; i <= 16; i++)
            above[i] = ip_q[i] && ie[i] && (prio[i] > hwif_out.THRESHOLD.threshold.value);
    end

    logic mei_q;
    always_ff @(posedge clk) begin
        if (rst) mei_q <= 1'b0;
        else     mei_q <= |above;
    end
    assign irq_mei = mei_q;

`ifdef FORMAL
    // uarch 11: a claimed source stays masked until completed
    always @(posedge clk) if (!rst) assert ((ip_q & insvc_q) == 16'd0);
`endif

endmodule
`default_nettype wire
