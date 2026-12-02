// =============================================================================
// sr_plic_tb.sv - independent self-checking testbench for sr_plic
// Written from sr_plic.spec.yaml / sr_plic_regs.rdl / ctx.md / decisions.md and
// the RISC-V PLIC specification only (the RTL was not read).
//
//   - APB4 master BFM (setup + access, waits for pready, pslverr checked);
//     consecutive calls are true back-to-back transfers (psel stays high)
//   - cycle-accurate reference model of all 16 gateways, pending, in-service,
//     priority / enable / threshold and irq_mei, compared every clk cycle
//     (irq_mei, prdata of every read incl. every claim, pslverr)
//   - one named test per spec feature test name: directed corner cases with
//     explicit expected values + randomized section (fixed seeds)
//
// Timing: stimulus (APB, src) changes 1 ns after posedge, monitor samples at
// negedge.  Output: "FAIL <test> <cycle> <signal> exp=<hex> got=<hex>", one
// line starting with PASS at the end when clean.
// =============================================================================
`timescale 1ns/1ps
module tb #(
    // 1 (default) = decisions.md / periph_conv.md: paddr[1:0] are ignored by the
    // decoder (side effects included).  0 = diagnosis only.
    parameter bit P_UNALIGNED_ALIAS = 1'b1
);
    localparam logic [21:0] A_PRIO0 = 22'h000000;   // source 0: unmapped
    localparam logic [21:0] A_PEND  = 22'h001000;
    localparam logic [21:0] A_ENA   = 22'h002000;
    localparam logic [21:0] A_THR   = 22'h200000;
    localparam logic [21:0] A_CLAIM = 22'h200004;

    localparam int MAX_PRINT_PER_TEST = 8;
    localparam int WATCHDOG_CYCLES    = 1500000;

    function automatic logic [21:0] A_PRIO(input int id);
        return 22'(4 * id);
    endfunction

    // ------------------------------------------------------------------ DUT
    logic        clk = 1'b0;
    logic        rst = 1'b1;
    logic        psel = 1'b0, penable = 1'b0, pwrite = 1'b0;
    logic [2:0]  pprot = 3'b0;
    logic [21:0] paddr = '0;
    logic [31:0] pwdata = '0;
    logic [3:0]  pstrb = '0;
    logic [16:1] src = '0;
    wire         pready, pslverr, irq_mei;
    wire  [31:0] prdata;

    sr_plic dut (
        .clk           (clk),
        .rst           (rst),
        .s_apb_psel    (psel),
        .s_apb_penable (penable),
        .s_apb_pwrite  (pwrite),
        .s_apb_pprot   (pprot),
        .s_apb_paddr   (paddr),
        .s_apb_pwdata  (pwdata),
        .s_apb_pstrb   (pstrb),
        .s_apb_pready  (pready),
        .s_apb_prdata  (prdata),
        .s_apb_pslverr (pslverr),
        .src           (src),
        .irq_mei       (irq_mei)
    );

    always #10 clk = ~clk;

    // ----------------------------------------------------------- bookkeeping
    string       cur_test = "init";
    int unsigned cycle    = 0;
    longint      nchk = 0, tchk0 = 0;
    int          nfail = 0, tfail = 0, ntests = 0, nbad = 0;
    int          n_unal = 0;
    int          ua_pct = 25;   // % of word-aligned accesses sent with random paddr[1:0]
    int          n_claims = 0, n_claim0 = 0, n_completes = 0, n_compl_ign = 0, n_mei_edges = 0, n_pend_sets = 0;

    task automatic fail(input string sig, input logic [63:0] exp, input logic [63:0] got);
        nfail++;
        tfail++;
        if (tfail <= MAX_PRINT_PER_TEST)
            $display("FAIL %s %0d %s exp=%0h got=%0h", cur_test, cycle, sig, exp, got);
    endtask

    task automatic chk(input string sig, input logic [63:0] exp, input logic [63:0] got);
        nchk++;
        if (exp !== got) fail(sig, exp, got);
    endtask

    task automatic test_begin(input string name);
        cur_test = name; tfail = 0; tchk0 = nchk; ntests++;
    endtask

    task automatic test_end();
        if (tfail == 0) $display("  [ok ] %-34s checks=%0d", cur_test, nchk - tchk0);
        else begin
            nbad++;
            $display("  [BAD] %-34s checks=%0d mismatches=%0d", cur_test, nchk - tchk0, tfail);
        end
    endtask

    logic [31:0] rng = 32'h1;
    function automatic logic [31:0] rnd();
        rng = rng ^ (rng << 13);
        rng = rng ^ (rng >> 17);
        rng = rng ^ (rng << 5);
        return rng;
    endfunction
    function automatic int unsigned rndn(input int unsigned n);
        return rnd() % n;
    endfunction

    // ------------------------------------------------------- reference model
    logic        m_valid = 1'b0;
    logic        rst_q   = 1'b1;
    logic [2:0]  m_prio [1:16];
    logic [16:1] m_ie, m_pend, m_insvc;
    logic [2:0]  m_thr;
    logic        m_mei;

    function automatic logic [31:0] merge(input logic [31:0] old, input logic [31:0] d, input logic [3:0] s);
        logic [31:0] r;
        r = old;
        for (int b = 0; b < 4; b++) if (s[b]) r[8*b +: 8] = d[8*b +: 8];
        return r;
    endfunction

    function automatic logic [21:0] dec(input logic [21:0] a);
        return P_UNALIGNED_ALIAS ? {a[21:2], 2'b00} : a;
    endfunction

    // id of a priority register, 0 if a is not one
    function automatic int prio_id(input logic [21:0] a);
        if (a[1:0] == 2'b00 && a >= 22'h4 && a <= 22'h40) return int'(a >> 2);
        return 0;
    endfunction

    function automatic int m_best();
        int b; logic [2:0] bp;
        b = 0; bp = 3'd0;
        for (int i = 1; i <= 16; i++)
            if (m_pend[i] && m_ie[i] && m_prio[i] > bp) begin b = i; bp = m_prio[i]; end
        return b;
    endfunction

    function automatic logic m_qual();
        logic q;
        q = 1'b0;
        for (int i = 1; i <= 16; i++)
            if (m_pend[i] && m_ie[i] && m_prio[i] > m_thr) q = 1'b1;
        return q;
    endfunction

    function automatic logic [31:0] m_read(input logic [21:0] a0);
        logic [21:0] a;
        a = dec(a0);
        if (prio_id(a) != 0) return {29'b0, m_prio[prio_id(a)]};
        case (a)
            A_PEND:  return {15'b0, m_pend, 1'b0};
            A_ENA:   return {15'b0, m_ie, 1'b0};
            A_THR:   return {29'b0, m_thr};
            A_CLAIM: return 32'(m_best());
            default: return 32'h0;
        endcase
    endfunction

    always @(negedge clk) begin : monitor
        logic        acc, n_mei;
        logic [21:0] a;
        logic [31:0] t, id;
        logic [16:1] clr, setp, cmpl;
        int          b;
        cycle++;
        acc = psel && penable && pready;
        // ---- compare
        if (m_valid && !(rst && !rst_q)) begin
            chk("irq_mei", m_mei, irq_mei);
            if (acc) begin
                chk("pslverr", 0, pslverr);
                if (!pwrite) chk($sformatf("prdata@%06h", paddr), m_read(paddr), prdata);
            end
        end
        rst_q = rst;
        // ---- next state
        if (rst) begin
            m_valid = 1'b1;
            for (int i = 1; i <= 16; i++) m_prio[i] = 3'd0;
            m_ie = '0; m_pend = '0; m_insvc = '0; m_thr = '0; m_mei = 1'b0;
        end else if (m_valid) begin
            n_mei = m_qual();                       // registered from the pre-edge state
            clr = '0; cmpl = '0;
            a = dec(paddr);
            if (acc && !pwrite && a == A_CLAIM) begin
                b = m_best();
                if (b != 0) begin clr[b] = 1'b1; n_claims++; end
                else n_claim0++;
            end
            if (acc && pwrite && a == A_CLAIM) begin
                id = pwdata & {{8{pstrb[3]}}, {8{pstrb[2]}}, {8{pstrb[1]}}, {8{pstrb[0]}}};
                if (id >= 1 && id <= 16 && m_insvc[id] && m_ie[id]) begin cmpl[id] = 1'b1; n_completes++; end
                else n_compl_ign++;
            end
            setp = src & ~m_insvc & ~m_pend;        // gateway uses pre-edge in-service
            for (int i = 1; i <= 16; i++) if (setp[i] && !clr[i]) n_pend_sets++;
            m_pend  = (m_pend | (src & ~m_insvc)) & ~clr;
            m_insvc = (m_insvc | clr) & ~cmpl;
            if (acc && pwrite) begin
                if (prio_id(a) != 0) begin
                    t = merge({29'b0, m_prio[prio_id(a)]}, pwdata, pstrb);
                    m_prio[prio_id(a)] = t[2:0];
                end else if (a == A_ENA) begin
                    t = merge({15'b0, m_ie, 1'b0}, pwdata, pstrb);
                    m_ie = t[16:1];
                end else if (a == A_THR) begin
                    t = merge({29'b0, m_thr}, pwdata, pstrb);
                    m_thr = t[2:0];
                end
            end
            if (n_mei != m_mei) n_mei_edges++;
            m_mei = n_mei;
        end
        if (cycle > WATCHDOG_CYCLES) begin
            $display("FAIL %s %0d watchdog exp=0 got=1", cur_test, cycle);
            $finish;
        end
    end

    // --------------------------------------------------------------- APB BFM
    task automatic tick(input int n);
        repeat (n) @(posedge clk);
        #1;
    endtask

    task automatic apb_xfer(input logic wr, input logic [21:0] addr, input logic [31:0] wdata,
                            input logic [3:0] strb, output logic [31:0] rdata);
        int w;
        psel = 1'b1; penable = 1'b0; pwrite = wr; paddr = addr; pwdata = wdata; pstrb = strb;
        if (P_UNALIGNED_ALIAS && addr[1:0] == 2'b00 && rndn(100) < ua_pct) begin
            paddr[1:0] = rnd()[1:0];           // paddr[1:0] ignored: same register
            if (paddr[1:0] != 2'b00) n_unal++;
        end
        pprot = rnd()[2:0];
        @(posedge clk); #1;
        penable = 1'b1;
        w = 0;
        forever begin
            @(negedge clk);
            if (pready) break;
            w++;
            if (w > 64) begin fail("pready_timeout", 1, 0); break; end
        end
        rdata = prdata;
        @(posedge clk); #1;
        psel = 1'b0; penable = 1'b0; pwrite = 1'b0; pstrb = 4'h0;
    endtask

    task automatic wr(input logic [21:0] addr, input logic [31:0] data, input logic [3:0] strb = 4'hF);
        logic [31:0] dummy;
        apb_xfer(1'b1, addr, data, strb, dummy);
    endtask
    task automatic rd(input logic [21:0] addr, output logic [31:0] data);
        apb_xfer(1'b0, addr, 32'h0, rnd()[3:0], data);      // pstrb is don't-care on reads
    endtask
    task automatic rd_exp(input logic [21:0] addr, input logic [31:0] exp, input string sig);
        logic [31:0] d;
        rd(addr, d);
        chk(sig, exp, d);
    endtask
    task automatic claim_exp(input int exp, input string sig);
        rd_exp(A_CLAIM, 32'(exp), sig);
    endtask
    task automatic complete(input int id);
        wr(A_CLAIM, 32'(id));
    endtask

    task automatic do_reset(input int n = 3);
        psel = 1'b0; penable = 1'b0; pwrite = 1'b0;
        rst = 1'b1;
        tick(n);
        rst = 1'b0;
    endtask

    task automatic set_all_prio(input logic [2:0] p);
        for (int i = 1; i <= 16; i++) wr(A_PRIO(i), {29'b0, p});
    endtask

    // ------------------------------------------------------ random stimulus
    function automatic logic [21:0] rand_unmapped_addr();
        logic [21:0] a;
        do begin
            case (rndn(5))
                0: a = {rnd()[21:2], 2'b00};
                1: a = {12'h0, rnd()[9:2], 2'b00};                    // around the priorities
                2: a = 22'h001000 + {rnd()[11:2], 2'b00};             // pending / enable area
                3: a = 22'h200000 + {rnd()[13:2], 2'b00};             // context 0 / 1 area
                default: a = 22'h002000 + {rnd()[7:2], 2'b00};        // context 1 enable
            endcase
        end while (prio_id(a) != 0 || a == A_PEND || a == A_ENA || a == A_THR || a == A_CLAIM);
        return a;
    endfunction

    // one random source-input update (called once per op / idle cycle)
    task automatic rand_src(input int pct_change, input int pct_pulse);
        if (rndn(100) < pct_change) src[1 + rndn(16)] ^= 1'b1;
        if (rndn(100) < pct_pulse) src[1 + rndn(16)] = 1'b1;
    endtask

    // weights: claim, complete, priority, enable, threshold, pending/other read, unmapped
    task automatic rand_ops(input int n, input logic [31:0] seed,
                            input int w_cl, input int w_co, input int w_pr, input int w_en,
                            input int w_th, input int w_rd, input int w_un);
        int unsigned tot, r, k;
        logic [31:0] d;
        logic [3:0]  s;
        int          id;
        rng = seed;
        tot = w_cl + w_co + w_pr + w_en + w_th + w_rd + w_un;
        for (int i = 0; i < n; i++) begin
            // source activity: some ops leave pulses of exactly one cycle
            rand_src(30, 8);
            r = rndn(tot);
            s = (rndn(100) < 80) ? 4'hF : rnd()[3:0];
            if (r < w_cl) begin
                rd(A_CLAIM, d);
            end else if (r < (k = w_cl + w_co)) begin
                if (rndn(100) < 75 && m_insvc != 0) begin
                    do id = 1 + rndn(16); while (!m_insvc[id]);
                    wr(A_CLAIM, 32'(id), (rndn(10) == 0) ? s : 4'hF);
                end else case (rndn(4))
                    0: wr(A_CLAIM, 32'(1 + rndn(16)), s);
                    1: wr(A_CLAIM, 32'(17 + rndn(100)), s);
                    2: wr(A_CLAIM, rnd(), s);
                    default: wr(A_CLAIM, 32'h0, s);
                endcase
            end else if (r < (k += w_pr)) begin
                wr(A_PRIO(1 + rndn(16)), (rndn(4) == 0) ? rnd() : 32'(rndn(8)), s);
            end else if (r < (k += w_en)) begin
                wr(A_ENA, (rndn(3) == 0) ? 32'h0001_FFFE : rnd(), s);
            end else if (r < (k += w_th)) begin
                wr(A_THR, (rndn(4) == 0) ? rnd() : 32'(rndn(8)), s);
            end else if (r < (k += w_rd)) begin
                case (rndn(5))
                    0, 1: rd(A_PEND, d);
                    2:    rd(A_ENA, d);
                    3:    rd(A_THR, d);
                    default: rd(A_PRIO(1 + rndn(16)), d);
                endcase
            end else begin
                if (rnd()[0]) wr(rand_unmapped_addr(), rnd(), s);
                else          rd(rand_unmapped_addr(), d);
            end
            r = rndn(100);
            if (r < 30) begin
                k = 1 + rndn(3);
                for (int j = 0; j < k; j++) begin rand_src(30, 8); tick(1); end
            end else if (r < 32) tick(1 + rndn(40));
        end
    endtask

    // ================================================================ tests
    task automatic check_reset_regs(input string tag);
        chk({tag, ":irq_mei"}, 0, irq_mei);
        rd_exp(A_PRIO0, 0, {tag, ":PRIO0"});
        for (int i = 1; i <= 16; i++) rd_exp(A_PRIO(i), 0, $sformatf("%s:PRIORITY%0d", tag, i));
        rd_exp(A_ENA, 0, {tag, ":ENABLE"});
        rd_exp(A_THR, 0, {tag, ":THRESHOLD"});
        rd_exp(A_PEND, 0, {tag, ":PENDING"});
        claim_exp(0, {tag, ":CLAIM"});
    endtask

    // F1 ---------------------------------------------------------------
    task automatic sr_plic_reg_reset_test();
        test_begin("sr_plic_reg_reset_test");
        src = '0;
        do_reset(4);
        check_reset_regs("por");
        // dirty all state: priorities, enables, threshold, pending, in-service
        for (int i = 1; i <= 16; i++) wr(A_PRIO(i), 32'(i % 8));
        wr(A_ENA, 32'h0001_FFFE);
        wr(A_THR, 32'h3);
        src = 16'hFFFF;
        tick(1);
        src = '0;
        tick(2);
        rd_exp(A_PEND, 32'h0001_FFFE, "dirty:PENDING");
        claim_exp(7, "dirty:claim7");                    // prio 7 = source 7 (lowest id of prio 7)
        chk("dirty:irq_mei", 1, irq_mei);
        do_reset(1);
        check_reset_regs("rst1");
        // in-service cleared by reset: source 7 re-pends after reset with src high
        wr(A_PRIO(7), 32'h1);
        wr(A_ENA, 32'h80);
        src[7] = 1'b1;
        tick(1);
        src[7] = 1'b0;
        tick(1);
        rd_exp(A_PEND, 32'h80, "rst1:insvc_cleared_pending7");
        claim_exp(7, "rst1:claim7_after_reset");
        // reset while a source input is high: pending is 0 in the reset cycles
        src = 16'hFFFF;
        do_reset(2);                                     // returns 1 ns after the release edge
        chk("rst_src_high:pending0_in_reset", 0, irq_mei);
        rd_exp(A_PEND, 32'h0001_FFFE, "rst_src_high:pending_after_release");
        src = '0;
        do_reset(1);
        check_reset_regs("rst2");
        for (int i = 0; i < 6; i++) begin
            rand_ops(80, 32'h9E5E_7001 + i, 25, 15, 15, 10, 5, 20, 5);
            src = '0;
            do_reset(1 + i % 3);
            check_reset_regs($sformatf("rst_rand%0d", i));
        end
        test_end();
    endtask

    task automatic sr_plic_reg_access_test();
        logic [31:0] pat [6];
        logic [31:0] e;
        test_begin("sr_plic_reg_access_test");
        pat[0] = 32'hFFFF_FFFF; pat[1] = 32'h0; pat[2] = 32'hA5A5_5A5A;
        pat[3] = 32'h5A5A_A5A5; pat[4] = 32'h8001_0001; pat[5] = 32'h0123_4567;
        src = '0;
        do_reset();
        foreach (pat[k]) begin
            for (int i = 1; i <= 16; i++) wr(A_PRIO(i), pat[k] ^ 32'(i));
            for (int i = 1; i <= 16; i++) rd_exp(A_PRIO(i), (pat[k] ^ 32'(i)) & 32'h7, $sformatf("PRIORITY%0d", i));
            wr(A_ENA, pat[k]);   rd_exp(A_ENA, pat[k] & 32'h0001_FFFE, "ENABLE");
            wr(A_THR, ~pat[k]);  rd_exp(A_THR, ~pat[k] & 32'h7, "THRESHOLD");
            rd_exp(A_PEND, 0, "PENDING_stays0");
            rd_exp(A_PRIO0, 0, "PRIO0_reads0");
        end
        // byte strobes
        for (int s = 0; s < 16; s++) begin
            wr(A_PRIO(5), 32'h2); wr(A_PRIO(5), 32'hFFFF_FF05, s[3:0]);
            rd_exp(A_PRIO(5), s[0] ? 32'h5 : 32'h2, "PRIORITY5_strb");
            wr(A_ENA, 32'h0000_AAAA); wr(A_ENA, 32'hFFFF_5555, s[3:0]);
            e = merge(32'h0000_AAAA, 32'hFFFF_5555, s[3:0]) & 32'h0001_FFFE;
            rd_exp(A_ENA, e, "ENABLE_strb");
            wr(A_THR, 32'h1); wr(A_THR, 32'h0000_0006, s[3:0]);
            rd_exp(A_THR, s[0] ? 32'h6 : 32'h1, "THRESHOLD_strb");
        end
        // priorities are independent registers
        for (int i = 1; i <= 16; i++) wr(A_PRIO(i), 32'((i * 3) % 8));
        for (int i = 1; i <= 16; i++) rd_exp(A_PRIO(i), 32'((i * 3) % 8), $sformatf("PRIORITY%0d_indep", i));
        // pending is read-only
        src = 16'h00F0;                                  // sources 5..8
        tick(1);
        src = '0;
        tick(1);
        rd_exp(A_PEND, 32'h0000_01E0, "PENDING_set");
        wr(A_PEND, 32'h0);
        wr(A_PEND, 32'hFFFF_FFFF);
        rd_exp(A_PEND, 32'h0000_01E0, "PENDING_write_ignored");
        rand_ops(1500, 32'hACC0_0001, 10, 5, 25, 20, 15, 25, 0);
        test_end();
    endtask

    task automatic sr_plic_unmapped_test();
        logic [21:0] al [14];
        logic [21:0] a;
        logic [31:0] d;
        test_begin("sr_plic_unmapped_test");
        al[0] = 22'h000000; al[1] = 22'h000044; al[2] = 22'h000048; al[3] = 22'h000FFC;
        al[4] = 22'h001004; al[5] = 22'h001080; al[6] = 22'h002004; al[7] = 22'h002080;
        al[8] = 22'h200008; al[9] = 22'h201000; al[10] = 22'h201004; al[11] = 22'h3FFFFC;
        al[12] = 22'h1FFFFC; al[13] = 22'h100000;
        src = '0;
        do_reset();
        for (int i = 1; i <= 16; i++) wr(A_PRIO(i), 32'h1);
        wr(A_ENA, 32'h0000_0006);                        // sources 1, 2
        wr(A_THR, 32'h0);
        src[1] = 1'b1;
        tick(1);
        src[1] = 1'b0;
        tick(2);
        chk("setup:irq_mei", 1, irq_mei);
        foreach (al[i]) begin
            rd_exp(al[i], 0, $sformatf("unmapped_rd@%06h", al[i]));
            wr(al[i], 32'hFFFF_FFFF);
            wr(al[i], 32'h0000_0001);
            rd_exp(al[i], 0, $sformatf("unmapped_rd_after_wr@%06h", al[i]));
        end
        // context-1 claim address must not claim / complete anything
        rd_exp(A_PEND, 32'h2, "PENDING_unchanged");
        rd_exp(A_ENA, 32'h6, "ENABLE_unchanged");
        rd_exp(A_THR, 32'h0, "THRESHOLD_unchanged");
        for (int i = 1; i <= 16; i++) rd_exp(A_PRIO(i), 32'h1, $sformatf("PRIORITY%0d_unchanged", i));
        chk("irq_mei_unchanged", 1, irq_mei);
        rng = 32'h0BAD_0001;
        for (int i = 0; i < 800; i++) begin
            a = rand_unmapped_addr();
            if (rnd()[0]) wr(a, rnd(), rnd()[3:0]);
            else          rd_exp(a, 0, $sformatf("unmapped_rd@%06h", a));
            if (rndn(4) == 0) tick(rndn(3));
        end
        rd_exp(A_PEND, 32'h2, "PENDING_unchanged2");
        rd_exp(A_ENA, 32'h6, "ENABLE_unchanged2");
        rd_exp(A_THR, 32'h0, "THRESHOLD_unchanged2");
        // paddr[1:0] are ignored (periph_conv.md / decisions.md): an unaligned address
        // is exactly the register of its word, claim / complete side effects included;
        // unmapped words stay unmapped.  State: prio all 1, ENABLE 0x6, THR 0, pending 1.
        ua_pct = 0;
        rd_exp(22'h000005, 32'h1, "alias_rd@000005=PRIORITY1");
        rd_exp(22'h000006, 32'h1, "alias_rd@000006=PRIORITY1");
        rd_exp(22'h000043, 32'h1, "alias_rd@000043=PRIORITY16");
        rd_exp(22'h002001, 32'h6, "alias_rd@002001=ENABLE");
        rd_exp(22'h002003, 32'h6, "alias_rd@002003=ENABLE");
        rd_exp(22'h001002, 32'h2, "alias_rd@001002=PENDING");
        rd_exp(22'h200003, 32'h0, "alias_rd@200003=THRESHOLD");
        rd_exp(22'h000002, 32'h0, "alias_rd@000002=PRIO0_unmapped");
        rd_exp(22'h000045, 32'h0, "alias_rd@000045=unmapped");
        rd_exp(22'h200009, 32'h0, "alias_rd@200009=unmapped");
        rd_exp(22'h201006, 32'h0, "alias_rd@201006=ctx1_claim_unmapped");
        rd_exp(A_PEND, 32'h2, "PENDING_unaffected_by_unmapped_reads");
        chk("irq_mei_before_alias_claim", 1, irq_mei);
        // claim through an unaligned address: one claim, side effect as on the word
        rd_exp(22'h200006, 32'h1, "alias_claim@200006");
        rd_exp(A_PEND, 32'h0, "alias_claim@200006:pending_cleared");
        chk("alias_claim:irq_mei_low", 0, irq_mei);
        rd_exp(22'h200005, 32'h0, "alias_claim@200005:none_left");
        // complete through an unaligned address
        src[1] = 1'b1;
        wr(22'h200007, 32'h1);                           // completes source 1
        tick(1);                                         // pending sets on this edge
        src[1] = 1'b0;
        rd_exp(A_PEND, 32'h2, "alias_complete@200007:repend");
        rd_exp(22'h200004, 32'h1, "alias_complete:claim1");
        wr(22'h200005, 32'h1);
        // writes through unaligned addresses land in the register of the word
        wr(22'h000006, 32'h5);
        rd_exp(A_PRIO(1), 32'h5, "alias_wr@000006=PRIORITY1");
        wr(22'h002002, 32'h0001_0000);
        rd_exp(A_ENA, 32'h0001_0000, "alias_wr@002002=ENABLE");
        wr(22'h200001, 32'h3);
        rd_exp(A_THR, 32'h3, "alias_wr@200001=THRESHOLD");
        wr(22'h001003, 32'hFFFF_FFFF);
        rd_exp(A_PEND, 32'h0, "alias_wr@001003:PENDING_read_only");
        // unaligned writes into unmapped words: ignored
        wr(22'h000001, 32'h7);
        wr(22'h000046, 32'h7);
        wr(22'h201005, 32'h1);
        wr(22'h002006, 32'hFFFF_FFFF);
        rd_exp(A_PRIO0, 32'h0, "PRIO0_after_unmapped_unaligned_wr");
        rd_exp(A_PRIO(1), 32'h5, "PRIORITY1_after_unmapped_unaligned_wr");
        rd_exp(A_PRIO(16), 32'h1, "PRIORITY16_after_unmapped_unaligned_wr");
        rd_exp(A_ENA, 32'h0001_0000, "ENABLE_after_unmapped_unaligned_wr");
        rd_exp(A_THR, 32'h3, "THRESHOLD_after_unmapped_unaligned_wr");
        ua_pct = 25;
        test_end();
    endtask

    // F2 ---------------------------------------------------------------
    task automatic sr_plic_pending_test();
        logic [31:0] d;
        test_begin("sr_plic_pending_test");
        src = '0;
        do_reset();
        // each source alone, with enable 0, priority 0, threshold 7: still pends
        wr(A_THR, 32'h7);
        for (int i = 1; i <= 16; i++) begin
            src[i] = 1'b1;                               // high from edge E (set 1 ns after E-1)
            chk($sformatf("pend%0d:before_edge", i), 0, 0);
            tick(1);                                     // edge sampled src=1 -> pending
            src[i] = 1'b0;
            rd_exp(A_PEND, 32'h1 << i, $sformatf("pend%0d:single_cycle_pulse", i));
            chk($sformatf("pend%0d:no_irq_mei", i), 0, irq_mei);
            // only way to clear: claim (enable + priority needed for the claim)
            wr(A_PRIO(i), 32'h1);
            wr(A_ENA, 32'h1 << i);
            claim_exp(i, $sformatf("pend%0d:claim", i));
            rd_exp(A_PEND, 0, $sformatf("pend%0d:cleared_by_claim", i));
            complete(i);
            wr(A_PRIO(i), 32'h0);
            wr(A_ENA, 32'h0);
        end
        // pending timing: set on the edge that samples src = 1
        src = '0;
        tick(1);
        src[3] = 1'b1;                                   // set 1 ns after edge E0
        @(negedge clk);
        chk("timing:not_before_edge", 0, 0);
        tick(1);                                         // after E1
        src[3] = 1'b0;
        rd_exp(A_PEND, 32'h8, "timing:set_by_E1");       // also covered cycle-wise by the model
        // all 16 at once, bit 0 always 0
        src = 16'hFFFF;
        tick(1);
        src = '0;
        rd_exp(A_PEND, 32'h0001_FFFE, "all16:bit0_zero");
        wr(A_PEND, 32'h0);
        rd_exp(A_PEND, 32'h0001_FFFE, "all16:write_ignored");
        // randomized: single-cycle pulses on random sources, priorities / enables random
        do_reset();
        rng = 32'h9E9D_0001;
        for (int i = 0; i < 1500; i++) begin
            src = '0;
            if (rndn(3) == 0) src[1 + rndn(16)] = 1'b1;
            if (rndn(5) == 0) src[1 + rndn(16)] = 1'b1;
            if (rndn(10) == 0) wr(A_PRIO(1 + rndn(16)), 32'(rndn(8)));
            else if (rndn(10) == 0) wr(A_ENA, rnd());
            else if (rndn(6) == 0) rd(A_CLAIM, d);
            else if (rndn(6) == 0) wr(A_CLAIM, 32'(1 + rndn(16)));
            else if (rndn(3) == 0) rd(A_PEND, d);
            else tick(1);
        end
        src = '0;
        test_end();
    endtask

    task automatic sr_plic_pending_sticky_test();
        test_begin("sr_plic_pending_sticky_test");
        src = '0;
        do_reset();
        wr(A_PRIO(9), 32'h4);
        wr(A_ENA, 32'h200);
        src[9] = 1'b1;
        tick(1);
        src[9] = 1'b0;
        tick(1);
        chk("sticky:irq_mei", 1, irq_mei);
        tick(200);
        rd_exp(A_PEND, 32'h200, "sticky:still_pending_after_200");
        chk("sticky:irq_mei_held", 1, irq_mei);
        // disable / priority 0 / threshold do not clear it
        wr(A_ENA, 32'h0); wr(A_PRIO(9), 32'h0); wr(A_THR, 32'h7);
        tick(3);
        rd_exp(A_PEND, 32'h200, "sticky:not_cleared_by_masking");
        chk("sticky:mei_low_when_masked", 0, irq_mei);
        wr(A_ENA, 32'h200); wr(A_PRIO(9), 32'h4); wr(A_THR, 32'h0);
        tick(1);
        chk("sticky:mei_back", 1, irq_mei);
        claim_exp(9, "sticky:claim9_input_already_low");
        rd_exp(A_PEND, 0, "sticky:cleared_by_claim");
        // in service: input high for many cycles never re-pends
        src[9] = 1'b1;
        tick(50);
        rd_exp(A_PEND, 0, "sticky:not_repended_in_service");
        chk("sticky:mei_low_in_service", 0, irq_mei);
        claim_exp(0, "sticky:claim_none_in_service");
        src[9] = 1'b0;
        tick(5);
        complete(9);
        tick(5);
        rd_exp(A_PEND, 0, "sticky:no_pend_after_complete_low_input");
        // claim edge with input still high: clear wins over set
        src[9] = 1'b1;
        tick(2);
        claim_exp(9, "sticky:claim_with_input_high");
        rd_exp(A_PEND, 0, "sticky:clear_wins_over_set");
        complete(9);                                     // in-service clears at this edge
        rd_exp(A_PEND, 32'h200, "sticky:repend_after_complete");
        src[9] = 1'b0;
        claim_exp(9, "sticky:claim_again");
        complete(9);
        // randomized: random-length pulses, claims while some still high
        rng = 32'h571C_0001;
        set_all_prio(3'd2);
        wr(A_ENA, 32'h0001_FFFE);
        rand_ops(1500, 32'h571C_0002, 30, 30, 5, 5, 5, 25, 0);
        src = '0;
        test_end();
    endtask

    // F3 ---------------------------------------------------------------
    task automatic sr_plic_claim_priority_test();
        test_begin("sr_plic_claim_priority_test");
        src = '0;
        do_reset();
        for (int i = 1; i <= 16; i++) wr(A_PRIO(i), 32'(((i * 5) % 7) + 1));   // 1..7, mixed
        wr(A_ENA, 32'h0001_FFFE);
        wr(A_THR, 32'h7);                                // threshold must not affect the claim
        src = 16'hFFFF;
        tick(1);
        src = '0;
        tick(1);
        chk("prio:mei_masked_by_thr7", 0, irq_mei);
        // expected claim order: priority descending, id ascending within a priority
        for (int p = 7; p >= 1; p--)
            for (int i = 1; i <= 16; i++)
                if (((i * 5) % 7) + 1 == p) claim_exp(i, $sformatf("prio:order_p%0d_id%0d", p, i));
        claim_exp(0, "prio:empty");
        rd_exp(A_PEND, 0, "prio:all_claimed");
        for (int i = 1; i <= 16; i++) complete(i);
        // highest priority wins over lower id; priority 0 and disabled never claimed
        wr(A_THR, 32'h0);
        set_all_prio(3'd0);
        wr(A_PRIO(16), 32'h6); wr(A_PRIO(2), 32'h5); wr(A_PRIO(1), 32'h0); wr(A_PRIO(3), 32'h7);
        wr(A_ENA, 32'h0001_0007 & ~32'h8);               // sources 1, 2, 16 enabled (3 disabled)
        src = 16'h8007;                                  // 1, 2, 3, 16
        tick(1);
        src = '0;
        claim_exp(16, "prio:16_over_2");
        claim_exp(2, "prio:then_2");
        claim_exp(0, "prio:prio0_and_disabled_not_claimed");
        rd_exp(A_PEND, 32'h0000_000A, "prio:1_and_3_stay_pending");
        wr(A_ENA, 32'h0000_000E);                        // enable 3 -> claimable
        claim_exp(3, "prio:3_after_enable");
        complete(16); complete(2); complete(3);
        // a priority change takes effect for the next claim
        wr(A_PRIO(1), 32'h1);
        wr(A_PRIO(2), 32'h1);
        wr(A_ENA, 32'h0000_0006);
        src = 16'h0003;
        tick(1);
        src = '0;
        wr(A_PRIO(2), 32'h2);
        claim_exp(2, "prio:raised_2");
        claim_exp(1, "prio:then_1");
        complete(1); complete(2);
        // nested claims: claims are not blocked by sources in service
        set_all_prio(3'd1);
        wr(A_PRIO(4), 32'h3); wr(A_PRIO(8), 32'h5);
        wr(A_ENA, 32'h0001_FFFE);
        src[4] = 1'b1;
        tick(1);
        src[4] = 1'b0;
        claim_exp(4, "nest:first");
        src[8] = 1'b1;
        tick(1);
        src[8] = 1'b0;
        claim_exp(8, "nest:second_while_4_in_service");
        src[10] = 1'b1;
        tick(1);
        src[10] = 1'b0;
        claim_exp(10, "nest:third_lower_prio_while_two_in_service");
        complete(8); complete(4); complete(10);
        // random: random priorities / pending sets, every claim checked by the model
        rand_ops(2500, 32'hC1A1_0001, 40, 30, 15, 5, 5, 5, 0);
        src = '0;
        test_end();
    endtask

    task automatic sr_plic_claim_tie_test();
        test_begin("sr_plic_claim_tie_test");
        src = '0;
        do_reset();
        for (int p = 1; p <= 7; p++) begin
            set_all_prio(p[2:0]);
            wr(A_ENA, 32'h0001_FFFE);
            src = 16'hFFFF;
            tick(1);
            src = '0;
            for (int i = 1; i <= 16; i++) claim_exp(i, $sformatf("tie_p%0d:id%0d", p, i));
            claim_exp(0, $sformatf("tie_p%0d:empty", p));
            for (int i = 16; i >= 1; i--) complete(i);
        end
        // tie among a subset, mixed with a lower priority at a lower id
        set_all_prio(3'd2);
        wr(A_PRIO(5), 32'h6); wr(A_PRIO(11), 32'h6); wr(A_PRIO(14), 32'h6);
        src = 16'hFFFF;
        tick(1);
        src = '0;
        claim_exp(5, "subset:5"); claim_exp(11, "subset:11"); claim_exp(14, "subset:14");
        claim_exp(1, "subset:then_low_1"); claim_exp(2, "subset:then_low_2");
        for (int i = 1; i <= 16; i++) wr(A_CLAIM, 32'(i));
        // random: few priority levels so ties are frequent
        rng = 32'h71E0_0001;
        for (int i = 0; i < 2000; i++) begin
            logic [31:0] d;
            if (rndn(8) == 0) wr(A_PRIO(1 + rndn(16)), 32'(1 + rndn(2)));
            if (rndn(3) == 0) src = rnd()[15:0] & rnd()[15:0];
            else src = '0;
            if (rnd()[0]) rd(A_CLAIM, d);
            else if (m_insvc != 0 && rnd()[0]) begin
                int id;
                do id = 1 + rndn(16); while (!m_insvc[id]);
                complete(id);
            end else tick(1);
        end
        src = '0;
        test_end();
    endtask

    task automatic sr_plic_claim_none_test();
        logic [31:0] d;
        test_begin("sr_plic_claim_none_test");
        src = '0;
        do_reset();
        claim_exp(0, "none:after_reset");
        // pending but priority 0 / disabled: 0, no side effect
        src[6] = 1'b1;
        tick(1);
        src[6] = 1'b0;
        claim_exp(0, "none:prio0_disabled");
        wr(A_PRIO(6), 32'h3);
        claim_exp(0, "none:disabled");
        rd_exp(A_PEND, 32'h40, "none:pending_kept");
        wr(A_PRIO(6), 32'h0);
        wr(A_ENA, 32'h40);
        claim_exp(0, "none:prio0");
        rd_exp(A_PEND, 32'h40, "none:pending_kept2");
        // claim of 0 must not put anything in service: source 6 pends and is claimable
        wr(A_PRIO(6), 32'h3);
        claim_exp(6, "none:6_now");
        claim_exp(0, "none:after_6");
        // threshold does not affect the claim
        complete(6);
        wr(A_THR, 32'h7);
        src[6] = 1'b1;
        tick(1);
        src[6] = 1'b0;
        tick(1);
        chk("none:mei_low_thr7", 0, irq_mei);
        claim_exp(6, "none:claim_ignores_threshold");
        complete(6);
        wr(A_THR, 32'h0);
        // exactly one claim per APB read: back-to-back reads (psel held high), 5 sources
        set_all_prio(3'd4);
        wr(A_ENA, 32'h0001_FFFE);
        src = 16'h001F;                                  // 1..5
        tick(1);
        src = '0;
        claim_exp(1, "b2b:1"); claim_exp(2, "b2b:2"); claim_exp(3, "b2b:3");
        claim_exp(4, "b2b:4"); claim_exp(5, "b2b:5"); claim_exp(0, "b2b:0");
        claim_exp(0, "b2b:0_again");
        for (int i = 1; i <= 5; i++) complete(i);
        // claim back-to-back with a pending read in between, then complete b2b
        src = 16'h0300;                                  // 9, 10
        tick(1);
        src = '0;
        claim_exp(9, "b2b2:9");
        rd_exp(A_PEND, 32'h400, "b2b2:pending10");
        claim_exp(10, "b2b2:10");
        complete(9); complete(10);
        rd_exp(A_PEND, 0, "b2b2:none");
        // random: mostly empty claims, every one checked by the model
        rng = 32'h0E0E_0001;
        for (int i = 0; i < 1500; i++) begin
            if (rndn(20) == 0) src[1 + rndn(16)] = 1'b1;
            else src = '0;
            if (rndn(3) != 0) rd(A_CLAIM, d);
            else if (m_insvc != 0) begin
                int id;
                do id = 1 + rndn(16); while (!m_insvc[id]);
                complete(id);
            end else tick(1 + rndn(3));
            if (rndn(30) == 0) wr(A_PRIO(1 + rndn(16)), 32'(rndn(5)));
        end
        src = '0;
        test_end();
    endtask

    // F4 ---------------------------------------------------------------
    task automatic sr_plic_complete_test();
        test_begin("sr_plic_complete_test");
        src = '0;
        do_reset();
        wr(A_PRIO(12), 32'h5);
        wr(A_ENA, 32'h1000);
        src[12] = 1'b1;
        tick(2);
        claim_exp(12, "cmpl:claim12");
        // input still high: in-service clears on the complete edge Ec, pending sets on
        // Ec+1, irq_mei on Ec+2
        tick(3);
        chk("cmpl:mei_low_before", 0, irq_mei);
        complete(12);                                    // returns 1 ns after Ec
        rd_exp(A_PEND, 32'h1000, "cmpl:pending_after_complete");   // read covers Ec+1, Ec+2
        chk("cmpl:mei_high", 1, irq_mei);
        claim_exp(12, "cmpl:claim_again");
        complete(12);
        @(negedge clk);                                  // between Ec and Ec+1
        chk("cmpl:mei_low_at_Ec", 0, irq_mei);
        tick(1);                                         // after Ec+1: pending set
        chk("cmpl:mei_low_at_Ec+1", 0, irq_mei);
        tick(1);                                         // after Ec+2
        chk("cmpl:mei_high_at_Ec+2", 1, irq_mei);
        src[12] = 1'b0;
        claim_exp(12, "cmpl:claim3");
        complete(12);
        tick(3);
        rd_exp(A_PEND, 0, "cmpl:input_low_no_repend");
        chk("cmpl:mei_low", 0, irq_mei);
        // completes of several sources in any order
        set_all_prio(3'd3);
        wr(A_ENA, 32'h0001_FFFE);
        src = 16'hFFFF;
        tick(1);
        src = '0;
        for (int i = 1; i <= 16; i++) claim_exp(i, $sformatf("multi:claim%0d", i));
        for (int i = 16; i >= 1; i -= 2) complete(i);
        src = 16'hFFFF;
        tick(1);
        src = '0;
        rd_exp(A_PEND, 32'h0001_5554, "multi:even_repend_only");
        for (int i = 1; i <= 16; i += 2) complete(i);
        for (int i = 2; i <= 16; i += 2) claim_exp(i, $sformatf("multi:reclaim%0d", i));
        for (int i = 2; i <= 16; i += 2) complete(i);
        // high strobe-masked bytes do not matter: id 7 written with garbage in bytes 1..3
        src[7] = 1'b1;
        tick(1);
        src[7] = 1'b0;
        claim_exp(7, "strb:claim7");
        wr(A_CLAIM, 32'hDEAD_BE07, 4'b0001);             // id = 7
        src[7] = 1'b1;
        tick(1);
        src[7] = 1'b0;
        rd_exp(A_PEND, 32'h80, "strb:completed_with_byte0_only");
        claim_exp(7, "strb:claim7b");
        complete(7);
        rand_ops(2000, 32'hC0E1_0001, 30, 35, 5, 5, 5, 20, 0);
        src = '0;
        test_end();
    endtask

    task automatic sr_plic_complete_ignored_test();
        test_begin("sr_plic_complete_ignored_test");
        src = '0;
        do_reset();
        set_all_prio(3'd2);
        wr(A_ENA, 32'h0001_FFFE);
        src[3] = 1'b1;
        tick(1);
        claim_exp(3, "ign:claim3");                      // src[3] stays high from here
        // writes that must be ignored (source 3 stays in service)
        complete(0);
        complete(17);
        complete(32'h0000_0103);                         // 259
        complete(32'h8000_0003);                         // high bit set
        complete(32'hFFFF_FFFF);
        wr(A_CLAIM, 32'h0000_0003, 4'b0000);             // nothing strobed -> id 0
        wr(A_CLAIM, 32'h0000_0003, 4'b1110);             // byte 0 not strobed -> id 0
        wr(A_CLAIM, 32'h0000_0300, 4'b0010);             // id 0x300
        complete(4);                                     // not in service
        complete(16);
        tick(3);
        rd_exp(A_PEND, 0, "ign:still_in_service");
        // not enabled: ignored
        wr(A_ENA, 32'h0001_FFF6);                        // source 3 disabled
        complete(3);
        wr(A_ENA, 32'h0001_FFFE);
        tick(3);
        rd_exp(A_PEND, 0, "ign:disabled_complete_ignored");
        claim_exp(0, "ign:nothing_to_claim");
        // complete of an id that was never claimed but is pending: no effect on pending
        src[5] = 1'b1;
        tick(1);
        src[5] = 1'b0;
        complete(5);
        rd_exp(A_PEND, 32'h20, "ign:pending5_unaffected");
        claim_exp(5, "ign:claim5");
        // valid complete finally
        complete(3);
        rd_exp(A_PEND, 32'h8, "ign:valid_complete_repends3");
        src[3] = 1'b0;
        claim_exp(3, "ign:claim3b");
        complete(3); complete(5);
        // double complete: second is ignored (not in service any more)
        src[3] = 1'b1;
        tick(1);
        src[3] = 1'b0;
        claim_exp(3, "ign:claim3c");
        complete(3);
        complete(3);
        rd_exp(A_PEND, 0, "ign:double_complete");
        // randomized garbage completes
        rng = 32'h1C0E_0001;
        for (int i = 0; i < 1500; i++) begin
            logic [31:0] d;
            src = '0;
            if (rndn(4) == 0) src[1 + rndn(16)] = 1'b1;
            case (rndn(6))
                0: rd(A_CLAIM, d);
                1: wr(A_CLAIM, rnd(), rnd()[3:0]);
                2: wr(A_CLAIM, 32'(rndn(20)), rnd()[3:0]);
                3: wr(A_ENA, rnd());
                4: rd(A_PEND, d);
                default: wr(A_CLAIM, 32'(rndn(18)));
            endcase
        end
        src = '0;
        test_end();
    endtask

    task automatic sr_plic_masked_until_complete_test();
        test_begin("sr_plic_masked_until_complete_test");
        src = '0;
        do_reset();
        wr(A_PRIO(15), 32'h7);
        wr(A_PRIO(1), 32'h1);
        wr(A_ENA, 32'h0000_8002);
        src[15] = 1'b1;
        tick(1);
        claim_exp(15, "mask:claim15");
        // input toggles / pulses while in service: never pending
        for (int i = 0; i < 40; i++) begin
            src[15] = rnd()[0];
            tick(1 + rndn(3));
        end
        src[15] = 1'b1;
        tick(1);
        rd_exp(A_PEND, 0, "mask:no_pending_in_service");
        chk("mask:no_mei", 0, irq_mei);
        // other sources still work
        src[1] = 1'b1;
        tick(1);
        src[1] = 1'b0;
        tick(1);
        chk("mask:other_source_mei", 1, irq_mei);
        claim_exp(1, "mask:claim1");
        complete(1);
        // disabled while in service: stays in service, complete ignored until re-enabled
        wr(A_ENA, 32'h0000_0002);
        complete(15);
        tick(4);
        rd_exp(A_PEND, 0, "mask:disabled_stays_in_service");
        wr(A_ENA, 32'h0000_8002);
        tick(4);
        rd_exp(A_PEND, 0, "mask:reenabled_still_in_service");
        complete(15);
        rd_exp(A_PEND, 32'h8000, "mask:repend_after_enabled_complete");
        src[15] = 1'b0;
        claim_exp(15, "mask:claim15b");
        complete(15);
        // single-cycle pulse right after the complete edge is captured
        src[15] = 1'b1;
        tick(1);
        src[15] = 1'b0;
        claim_exp(15, "mask:claim15c");
        wr(A_CLAIM, 32'd15);                             // complete edge Ec
        src[15] = 1'b1;                                  // high only for edge Ec+1
        tick(1);
        src[15] = 1'b0;
        rd_exp(A_PEND, 32'h8000, "mask:pulse_after_complete_captured");
        claim_exp(15, "mask:claim15d");
        // pulse that ends exactly at the complete edge is NOT captured (in service then)
        src[15] = 1'b1;                                  // sampled by the setup edge and Ec
        wr(A_CLAIM, 32'd15);
        src[15] = 1'b0;
        tick(2);
        rd_exp(A_PEND, 0, "mask:pulse_ending_at_complete_edge_lost");
        // random: claims with sources held high
        set_all_prio(3'd3);
        wr(A_ENA, 32'h0001_FFFE);
        rand_ops(2000, 32'h3A5C_0001, 30, 25, 5, 10, 5, 25, 0);
        src = '0;
        test_end();
    endtask

    // F5 ---------------------------------------------------------------
    task automatic sr_plic_mei_test();
        test_begin("sr_plic_mei_test");
        src = '0;
        do_reset();
        chk("mei:reset", 0, irq_mei);
        wr(A_PRIO(2), 32'h1);
        wr(A_ENA, 32'h4);
        src[2] = 1'b1;                                   // 1 ns after edge E0
        @(negedge clk); chk("mei:E0", 0, irq_mei);
        tick(1);                                         // after E1: pending
        src[2] = 1'b0;
        chk("mei:E1_pending_only", 0, irq_mei);
        tick(1);                                         // after E2
        chk("mei:E2_high", 1, irq_mei);
        tick(10);
        chk("mei:held", 1, irq_mei);
        // falls one edge after the claim edge (does not wait for the complete)
        claim_exp(2, "mei:claim2");                      // returns 1 ns after claim edge Ek
        chk("mei:still_high_at_Ek", 1, irq_mei);
        tick(1);
        chk("mei:low_at_Ek+1", 0, irq_mei);
        // two qualifying sources: stays high until the last is claimed
        wr(A_PRIO(3), 32'h2);
        wr(A_ENA, 32'hC);
        complete(2);
        src = 16'h0006;
        tick(1);
        src = '0;
        tick(1);
        chk("mei:two", 1, irq_mei);
        claim_exp(3, "mei:claim3");
        tick(1);
        chk("mei:one_left", 1, irq_mei);
        claim_exp(2, "mei:claim2b");
        tick(1);
        chk("mei:none_left", 0, irq_mei);
        complete(2); complete(3);
        // enable / priority / threshold writes act one edge after their write edge
        src[3] = 1'b1;
        tick(1);
        src[3] = 1'b0;
        wr(A_ENA, 32'h4);                                // disable 3 (write edge Ew)
        chk("mei:at_Ew", 1, irq_mei);
        tick(1);
        chk("mei:Ew+1_disabled", 0, irq_mei);
        wr(A_ENA, 32'hC);
        chk("mei:at_Ew_enable", 0, irq_mei);
        tick(1);
        chk("mei:Ew+1_enabled", 1, irq_mei);
        wr(A_PRIO(3), 32'h0);
        tick(1);
        chk("mei:prio0", 0, irq_mei);
        wr(A_PRIO(3), 32'h2);
        tick(1);
        chk("mei:prio2", 1, irq_mei);
        claim_exp(3, "mei:claim3c");
        complete(3);
        rand_ops(2500, 32'h3E10_0001, 25, 25, 15, 15, 10, 10, 0);
        src = '0;
        test_end();
    endtask

    task automatic sr_plic_threshold_test();
        test_begin("sr_plic_threshold_test");
        src = '0;
        do_reset();
        wr(A_ENA, 32'h0001_FFFE);
        // one source at each priority p = 1..7 (source p), threshold sweep
        for (int p = 1; p <= 7; p++) begin
            for (int i = 1; i <= 16; i++) wr(A_PRIO(i), (i == 4) ? 32'(p) : 32'h0);
            src[4] = 1'b1;
            tick(1);
            src[4] = 1'b0;
            for (int t = 0; t <= 7; t++) begin
                wr(A_THR, 32'(t));
                tick(1);
                chk($sformatf("thr:p%0d_t%0d", p, t), (p > t) ? 1 : 0, irq_mei);   // strict >
            end
            wr(A_THR, 32'h0);
            claim_exp(4, $sformatf("thr:claim_p%0d", p));
            complete(4);
        end
        // threshold 7 masks everything
        set_all_prio(3'd7);
        wr(A_THR, 32'h7);
        src = 16'hFFFF;
        tick(1);
        src = '0;
        tick(3);
        chk("thr7:all_masked", 0, irq_mei);
        wr(A_THR, 32'h6);
        tick(1);
        chk("thr6:prio7_passes", 1, irq_mei);
        for (int i = 1; i <= 16; i++) claim_exp(i, $sformatf("thr:drain%0d", i));
        for (int i = 1; i <= 16; i++) complete(i);
        // threshold above the top pending priority: claim still works, mei low
        set_all_prio(3'd3);
        wr(A_THR, 32'h3);
        src[8] = 1'b1;
        tick(1);
        src[8] = 1'b0;
        tick(2);
        chk("thr:eq_masks", 0, irq_mei);
        claim_exp(8, "thr:claim_below_threshold");
        complete(8);
        // random threshold / priority churn
        rand_ops(2500, 32'h7E5E_0001, 20, 20, 20, 5, 25, 10, 0);
        src = '0;
        test_end();
    endtask

    task automatic sr_plic_enable_mask_test();
        test_begin("sr_plic_enable_mask_test");
        src = '0;
        do_reset();
        set_all_prio(3'd1);
        src = 16'hFFFF;
        tick(1);
        src = '0;
        tick(2);
        chk("ena:all_disabled", 0, irq_mei);
        for (int i = 1; i <= 16; i++) begin
            wr(A_ENA, 32'h1 << i);
            tick(1);
            chk($sformatf("ena:only_%0d", i), 1, irq_mei);
            wr(A_ENA, ~(32'h1 << i) & 32'h0001_FFFE);    // all but i
            tick(1);
            chk($sformatf("ena:all_but_%0d", i), 1, irq_mei);
        end
        wr(A_ENA, 32'h1);                                // bit 0 = no source
        tick(1);
        chk("ena:bit0_only", 0, irq_mei);
        // claim respects the enable
        wr(A_ENA, 32'h0001_0000);
        claim_exp(16, "ena:claim_only_enabled_16");
        claim_exp(0, "ena:others_disabled");
        wr(A_ENA, 32'h0001_FFFE);
        for (int i = 1; i <= 15; i++) claim_exp(i, $sformatf("ena:drain%0d", i));
        for (int i = 1; i <= 16; i++) complete(i);
        // byte-wise enables (pstrb) mask accordingly
        src = 16'hFFFF;
        tick(1);
        src = '0;
        wr(A_ENA, 32'h0);
        wr(A_ENA, 32'h0001_0000, 4'b0100);               // only source 16
        tick(1);
        chk("ena:strb_byte2", 1, irq_mei);
        claim_exp(16, "ena:strb_claim16");
        wr(A_ENA, 32'hFFFF_FFFF, 4'b0010);               // sources 8..15
        claim_exp(8, "ena:strb_claim8");
        wr(A_ENA, 32'h0001_FFFE);
        for (int i = 1; i <= 15; i++) if (i < 8 || i > 8) claim_exp(i, $sformatf("ena:strb_drain%0d", i));
        for (int i = 1; i <= 16; i++) complete(i);
        rand_ops(2500, 32'hE0AB_0001, 20, 20, 5, 30, 5, 20, 0);
        src = '0;
        test_end();
    endtask

    // long random stress of all 16 sources against the model ---------------
    task automatic sr_plic_random_test();
        test_begin("sr_plic_random_test");
        src = '0;
        do_reset();
        rand_ops(4000, 32'h5EED_A001, 25, 22, 12, 10, 8, 18, 5);
        src = '0;
        do_reset(2);
        set_all_prio(3'd5);
        wr(A_ENA, 32'h0001_FFFE);
        rand_ops(4000, 32'h5EED_A002, 35, 30, 4, 4, 4, 18, 5);
        test_end();
    endtask

    // ------------------------------------------------------------------ main
    initial begin
        $display("sr_plic_tb: start");
        tick(2);
        sr_plic_reg_reset_test();
        sr_plic_reg_access_test();
        sr_plic_pending_test();
        sr_plic_pending_sticky_test();
        sr_plic_claim_priority_test();
        sr_plic_claim_tie_test();
        sr_plic_claim_none_test();
        sr_plic_complete_test();
        sr_plic_complete_ignored_test();
        sr_plic_masked_until_complete_test();
        sr_plic_mei_test();
        sr_plic_threshold_test();
        sr_plic_enable_mask_test();
        sr_plic_random_test();
        sr_plic_unmapped_test();                         // last: unaligned accesses at its end
        tick(4);
        $display("sr_plic_tb: cycles=%0d claims=%0d empty_claims=%0d completes=%0d ignored_completes=%0d pending_sets=%0d irq_mei_edges=%0d unaligned_accesses=%0d",
                 cycle, n_claims, n_claim0, n_completes, n_compl_ign, n_pend_sets, n_mei_edges, n_unal);
        if (nfail == 0)
            $display("PASS sr_plic_tb: %0d tests, %0d checks, %0d cycles", ntests, nchk, cycle);
        else
            $display("FAIL sr_plic_tb %0d summary exp=0 got=%0d (mismatches in %0d of %0d tests, %0d checks)",
                     cycle, nfail, nbad, ntests, nchk);
        $finish;
    end

endmodule
