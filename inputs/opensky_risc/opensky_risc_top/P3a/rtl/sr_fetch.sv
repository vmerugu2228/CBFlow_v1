// SR-E1 fetch unit: PC, word fetcher (request / grant / response), 3-entry
// prefetch buffer, and the aligner for 16 / 32-bit instructions.
// P1 timing: no flow-through — ID reads registered words only (the TCM macro
// drives its output after the falling clock edge, and AHB fetch data comes
// through the slave's own logic), one more cycle from a redirect to ID.
// P3 timing: the ITCM answers two cycles after the request (registered read
// data in sr_tcm_if): up to three requests outstanding and four entries keep
// one word per cycle.
// The fetch PMP check is done per fetched word by the core (fetch_pmp_fault is
// sampled with the request address).
`default_nettype none

module sr_fetch #(
    parameter logic [31:0] RESET_PC = 32'h0001_0000
) (
    input  wire logic        clk,
    input  wire logic        rst,

    input  wire logic        halt,          // no new requests, nothing delivered (WFI, debug park)
    input  wire logic        redir_valid,   // new PC this cycle (registered in the core, P1)
    input  wire logic [31:0] redir_pc,

    // bus
    output logic             if_req,
    output logic [31:0]      if_addr,
    input  wire logic        if_gnt,
    input  wire logic        if_rvalid,
    input  wire logic [31:0] if_rdata,
    input  wire logic        if_err,
    output logic [31:0]      pmp_addr,      // address of the word whose response is due
    // combinational on pmp_addr (checked when the response arrives,
    input  wire logic        pmp_fault,
                                            // so privilege / PMP changes of the redirecting
                                            // instruction apply)

    // to ID
    output logic             id_valid,
    output logic [31:0]      id_instr,      // 16-bit instruction in [15:0] when id_is_c
    output logic [31:0]      id_pc,
    output logic             id_is_c,
    output logic             id_err,        // access fault (bus error or PMP)
    output logic             id_err_hi,     // the fault is in the second half (pc + 2)
    input  wire logic        id_ready       // ID takes the instruction this cycle
);
    // ------------------------------------------------------------------ fetcher
    logic [31:0] fetch_addr_q;                  // next word to request
    // a request is waiting for its grant (address must hold)
    logic        stuck_q, stuck_kill_q;
    logic [31:0] stuck_addr_q;
    // granted requests without response / of those, to discard
    logic [1:0]  pend_q, disc_q;               // 0..3
    logic [29:0] aq_q [3];                      // word address per outstanding request (in order)

    logic [31:0] buf_data_q [4];
    logic        buf_err_q  [4];
    logic [2:0]  buf_cnt_q;                     // 0..4
    logic [31:0] pc_q;

    logic [31:0] redir_word;
    logic        stale, granted, space_ok, rsp_ok, rsp_take;
    logic [1:0]  wanted;

    assign redir_word = {redir_pc[31:2], 2'b00};
    assign wanted     = pend_q - disc_q;
    assign space_ok   = ({1'b0, buf_cnt_q} + {2'b0, wanted}) < 4'd4;

    assign if_addr  = stuck_q ? stuck_addr_q : (redir_valid ? redir_word : fetch_addr_q);
    // at most 3 granted requests without a response (wanted or not)
    assign if_req   = !rst && (stuck_q || (!halt && (pend_q != 2'd3) && (redir_valid || space_ok)));
    assign stale    = stuck_q && (stuck_kill_q || redir_valid);
    assign granted  = if_req && if_gnt;
    // rsp_ok: a wanted response is on the bus; rsp_take: it is kept (a redirect in
    // the same cycle drops it)
    assign rsp_ok   = if_rvalid && (disc_q == 2'd0);
    assign rsp_take = rsp_ok && !redir_valid;

    // address queue: one entry per granted request, popped by each response
    // requests still waiting after this cycle's response
    logic [1:0] pend_left;
    assign pend_left = pend_q - {1'b0, if_rvalid};
    assign pmp_addr = {aq_q[0], 2'b00};

    always_ff @(posedge clk) begin
        if (rst) begin
            fetch_addr_q <= {RESET_PC[31:2], 2'b00};
            stuck_q      <= 1'b0;
            stuck_kill_q <= 1'b0;
            stuck_addr_q <= 32'd0;
            pend_q       <= 2'd0;
            disc_q       <= 2'd0;
            aq_q[0]      <= 30'd0;
            aq_q[1]      <= 30'd0;
            aq_q[2]      <= 30'd0;
        end else begin
            // outstanding request counters
            pend_q <= pend_q + {1'b0, granted} - {1'b0, if_rvalid};
            if (redir_valid)
                disc_q <= pend_q - {1'b0, if_rvalid} + {1'b0, (granted && stale)};
            else
                disc_q <= disc_q - {1'b0, (if_rvalid && disc_q != 2'd0)} + {1'b0,
                    (granted && stale)};

            // request addresses follow the same order as the responses
            if (if_rvalid) begin
                aq_q[0] <= aq_q[1];
                aq_q[1] <= aq_q[2];
            end
            if (granted) begin
                unique case (pend_left)
                    2'd0:    aq_q[0] <= if_addr[31:2];
                    2'd1:    aq_q[1] <= if_addr[31:2];
                    default: aq_q[2] <= if_addr[31:2];
                endcase
            end

            // next address
            if (redir_valid)
                fetch_addr_q <= redir_word + ((granted && !stuck_q) ? 32'd4 : 32'd0);
            else if (granted && !stale)
                fetch_addr_q <= fetch_addr_q + 32'd4;

            // a request that was not granted must be held
            stuck_q      <= if_req && !if_gnt;
            stuck_addr_q <= if_addr;
            stuck_kill_q <= if_req && !if_gnt && stale;
        end
    end

    // ------------------------------------------------------------ buffer + aligner
    // The aligner sees the two oldest buffered words.
    logic        h0v, h1v, h0e, h1e;
    logic [31:0] h0d, h1d;
    logic        rsp_err;

    assign rsp_err = if_err || pmp_fault;

    assign h0v = (buf_cnt_q != 3'd0);
    assign h0d = buf_data_q[0];
    assign h0e = buf_err_q[0];
    assign h1v = (buf_cnt_q >= 3'd2);
    assign h1d = buf_data_q[1];
    assign h1e = buf_err_q[1];

    logic [15:0] lo16;
    logic        is_c, out_valid, pop;

    assign lo16 = pc_q[1] ? h0d[31:16] : h0d[15:0];
    assign is_c = (lo16[1:0] != 2'b11);

    always_comb begin
        out_valid = 1'b0;
        id_instr  = {16'd0, lo16};
        id_err    = h0e;
        id_err_hi = 1'b0;
        pop       = 1'b0;                  // head word is finished when the instruction is taken
        if (h0v) begin
            if (!pc_q[1]) begin
                out_valid = 1'b1;
                if (!is_c && !h0e) id_instr = h0d;
                pop       = !is_c || h0e;
            end else if (is_c || h0e) begin
                out_valid = 1'b1;
                pop       = 1'b1;
            end else begin
                out_valid = h1v;
                id_instr  = {h1d[15:0], lo16};
                id_err    = h1e;
                id_err_hi = h1e;
                pop       = 1'b1;
            end
        end
    end

    // the redirect is registered in the core: what is here when it arrives is the
    // old path
    assign id_valid = out_valid && !halt && !redir_valid;
    assign id_pc    = pc_q;
    assign id_is_c  = is_c;

    logic take;
    assign take = id_valid && id_ready && !redir_valid;

    // buffer: drop the head when popped, then append the response at the first free
    // entry (the requests are limited so that it always has one)
    logic       do_pop;
    logic [2:0] cnt_left;
    assign do_pop   = take && pop;
    assign cnt_left = buf_cnt_q - {2'b0, do_pop};

    always_ff @(posedge clk) begin
        if (rst) begin
            pc_q      <= {RESET_PC[31:1], 1'b0};
            buf_cnt_q <= 3'd0;
            for (int i = 0; i < 4; i++) begin
                buf_data_q[i] <= 32'd0;
                buf_err_q[i]  <= 1'b0;
            end
        end else if (redir_valid) begin
            pc_q      <= {redir_pc[31:1], 1'b0};
            buf_cnt_q <= 3'd0;
        end else begin
            if (take) begin
                // a faulting word is consumed whole: continue at the next word
                if (id_err && !id_err_hi) pc_q <= {pc_q[31:2], 2'b00} + 32'd4;
                else                      pc_q <= pc_q + (is_c ? 32'd2 : 32'd4);
            end
            if (do_pop) begin
                buf_data_q[0] <= buf_data_q[1]; buf_err_q[0] <= buf_err_q[1];
                buf_data_q[1] <= buf_data_q[2]; buf_err_q[1] <= buf_err_q[2];
                buf_data_q[2] <= buf_data_q[3]; buf_err_q[2] <= buf_err_q[3];
            end
            if (rsp_take) begin
                buf_data_q[cnt_left[1:0]] <= if_rdata;
                buf_err_q[cnt_left[1:0]]  <= rsp_err;
            end
            buf_cnt_q <= cnt_left + {2'b0, rsp_take};
        end
    end
    // PCs are halfword aligned; only the low half of the next word completes a straddling
    // instruction
    logic unused_fetch;
    assign unused_fetch = ^{redir_pc[0], h1d[31:16]};
endmodule

`default_nettype wire
