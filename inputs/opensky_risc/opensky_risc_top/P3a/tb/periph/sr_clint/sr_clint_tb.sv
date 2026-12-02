// =============================================================================
// sr_clint_tb.sv - independent self-checking testbench for sr_clint
// Written from sr_clint.spec.yaml / sr_clint_regs.rdl / ctx.md / decisions.md
// only (the RTL was not read).
//
// Structure
//   - APB4 master BFM (setup + access phase, waits for pready, pslverr checked)
//   - cycle-accurate reference model, stepped and compared every clk cycle
//     (irq_msi, irq_mti, mtime port, prdata of every read, pslverr)
//   - one named test per spec feature test name, each = directed corner cases
//     with explicit expected values + a randomized section (fixed seeds)
//
// Timing convention: stimulus changes 1 ns after posedge clk, the monitor
// samples at negedge clk.  At the negedge between edge k and k+1 the DUT
// outputs show the state after edge k and the inputs are those edge k+1 samples.
//
// Output: "FAIL <test> <cycle> <signal> exp=<hex> got=<hex>" per mismatch (first
// few per test), one line starting with PASS at the end when clean.
// =============================================================================
`timescale 1ns/1ps
module tb #(
    // Defaults = decisions.md (what the gate checks): pstrb = 0 is not a write;
    // paddr[1:0] are ignored (periph_conv.md "Interface", decisions.md).  The other
    // values exist for diagnosis only.
    parameter bit P_STRB0_IS_WRITE  = 1'b0,
    parameter bit P_UNALIGNED_ALIAS = 1'b1
);

    localparam logic [15:0] A_MSIP = 16'h0000;
    localparam logic [15:0] A_CMPL = 16'h4000;
    localparam logic [15:0] A_CMPH = 16'h4004;
    localparam logic [15:0] A_TIML = 16'hBFF8;
    localparam logic [15:0] A_TIMH = 16'hBFFC;
    localparam logic [15:0] A_DIV  = 16'hC000;

    localparam int MAX_PRINT_PER_TEST = 8;
    localparam int WATCHDOG_CYCLES    = 1500000;

    // ------------------------------------------------------------------ DUT
    logic        clk = 1'b0;
    logic        rst = 1'b1;
    logic        psel = 1'b0, penable = 1'b0, pwrite = 1'b0;
    logic [2:0]  pprot = 3'b0;
    logic [15:0] paddr = 16'h0;
    logic [31:0] pwdata = 32'h0;
    logic [3:0]  pstrb = 4'h0;
    wire         pready, pslverr;
    wire  [31:0] prdata;
    wire         irq_msi, irq_mti;
    wire  [63:0] mtime;

    sr_clint dut (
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
        .irq_msi       (irq_msi),
        .irq_mti       (irq_mti),
        .mtime         (mtime)
    );

    always #10 clk = ~clk;

    // ----------------------------------------------------------- bookkeeping
    string       cur_test = "init";
    int unsigned cycle    = 0;
    longint      nchk     = 0;      // comparisons performed
    longint      tchk0    = 0;
    int          nfail    = 0;      // mismatches (all)
    int          tfail    = 0;      // mismatches in the current test
    int          ntests   = 0;
    int          nbad     = 0;
    int          n_rd = 0, n_wr = 0, n_ticks = 0, n_mti_edges = 0, n_dropped = 0, n_unal = 0;
    int          ua_pct = 25;   // % of word-aligned accesses sent with random paddr[1:0]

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
        cur_test = name;
        tfail    = 0;
        tchk0    = nchk;
        ntests++;
    endtask

    task automatic test_end();
        if (tfail == 0) $display("  [ok ] %-28s checks=%0d", cur_test, nchk - tchk0);
        else begin
            nbad++;
            $display("  [BAD] %-28s checks=%0d mismatches=%0d", cur_test, nchk - tchk0, tfail);
        end
    endtask

    // ------------------------------------------------------------------ PRNG
    logic [31:0] rng = 32'h1;
    function automatic logic [31:0] rnd();
        rng = rng ^ (rng << 13);
        rng = rng ^ (rng >> 17);
        rng = rng ^ (rng << 5);
        return rng;
    endfunction
    function automatic int unsigned rndn(input int unsigned n);   // 0 .. n-1
        return rnd() % n;
    endfunction

    // ------------------------------------------------------- reference model
    logic        m_valid = 1'b0;
    logic        m_msip;
    logic [63:0] m_cmp;
    logic [63:0] m_time;
    logic [15:0] m_div;
    logic [15:0] m_cnt;
    logic        m_mti;
    logic        rst_q = 1'b1;
    bit          allow_tim_strb0 = 1'b0;   // random mtime writes with pstrb = 0 (mtime_write_test only)

    function automatic logic [31:0] merge(input logic [31:0] old, input logic [31:0] d, input logic [3:0] s);
        logic [31:0] r;
        r = old;
        for (int b = 0; b < 4; b++) if (s[b]) r[8*b +: 8] = d[8*b +: 8];
        return r;
    endfunction

    function automatic logic [15:0] dec(input logic [15:0] a);
        return P_UNALIGNED_ALIAS ? {a[15:2], 2'b00} : a;
    endfunction

    function automatic logic [31:0] m_read(input logic [15:0] a);
        case (dec(a))
            A_MSIP:  return {31'b0, m_msip};
            A_CMPL:  return m_cmp[31:0];
            A_CMPH:  return m_cmp[63:32];
            A_TIML:  return m_time[31:0];
            A_TIMH:  return m_time[63:32];
            A_DIV:   return {16'b0, m_div};
            default: return 32'h0;
        endcase
    endfunction

    always @(negedge clk) begin : monitor
        logic        n_mti, tick, acc, mt_wr;
        logic [31:0] t32;
        cycle++;
        // ---- compare the DUT with the model state after the last edge
        if (m_valid && !(rst && !rst_q)) begin
            chk("irq_msi", m_msip, irq_msi);
            chk("irq_mti", m_mti, irq_mti);
            chk("mtime", m_time, mtime);
            if (psel && penable && pready) begin
                chk("pslverr", 0, pslverr);
                if (!pwrite) begin
                    chk($sformatf("prdata@%04h", paddr), m_read(paddr), prdata);
                    n_rd++;
                end else n_wr++;
            end
        end
        rst_q = rst;
        // ---- next state (what the coming posedge does)
        if (rst) begin
            m_valid = 1'b1;
            m_msip  = 1'b0;
            m_cmp   = '1;
            m_time  = '0;
            m_div   = 16'd50;
            m_cnt   = '0;
            m_mti   = 1'b0;
        end else if (m_valid) begin
            n_mti = (m_time >= m_cmp);                          // previous-cycle compare
            tick  = ({1'b0, m_cnt} + 17'd1 >= {1'b0, m_div});   // free-running prescaler
            m_cnt = tick ? 16'd0 : m_cnt + 16'd1;
            acc   = psel && penable && pready && pwrite;
            mt_wr = 1'b0;
            if (acc) begin
                case (dec(paddr))
                    A_MSIP: if (pstrb[0]) m_msip = pwdata[0];
                    A_CMPL: m_cmp[31:0]  = merge(m_cmp[31:0],  pwdata, pstrb);
                    A_CMPH: m_cmp[63:32] = merge(m_cmp[63:32], pwdata, pstrb);
                    A_TIML: if (pstrb != 4'h0 || P_STRB0_IS_WRITE) begin
                                m_time[31:0] = merge(m_time[31:0], pwdata, pstrb);
                                mt_wr = 1'b1;
                            end
                    A_TIMH: if (pstrb != 4'h0 || P_STRB0_IS_WRITE) begin
                                m_time[63:32] = merge(m_time[63:32], pwdata, pstrb);
                                mt_wr = 1'b1;
                            end
                    A_DIV:  begin
                                t32   = merge({16'b0, m_div}, pwdata, pstrb);
                                m_div = t32[15:0];
                            end
                    default: ;
                endcase
            end
            if (tick && !mt_wr) begin m_time = m_time + 64'd1; n_ticks++; end
            if (tick && mt_wr) n_dropped++;
            if (n_mti != m_mti) n_mti_edges++;
            m_mti = n_mti;
        end
        if (cycle > WATCHDOG_CYCLES) begin
            $display("FAIL %s %0d watchdog exp=0 got=1", cur_test, cycle);
            $finish;
        end
    end

    // --------------------------------------------------------------- APB BFM
    // Called 1 ns after a posedge; returns 1 ns after the edge that ends the
    // access (so a call that follows immediately is a back-to-back transfer).
    task automatic tick(input int n);
        repeat (n) @(posedge clk);
        #1;
    endtask

    task automatic apb_xfer(input logic wr, input logic [15:0] addr, input logic [31:0] wdata,
                            input logic [3:0] strb, output logic [31:0] rdata);
        int w;
        psel    = 1'b1;
        penable = 1'b0;
        pwrite  = wr;
        paddr   = addr;
        if (P_UNALIGNED_ALIAS && addr[1:0] == 2'b00 && rndn(100) < ua_pct) begin
            paddr[1:0] = rnd()[1:0];           // paddr[1:0] ignored: same register
            if (paddr[1:0] != 2'b00) n_unal++;
        end
        pwdata  = wdata;
        pstrb   = strb;
        pprot   = rnd()[2:0];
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
        psel    = 1'b0;
        penable = 1'b0;
        pwrite  = 1'b0;
        pstrb   = 4'h0;
    endtask

    task automatic wr(input logic [15:0] addr, input logic [31:0] data, input logic [3:0] strb = 4'hF);
        logic [31:0] dummy;
        apb_xfer(1'b1, addr, data, strb, dummy);
    endtask

    task automatic rd(input logic [15:0] addr, output logic [31:0] data);
        apb_xfer(1'b0, addr, 32'h0, 4'h0, data);
    endtask

    task automatic rd_exp(input logic [15:0] addr, input logic [31:0] exp, input string sig);
        logic [31:0] d;
        rd(addr, d);
        chk(sig, exp, d);
    endtask

    task automatic do_reset(input int n = 3);
        psel = 1'b0; penable = 1'b0; pwrite = 1'b0;
        rst  = 1'b1;
        tick(n);
        rst  = 1'b0;
    endtask

    // ------------------------------------------------------ random stimulus
    function automatic logic [15:0] rand_unmapped_addr();
        logic [15:0] a;
        do begin
            case (rndn(4))
                0: a = rnd()[15:0];
                1: a = {rnd()[15:2], 2'b00};
                2: a = 16'h4000 + {rnd()[3:2], 2'b00} + 16'h8;
                default: a = 16'hBFF0 + {rnd()[5:2], 2'b00};
            endcase
        end while (a[15:2] == A_MSIP[15:2] || a[15:2] == A_CMPL[15:2] || a[15:2] == A_CMPH[15:2] ||
                   a[15:2] == A_TIML[15:2] || a[15:2] == A_TIMH[15:2] || a[15:2] == A_DIV[15:2]);
        return a;                    // word-aligned and never inside a mapped word
    endfunction

    function automatic logic [31:0] gen_data(input logic [15:0] a);
        int unsigned r;
        r = rndn(100);
        case (a)
            A_DIV: begin
                if (r < 60)      return {16'b0, 13'b0, rnd()[2:0]} % 6;
                else if (r < 78) return 32'd6 + rndn(55);
                else if (r < 90) return rnd() & 32'hFFFF_01FF;
                else             return rnd();
            end
            A_TIML: begin
                if (r < 30)      return 32'hFFFF_FFF0 + rndn(16);
                else if (r < 65) return m_cmp[31:0] - rndn(10);
                else if (r < 75) return m_cmp[31:0] + rndn(4);
                else             return rnd();
            end
            A_TIMH: begin
                if (r < 45)      return m_cmp[63:32];
                else if (r < 60) return 32'hFFFF_FFFF;
                else if (r < 75) return 32'h0;
                else if (r < 85) return m_cmp[63:32] - 32'd1;
                else             return rnd();
            end
            A_CMPL: begin
                if (r < 45)      return m_time[31:0] + rndn(14);
                else if (r < 60) return 32'hFFFF_FFFF;
                else if (r < 70) return 32'h0;
                else             return rnd();
            end
            A_CMPH: begin
                if (r < 50)      return m_time[63:32];
                else if (r < 65) return 32'hFFFF_FFFF;
                else if (r < 75) return 32'h0;
                else if (r < 85) return m_time[63:32] + 32'd1;
                else             return rnd();
            end
            default: return (r < 50) ? {31'b0, rnd()[0]} : rnd();
        endcase
    endfunction

    // weights: msip, mtimecmp, mtime, tickdiv, unmapped write, read
    task automatic rand_ops(input int n, input logic [31:0] seed,
                            input int w_msip, input int w_cmp, input int w_tim,
                            input int w_div, input int w_unm, input int w_rd);
        int unsigned tot, r;
        logic [15:0] a;
        logic [31:0] d;
        logic [3:0]  s;
        rng = seed;
        tot = w_msip + w_cmp + w_tim + w_div + w_unm + w_rd;
        for (int i = 0; i < n; i++) begin
            r = rndn(tot);
            s = (rndn(100) < 75) ? 4'hF : rnd()[3:0];
            if (r < w_msip) begin
                a = A_MSIP; wr(a, gen_data(a), s);
            end else if (r < w_msip + w_cmp) begin
                a = rnd()[0] ? A_CMPL : A_CMPH; wr(a, gen_data(a), s);
            end else if (r < w_msip + w_cmp + w_tim) begin
                a = (rndn(3) != 0) ? A_TIML : A_TIMH;
                if (s == 4'h0 && !allow_tim_strb0) s = 4'hF;
                wr(a, gen_data(a), s);
            end else if (r < w_msip + w_cmp + w_tim + w_div) begin
                a = A_DIV; wr(a, gen_data(a), s);
            end else if (r < w_msip + w_cmp + w_tim + w_div + w_unm) begin
                wr(rand_unmapped_addr(), rnd(), s);
            end else begin
                case (rndn(8))
                    0: a = A_MSIP;
                    1: a = A_CMPL;
                    2: a = A_CMPH;
                    3: a = A_TIML;
                    4: a = A_TIMH;
                    5: a = A_DIV;
                    6: a = A_TIML;
                    default: a = rand_unmapped_addr();
                endcase
                rd(a, d);
            end
            // idle gaps (none = back-to-back)
            r = rndn(100);
            if (r < 35)      tick(1 + rndn(3));
            else if (r < 38) tick(1 + rndn(120));
        end
    endtask

    // Count clk cycles between mtime increments: exactly max(N,1) each.
    task automatic measure_period(input int n, input int k, input string tag);
        logic [63:0] prev;
        int c, per;
        per  = (n < 2) ? 1 : n;
        prev = mtime;
        c    = 0;
        while (mtime == prev && c <= per + 1) begin tick(1); c++; end
        chk({tag, ":first_tick_within_one_period"}, 1, (c <= per) ? 1 : 0);
        chk({tag, ":mtime_inc"}, prev + 64'd1, mtime);
        prev = mtime;
        for (int i = 0; i < k; i++) begin
            c = 0;
            while (mtime == prev && c <= per + 1) begin tick(1); c++; end
            chk({tag, ":period"}, per, c);
            chk({tag, ":mtime_inc"}, prev + 64'd1, mtime);
            prev = mtime;
        end
    endtask

    task automatic check_reset_state(input string tag);
        logic [31:0] d;
        chk({tag, ":irq_msi"}, 0, irq_msi);
        chk({tag, ":irq_mti"}, 0, irq_mti);
        chk({tag, ":mtime"}, 0, mtime);
        tick(49);
        chk({tag, ":mtime@49"}, 0, mtime);             // first tick is tickdiv (50) cycles after release
        tick(1);
        chk({tag, ":mtime@50"}, 1, mtime);
        rd_exp(A_MSIP, 32'h0,         {tag, ":MSIP"});
        rd_exp(A_CMPL, 32'hFFFF_FFFF, {tag, ":MTIMECMP"});
        rd_exp(A_CMPH, 32'hFFFF_FFFF, {tag, ":MTIMECMPH"});
        rd_exp(A_DIV,  32'd50,        {tag, ":TICKDIV"});
        rd_exp(A_TIMH, 32'h0,         {tag, ":MTIMEH"});
        rd(A_TIML, d);
        chk({tag, ":MTIME"}, 1, d);
        chk({tag, ":irq_mti_end"}, 0, irq_mti);
    endtask

    // ================================================================ tests
    // F1 ---------------------------------------------------------------
    task automatic sr_clint_reg_reset_test();
        test_begin("sr_clint_reg_reset_test");
        do_reset(4);
        check_reset_state("por");
        // dirty every register, then reset again
        wr(A_MSIP, 32'h1);
        wr(A_DIV,  32'h3);
        wr(A_TIML, 32'h0000_1234);
        wr(A_TIMH, 32'h0000_0055);
        wr(A_CMPH, 32'h0);
        wr(A_CMPL, 32'h10);
        tick(4);
        chk("dirty:irq_msi", 1, irq_msi);
        chk("dirty:irq_mti", 1, irq_mti);
        do_reset(1);                                    // one-cycle reset is enough (synchronous)
        check_reset_state("rst1");
        // randomized: random activity, reset at a random point, reset state again
        for (int i = 0; i < 6; i++) begin
            rand_ops(60, 32'hC11A_0001 + i, 10, 25, 25, 15, 5, 20);
            do_reset(1 + i % 3);
            check_reset_state($sformatf("rst_rand%0d", i));
        end
        test_end();
    endtask

    task automatic sr_clint_reg_access_test();
        logic [31:0] pat [6];
        logic [31:0] d, e;
        test_begin("sr_clint_reg_access_test");
        pat[0] = 32'hFFFF_FFFF; pat[1] = 32'h0; pat[2] = 32'hA5A5_5A5A;
        pat[3] = 32'h5A5A_A5A5; pat[4] = 32'h8000_0001; pat[5] = 32'h0123_4567;
        do_reset();
        wr(A_DIV, 32'hFFFF);                            // ~no ticks while mtime is read back
        rd_exp(A_DIV, 32'h0000_FFFF, "TICKDIV");
        foreach (pat[i]) begin
            wr(A_MSIP, pat[i]); rd_exp(A_MSIP, {31'b0, pat[i][0]}, "MSIP");            // bits 31:1 reserved
            wr(A_CMPL, pat[i]); rd_exp(A_CMPL, pat[i], "MTIMECMP");
            wr(A_CMPH, ~pat[i]); rd_exp(A_CMPH, ~pat[i], "MTIMECMPH");
            rd_exp(A_CMPL, pat[i], "MTIMECMP_indep");
            wr(A_TIML, pat[i]); rd_exp(A_TIML, pat[i], "MTIME");
            wr(A_TIMH, ~pat[i]); rd_exp(A_TIMH, ~pat[i], "MTIMEH");
            rd_exp(A_TIML, pat[i], "MTIME_indep");
            chk("mtime_port", {~pat[i], pat[i]}, mtime);
            wr(A_DIV, pat[i] | 32'h0000_8000);                                         // keep the divider large
            rd_exp(A_DIV, {16'b0, pat[i][15:0] | 16'h8000}, "TICKDIV");                // bits 31:16 reserved
        end
        // byte strobes: every strobe combination on every register
        wr(A_DIV, 32'hFFFF);
        for (int s = 0; s < 16; s++) begin
            wr(A_CMPL, 32'h1111_1111); wr(A_CMPL, 32'hA1B2_C3D4, s[3:0]);
            rd_exp(A_CMPL, merge(32'h1111_1111, 32'hA1B2_C3D4, s[3:0]), "MTIMECMP_strb");
            wr(A_CMPH, 32'h2222_2222); wr(A_CMPH, 32'h5E6F_7081, s[3:0]);
            rd_exp(A_CMPH, merge(32'h2222_2222, 32'h5E6F_7081, s[3:0]), "MTIMECMPH_strb");
            wr(A_TIML, 32'h3333_3333); wr(A_TIML, 32'h9A8B_7C6D, s[3:0]);
            rd_exp(A_TIML, merge(32'h3333_3333, 32'h9A8B_7C6D, s[3:0]), "MTIME_strb");
            wr(A_TIMH, 32'h4444_4444); wr(A_TIMH, 32'h0F1E_2D3C, s[3:0]);
            rd_exp(A_TIMH, merge(32'h4444_4444, 32'h0F1E_2D3C, s[3:0]), "MTIMEH_strb");
            wr(A_MSIP, 32'h0); wr(A_MSIP, 32'hFFFF_FFFF, s[3:0]);
            rd_exp(A_MSIP, {31'b0, s[0]}, "MSIP_strb");
            wr(A_DIV, 32'h0000_FFFF); wr(A_DIV, 32'hFFFF_8421, s[3:0]);
            e = merge(32'h0000_FFFF, 32'hFFFF_8421, s[3:0]) & 32'h0000_FFFF;
            rd_exp(A_DIV, e, "TICKDIV_strb");
            wr(A_DIV, 32'hFFFF);
        end
        // randomized register traffic (model-checked), dividers stay random
        rand_ops(1200, 32'hACCE_5501, 15, 25, 20, 10, 0, 40);
        test_end();
    endtask

    task automatic sr_clint_unmapped_test();
        logic [15:0] al [12];
        logic [15:0] a;
        logic [31:0] d;
        test_begin("sr_clint_unmapped_test");
        al[0] = 16'h0004; al[1] = 16'h0008; al[2] = 16'h3FFC; al[3] = 16'h4008;
        al[4] = 16'h400C; al[5] = 16'hBFF4; al[6] = 16'hC004; al[7] = 16'hC008;
        al[8] = 16'hFFFC; al[9] = 16'h8000; al[10] = 16'h0FFC; al[11] = 16'hBFF0;
        do_reset();
        wr(A_DIV,  32'hFFFF);
        wr(A_CMPL, 32'h1357_9BDF);
        wr(A_CMPH, 32'h0246_8ACE);
        wr(A_TIML, 32'h0000_0100);
        wr(A_TIMH, 32'h0);
        // (a) word-aligned unmapped offsets (msip / mtimecmp of other harts, holes)
        foreach (al[i]) begin
            rd_exp(al[i], 32'h0, $sformatf("unmapped_rd@%04h", al[i]));
            wr(al[i], 32'hFFFF_FFFF);
            wr(al[i], 32'h0000_0001);
            rd_exp(al[i], 32'h0, $sformatf("unmapped_rd_after_wr@%04h", al[i]));
        end
        rd_exp(A_MSIP, 32'h0,         "MSIP_unchanged");
        rd_exp(A_CMPL, 32'h1357_9BDF, "MTIMECMP_unchanged");
        rd_exp(A_CMPH, 32'h0246_8ACE, "MTIMECMPH_unchanged");
        rd_exp(A_TIML, 32'h0000_0100, "MTIME_unchanged");
        rd_exp(A_TIMH, 32'h0,         "MTIMEH_unchanged");
        rd_exp(A_DIV,  32'h0000_FFFF, "TICKDIV_unchanged");
        chk("irq_msi", 0, irq_msi);
        chk("irq_mti", 0, irq_mti);
        // (b) randomized word-aligned unmapped accesses
        rng = 32'h0BAD_ADD4;
        for (int i = 0; i < 600; i++) begin
            a = rand_unmapped_addr();
            if (rnd()[0]) wr(a, rnd(), rnd()[3:0]);
            else          rd_exp(a, 32'h0, $sformatf("unmapped_rd@%04h", a));
            if (rndn(4) == 0) tick(rndn(3));
        end
        rd_exp(A_MSIP, 32'h0,         "MSIP_unchanged2");
        rd_exp(A_CMPL, 32'h1357_9BDF, "MTIMECMP_unchanged2");
        rd_exp(A_CMPH, 32'h0246_8ACE, "MTIMECMPH_unchanged2");
        rd_exp(A_TIML, 32'h0000_0100, "MTIME_unchanged2");
        rd_exp(A_DIV,  32'h0000_FFFF, "TICKDIV_unchanged2");
        // (c) paddr[1:0] are ignored (periph_conv.md / decisions.md): an unaligned
        //     address is exactly the register of its word; unmapped words stay unmapped.
        ua_pct = 0;
        rd_exp(16'h0001, 32'h0,         "alias_rd@0001=MSIP");
        rd_exp(16'h0003, 32'h0,         "alias_rd@0003=MSIP");
        rd_exp(16'h4001, 32'h1357_9BDF, "alias_rd@4001=MTIMECMP");
        rd_exp(16'h4002, 32'h1357_9BDF, "alias_rd@4002=MTIMECMP");
        rd_exp(16'h4003, 32'h1357_9BDF, "alias_rd@4003=MTIMECMP");
        rd_exp(16'h4006, 32'h0246_8ACE, "alias_rd@4006=MTIMECMPH");
        rd(16'hBFF9, d);
        chk("alias_rd@bff9=MTIME", 1, (d == 32'h100 || d == 32'h101) ? 1 : 0);
        rd_exp(16'hBFFE, 32'h0,         "alias_rd@bffe=MTIMEH");
        rd_exp(16'hC001, 32'h0000_FFFF, "alias_rd@c001=TICKDIV");
        rd_exp(16'hC003, 32'h0000_FFFF, "alias_rd@c003=TICKDIV");
        rd_exp(16'h0005, 32'h0, "alias_rd@0005=unmapped");
        rd_exp(16'h400B, 32'h0, "alias_rd@400b=unmapped");
        rd_exp(16'hBFF6, 32'h0, "alias_rd@bff6=unmapped");
        rd_exp(16'hC006, 32'h0, "alias_rd@c006=unmapped");
        // unaligned writes into unmapped words: ignored
        wr(16'h0006, 32'hFFFF_FFFF);
        wr(16'h4009, 32'hFFFF_FFFF);
        wr(16'hBFF5, 32'hFFFF_FFFF);
        wr(16'hC005, 32'hFFFF_FFFF);
        rd_exp(A_MSIP, 32'h0,         "MSIP_after_unmapped_unaligned_wr");
        rd_exp(A_CMPL, 32'h1357_9BDF, "MTIMECMP_after_unmapped_unaligned_wr");
        rd_exp(A_CMPH, 32'h0246_8ACE, "MTIMECMPH_after_unmapped_unaligned_wr");
        rd_exp(A_DIV,  32'h0000_FFFF, "TICKDIV_after_unmapped_unaligned_wr");
        // unaligned writes into mapped words land in that register (lanes from pstrb)
        wr(16'h0003, 32'h0000_0001);
        chk("alias_wr@0003:irq_msi", 1, irq_msi);
        rd_exp(A_MSIP, 32'h1, "alias_wr@0003=MSIP");
        wr(16'h4002, 32'hCAFE_F00D);
        rd_exp(A_CMPL, 32'hCAFE_F00D, "alias_wr@4002=MTIMECMP");
        wr(16'h4005, 32'h1234_5678, 4'b0100);
        rd_exp(A_CMPH, merge(32'h0246_8ACE, 32'h1234_5678, 4'b0100), "alias_wr@4005_strb0100=MTIMECMPH");
        wr(16'hBFFD, 32'h0000_0007);
        rd_exp(A_TIMH, 32'h7, "alias_wr@bffd=MTIMEH");
        wr(16'hBFFB, 32'h0000_0200);
        rd(A_TIML, d);
        chk("alias_wr@bffb=MTIME", 1, (d == 32'h200 || d == 32'h201) ? 1 : 0);
        wr(16'hC002, 32'h0000_0123);
        rd_exp(A_DIV, 32'h0000_0123, "alias_wr@c002=TICKDIV");
        ua_pct = 25;
        test_end();
    endtask

    // F2 ---------------------------------------------------------------
    task automatic sr_clint_msip_test();
        logic exp;
        test_begin("sr_clint_msip_test");
        do_reset();
        chk("irq_msi_reset", 0, irq_msi);
        wr(A_MSIP, 32'h1);                 chk("irq_msi_set", 1, irq_msi);        // right after the write edge
        rd_exp(A_MSIP, 32'h1, "MSIP");
        wr(A_MSIP, 32'h0);                 chk("irq_msi_clr", 0, irq_msi);
        wr(A_MSIP, 32'hFFFF_FFFE);         chk("irq_msi_reserved_bits", 0, irq_msi);
        rd_exp(A_MSIP, 32'h0, "MSIP_reserved");
        wr(A_MSIP, 32'hFFFF_FFFF);         chk("irq_msi_allones", 1, irq_msi);
        rd_exp(A_MSIP, 32'h1, "MSIP_reserved1");
        wr(A_MSIP, 32'h0, 4'b1110);        chk("irq_msi_strb1110", 1, irq_msi);   // byte 0 not written
        wr(A_MSIP, 32'h0, 4'b0000);        chk("irq_msi_strb0000", 1, irq_msi);
        wr(A_MSIP, 32'hFFFF_FF00, 4'b0001); chk("irq_msi_strb0001", 0, irq_msi);
        wr(A_MSIP, 32'h1, 4'b0001);        chk("irq_msi_strb0001_set", 1, irq_msi);
        // other registers do not disturb it
        wr(A_CMPL, 32'h0); wr(A_TIML, 32'h0); wr(A_DIV, 32'h0); wr(16'h0004, 32'h0);
        chk("irq_msi_indep", 1, irq_msi);
        tick(20);
        chk("irq_msi_hold", 1, irq_msi);
        // randomized toggling, directed expectation
        rng = 32'h5EED_0002;
        exp = 1'b1;
        for (int i = 0; i < 400; i++) begin
            logic [31:0] d;
            logic [3:0]  s;
            d = rnd();
            s = (rndn(4) == 0) ? rnd()[3:0] : 4'hF;
            wr(A_MSIP, d, s);
            if (s[0]) exp = d[0];
            chk("irq_msi_rand", exp, irq_msi);
            if (rndn(3) == 0) tick(rndn(4));
        end
        rand_ops(500, 32'h5EED_0003, 50, 5, 5, 5, 5, 30);
        test_end();
    endtask

    // F3 ---------------------------------------------------------------
    task automatic sr_clint_tick_test();
        logic [63:0] t0;
        test_begin("sr_clint_tick_test");
        do_reset();
        // reset divider 50: mtime = floor(n / 50) n cycles after reset release
        for (int n = 1; n <= 520; n++) begin
            tick(1);
            chk("mtime_div50", n / 50, mtime);
        end
        // tickdiv 0 and 1: every cycle
        wr(A_DIV, 32'h1);
        tick(2);
        t0 = mtime;
        for (int n = 1; n <= 100; n++) begin tick(1); chk("mtime_div1", t0 + n, mtime); end
        wr(A_DIV, 32'h0);
        tick(2);
        t0 = mtime;
        for (int n = 1; n <= 100; n++) begin tick(1); chk("mtime_div0", t0 + n, mtime); end
        measure_period(0, 40, "div0");
        wr(A_DIV, 32'h1); measure_period(1, 40, "div1");
        wr(A_DIV, 32'h2); measure_period(2, 40, "div2");
        wr(A_DIV, 32'h3); measure_period(3, 40, "div3");
        wr(A_DIV, 32'd50); measure_period(50, 12, "div50");
        // reads and unrelated writes do not disturb the tick
        wr(A_DIV, 32'h3);
        rand_ops(800, 32'h71C4_0001, 20, 20, 0, 0, 10, 50);
        measure_period(3, 20, "div3_after_traffic");
        test_end();
    endtask

    task automatic sr_clint_tickdiv_test();
        logic [63:0] t0;
        int unsigned n;
        test_begin("sr_clint_tickdiv_test");
        do_reset();
        wr(A_DIV, 32'd0);     measure_period(0, 30, "div0");
        wr(A_DIV, 32'd1);     measure_period(1, 30, "div1");
        wr(A_DIV, 32'd2);     measure_period(2, 30, "div2");
        wr(A_DIV, 32'd3);     measure_period(3, 30, "div3");
        wr(A_DIV, 32'd50);    measure_period(50, 8, "div50");
        wr(A_DIV, 32'd1000);  measure_period(1000, 4, "div1000");
        wr(A_DIV, 32'hFFFF);  measure_period(65535, 2, "div65535");
        wr(A_DIV, 32'hFFFF_0007); measure_period(7, 10, "div7_upper_bits_ignored");
        // lowering tickdiv below the running prescaler count ticks in the next cycle
        wr(A_DIV, 32'd1000);
        measure_period(1000, 1, "div1000b");            // now 0 cycles after a tick
        tick(500);
        t0 = mtime;
        wr(A_DIV, 32'd10);                              // count ~502 >= 10
        chk("lower:mtime_at_write_edge", t0, mtime);
        tick(1);
        chk("lower:mtime_tick_next_cycle", t0 + 64'd1, mtime);
        for (int i = 1; i <= 50; i++) begin tick(1); chk("lower:mtime_div10", t0 + 64'd1 + i / 10, mtime); end
        // raising tickdiv: the next tick comes within one new period, then exact
        wr(A_DIV, 32'd3);
        measure_period(3, 5, "div3b");
        wr(A_DIV, 32'd50);
        measure_period(50, 4, "raise_3_to_50");
        wr(A_DIV, 32'd200);
        measure_period(200, 3, "raise_50_to_200");
        wr(A_DIV, 32'd0);
        measure_period(0, 10, "200_to_0");
        // randomized on-the-fly divider changes: every tick is checked by the model,
        // the directed check is the bound "next tick within one new period"
        rng = 32'hD1F0_0001;
        for (int i = 0; i < 300; i++) begin
            int c;
            logic [63:0] prev;
            case (rndn(5))
                0: n = rndn(4);
                1: n = 2 + rndn(10);
                2: n = 10 + rndn(60);
                3: n = 50;
                default: n = 1 + rndn(150);
            endcase
            wr(A_DIV, n);
            prev = mtime;
            c = 0;
            while (mtime == prev && c <= n + 2) begin tick(1); c++; end
            chk("rand:tick_within_one_new_period", 1, (c <= ((n < 2) ? 1 : n)) ? 1 : 0);
            tick(rndn(2 * n + 3));
        end
        rand_ops(800, 32'hD1F0_0002, 5, 10, 10, 45, 5, 25);
        test_end();
    endtask

    task automatic sr_clint_carry_test();
        test_begin("sr_clint_carry_test");
        do_reset();
        wr(A_DIV, 32'h0);                               // tick every cycle
        wr(A_TIMH, 32'h5);
        wr(A_TIML, 32'hFFFF_FFFD);
        chk("carry:mtime_loaded", 64'h0000_0005_FFFF_FFFD, mtime);
        tick(1); chk("carry:mtime+1", 64'h0000_0005_FFFF_FFFE, mtime);
        tick(1); chk("carry:mtime+2", 64'h0000_0005_FFFF_FFFF, mtime);
        tick(1); chk("carry:mtime+3", 64'h0000_0006_0000_0000, mtime);
        tick(1); chk("carry:mtime+4", 64'h0000_0006_0000_0001, mtime);
        rd_exp(A_TIMH, 32'h6, "carry:MTIMEH");
        // carry through all of the high word
        wr(A_TIMH, 32'h7FFF_FFFF);
        wr(A_TIML, 32'hFFFF_FFFF);
        tick(1); chk("carry:bit63", 64'h8000_0000_0000_0000, mtime);
        wr(A_TIMH, 32'h00FF_FFFF);
        wr(A_TIML, 32'hFFFF_FFFF);
        tick(1); chk("carry:bit56", 64'h0100_0000_0000_0000, mtime);
        // wrap at 2^64
        wr(A_TIMH, 32'hFFFF_FFFF);
        wr(A_TIML, 32'hFFFF_FFFE);
        chk("wrap:mtime_loaded", 64'hFFFF_FFFF_FFFF_FFFE, mtime);
        tick(1); chk("wrap:all_ones", 64'hFFFF_FFFF_FFFF_FFFF, mtime);
        tick(1); chk("wrap:zero", 64'h0, mtime);
        tick(1); chk("wrap:one", 64'h1, mtime);
        // carry with a slower tick
        wr(A_DIV, 32'h3);
        wr(A_TIMH, 32'hABCD_0000);
        wr(A_TIML, 32'hFFFF_FFFF);
        measure_period(3, 3, "carry_div3");
        chk("carry_div3:high", 32'hABCD_0001, mtime[63:32]);
        chk("carry_div3:low_small", 1, (mtime[31:0] < 32'd8) ? 1 : 0);
        // randomized: loads next to the 32-bit and 64-bit boundaries (model-checked)
        rng = 32'hCA44_0001;
        for (int i = 0; i < 300; i++) begin
            wr(A_DIV, rndn(4));
            wr(A_TIMH, (rndn(3) == 0) ? 32'hFFFF_FFFF : rnd());
            wr(A_TIML, 32'hFFFF_FFF8 + rndn(8));
            tick(4 + rndn(40));
        end
        test_end();
    endtask

    // F4 ---------------------------------------------------------------
    task automatic sr_clint_mtime_write_test();
        logic [63:0] t0, e;
        logic [31:0] d;
        test_begin("sr_clint_mtime_write_test");
        do_reset();
        wr(A_DIV, 32'h0);                               // a tick on every cycle
        tick(3);
        // write the high half: setup edge still ticks, the write edge does not
        t0 = mtime;
        wr(A_TIMH, 32'hCAFE_0001);
        e = t0 + 64'd1; e[63:32] = 32'hCAFE_0001;
        chk("wrH:mtime_low_holds", e, mtime);
        tick(1); chk("wrH:mtime_resumes", e + 64'd1, mtime);
        // partial strobes: strobed bytes load, the rest (and the other half) hold
        t0 = mtime;
        wr(A_TIML, 32'hAABB_CCDD, 4'b0100);
        e = t0 + 64'd1; e[23:16] = 8'hBB;
        chk("wrL_strb0100", e, mtime);
        t0 = mtime;
        wr(A_TIMH, 32'h1122_3344, 4'b1001);
        e = t0 + 64'd1; e[63:56] = 8'h11; e[39:32] = 8'h44;
        chk("wrH_strb1001", e, mtime);
        t0 = mtime;
        wr(A_TIML, 32'h0000_1000);
        chk("wrL:mtime", {t0[63:32], 32'h0000_1000}, mtime);
        tick(1); chk("wrL:mtime_resumes", {t0[63:32], 32'h0000_1001}, mtime);
        // read-back through APB = port value of the access cycle (tickdiv 0: +1 per cycle)
        t0 = mtime;
        rd(A_TIML, d);
        chk("rdL_eq_port", t0[31:0] + 32'd1, d);
        // back-to-back writes of both halves: neither edge of the second... each write edge drops its tick
        t0 = mtime;
        wr(A_TIMH, 32'h0000_0002);
        wr(A_TIML, 32'h0000_0010);
        chk("wrHL_b2b", 64'h0000_0002_0000_0010, mtime);
        // a dropped tick is lost (not deferred) and the prescaler is not restarted
        wr(A_DIV, 32'h4);
        measure_period(4, 2, "div4");                   // now right after tick edge Et
        t0 = mtime;
        tick(2);                                        // Et+2
        wr(A_TIMH, t0[63:32]);                          // setup Et+3, write edge Et+4 = tick edge
        chk("drop:tick_lost", t0, mtime);
        tick(3);                                        // Et+7
        chk("drop:not_deferred", t0, mtime);
        tick(1);                                        // Et+8: next regular tick
        chk("drop:prescaler_free_running", t0 + 64'd1, mtime);
        wr(A_TIML, t0[31:0] + 32'd1);                   // write edge Et+10: not a tick edge
        tick(1); chk("nodrop:before_tick", t0 + 64'd1, mtime);
        tick(1); chk("nodrop:tick_at_Et+12", t0 + 64'd2, mtime);
        // randomized: writes at random phases of dividers 0..6, random strobes (model-checked;
        // the port is compared with the model every cycle, reads compare prdata with it)
        rng = 32'h3717_0001;
        for (int i = 0; i < 500; i++) begin
            if (rndn(10) == 0) wr(A_DIV, rndn(7));
            if (rnd()[0]) wr(A_TIML, rnd(), (rndn(3) == 0) ? (rnd()[3:0] | (4'h1 << rndn(4))) : 4'hF);
            else          wr(A_TIMH, rnd(), (rndn(3) == 0) ? (rnd()[3:0] | (4'h1 << rndn(4))) : 4'hF);
            if (rndn(3) == 0) begin rd(A_TIML, d); rd(A_TIMH, d); end
            tick(rndn(9));
        end
        rand_ops(800, 32'h3717_0002, 5, 5, 50, 10, 5, 25);
        // decisions.md: "A write with pstrb = 0 does not count as a write" - both edges tick
        do_reset();
        wr(A_DIV, 32'h0);
        tick(3);
        t0 = mtime;
        wr(A_TIML, 32'hFFFF_FFFF, 4'b0000);
        chk("wr_strb0:mtime_ticks", t0 + (P_STRB0_IS_WRITE ? 64'd1 : 64'd2), mtime);
        tick(4);
        t0 = mtime;
        wr(A_TIMH, 32'hFFFF_FFFF, 4'b0000);
        chk("wr_strb0H:mtime_ticks", t0 + (P_STRB0_IS_WRITE ? 64'd1 : 64'd2), mtime);
        do_reset();
        allow_tim_strb0 = 1'b1;
        rng = 32'h3717_0003;
        for (int i = 0; i < 200; i++) begin
            if (rndn(10) == 0) wr(A_DIV, rndn(4));
            wr(rnd()[0] ? A_TIML : A_TIMH, rnd(), rnd()[0] ? 4'h0 : rnd()[3:0]);
            tick(rndn(6));
        end
        allow_tim_strb0 = 1'b0;
        test_end();
    endtask

    // F5 ---------------------------------------------------------------
    task automatic sr_clint_mti_test();
        logic [63:0] t0;
        test_begin("sr_clint_mti_test");
        do_reset();
        chk("mti_reset", 0, irq_mti);
        wr(A_DIV, 32'h0);                               // tick every cycle
        wr(A_CMPH, 32'h0);                              // mtimecmp = 0x0_FFFFFFFF, mtime small
        tick(2);
        chk("mti_before", 0, irq_mti);
        t0 = mtime;                                     // state after edge E
        wr(A_CMPL, t0[31:0] + 32'd20);                  // write edge Ec = E+2, mtime = t0+2 after it
        chk("mti:mtime_at_wr", t0 + 64'd2, mtime);
        tick(17);
        chk("mti:one_before_match", 0, irq_mti);
        tick(1);                                        // after Ec+18: mtime == mtimecmp
        chk("mti:mtime_eq_cmp", t0 + 64'd20, mtime);
        chk("mti:low_in_match_cycle", 0, irq_mti);      // registered: one cycle after the compare
        tick(1);
        chk("mti:high_one_cycle_later", 1, irq_mti);
        tick(30);
        chk("mti:stays_high", 1, irq_mti);
        // mtimecmp = all ones still fires when mtime = all ones (one cycle, then the wrap clears it)
        do_reset();
        wr(A_DIV, 32'h0);
        wr(A_TIMH, 32'hFFFF_FFFF);
        wr(A_TIML, 32'hFFFF_FFFC);
        chk("ones:mtime", 64'hFFFF_FFFF_FFFF_FFFC, mtime);
        chk("ones:mti0", 0, irq_mti);
        tick(3);
        chk("ones:mtime_all_ones", 64'hFFFF_FFFF_FFFF_FFFF, mtime);
        chk("ones:mti_match_cycle", 0, irq_mti);
        tick(1);
        chk("ones:mtime_wrapped", 64'h0, mtime);
        chk("ones:mti_fires", 1, irq_mti);
        tick(1);
        chk("ones:mti_after_wrap", 0, irq_mti);
        tick(5);
        chk("ones:mti_stays_low", 0, irq_mti);
        // unsigned 64-bit compare (divider large: no tick within this block)
        do_reset();
        wr(A_DIV, 32'hFFFF);
        wr(A_CMPH, 32'h7FFF_FFFF);                      // cmp = 7FFFFFFF_FFFFFFFF
        wr(A_TIMH, 32'h8000_0000);                      // mtime = 80000000_00000000
        tick(2); chk("unsigned:msb", 1, irq_mti);
        wr(A_CMPH, 32'h8000_0000);                      // cmp = 80000000_FFFFFFFF
        tick(2); chk("unsigned:low_word_counts", 0, irq_mti);
        wr(A_TIML, 32'hFFFF_FFFF);                      // equal
        tick(2); chk("unsigned:equal", 1, irq_mti);
        wr(A_CMPH, 32'h8000_0001);                      // cmp high above
        tick(2); chk("unsigned:high_word_wins", 0, irq_mti);
        wr(A_TIMH, 32'h8000_0001);                      // equal again
        tick(2); chk("unsigned:equal2", 1, irq_mti);
        wr(A_TIML, 32'hFFFF_FFFE);                      // one below
        tick(2); chk("unsigned:one_below", 0, irq_mti);
        wr(A_CMPL, 32'h0); wr(A_CMPH, 32'h0);           // mtimecmp = 0: always
        tick(2); chk("cmp_zero", 1, irq_mti);
        wr(A_TIML, 32'h0); wr(A_TIMH, 32'h0);
        tick(2); chk("cmp_zero_mtime_zero", 1, irq_mti);
        // randomized: mtime runs into randomly placed compares
        rng = 32'h0371_0001;
        for (int i = 0; i < 300; i++) begin
            wr(A_DIV, rndn(4));
            wr(A_CMPH, 32'hFFFF_FFFF);
            wr(A_CMPL, mtime[31:0] + 32'd6 + rndn(40));
            wr(A_CMPH, mtime[63:32]);
            tick(rndn(70));
            if (rndn(4) == 0) wr(A_TIML, mtime[31:0] - rndn(30));
            tick(rndn(40));
        end
        rand_ops(1000, 32'h0371_0002, 5, 35, 25, 10, 0, 25);
        test_end();
    endtask

    task automatic sr_clint_mti_clear_test();
        logic [63:0] t0;
        test_begin("sr_clint_mti_clear_test");
        do_reset();
        wr(A_DIV, 32'h0);
        wr(A_CMPH, 32'h0);
        wr(A_CMPL, 32'h8);
        tick(12);
        chk("clr:mti_high", 1, irq_mti);
        // raise mtimecmp above mtime: falls one cycle after the write edge
        wr(A_CMPH, 32'h1);
        chk("clr:still_high_at_write_edge", 1, irq_mti);
        tick(1);
        chk("clr:low_one_cycle_later", 0, irq_mti);
        tick(10);
        chk("clr:stays_low", 0, irq_mti);
        // the usual 3-write sequence (high = all ones, low, high) re-arms without a glitch
        wr(A_CMPH, 32'h0);
        tick(2); chk("rearm:mti_high", 1, irq_mti);
        t0 = mtime;
        wr(A_CMPH, 32'hFFFF_FFFF);
        tick(1); chk("rearm:low_after_high_ones", 0, irq_mti);
        wr(A_CMPL, t0[31:0] + 32'd60);
        chk("rearm:low_after_low_write", 0, irq_mti);
        wr(A_CMPH, 32'h0);
        tick(2); chk("rearm:low_until_match", 0, irq_mti);
        tick(70); chk("rearm:fires_again", 1, irq_mti);
        // writing mtime back below mtimecmp also clears it
        wr(A_TIML, 32'h0);
        chk("mtime_back:still_high_at_write_edge", 1, irq_mti);
        tick(1); chk("mtime_back:low_one_cycle_later", 0, irq_mti);
        // randomized set / clear by moving mtimecmp around a running mtime
        rng = 32'hC1EA_0001;
        for (int i = 0; i < 400; i++) begin
            if (rndn(8) == 0) wr(A_DIV, rndn(5));
            case (rndn(4))
                0: wr(A_CMPL, mtime[31:0] + 32'd3 + rndn(20));
                1: wr(A_CMPL, mtime[31:0] - rndn(20));
                2: wr(A_CMPH, mtime[63:32] + rndn(2));
                default: wr(A_CMPL, mtime[31:0] + rndn(4), rnd()[3:0]);
            endcase
            tick(rndn(30));
        end
        rand_ops(800, 32'hC1EA_0002, 5, 45, 15, 10, 0, 25);
        test_end();
    endtask

    // long random sequence against the model -----------------------------
    task automatic sr_clint_random_test();
        test_begin("sr_clint_random_test");
        do_reset();
        rand_ops(3000, 32'h7A4D_0001, 10, 22, 22, 12, 6, 28);
        do_reset(2);
        rand_ops(3000, 32'h7A4D_0002, 8, 25, 30, 6, 3, 28);
        rand_ops(2000, 32'h7A4D_0003, 10, 10, 10, 30, 10, 30);
        test_end();
    endtask

    // ------------------------------------------------------------------ main
    initial begin
        $display("sr_clint_tb: start");
        tick(2);
        sr_clint_reg_reset_test();
        sr_clint_reg_access_test();
        sr_clint_unmapped_test();
        sr_clint_msip_test();
        sr_clint_tick_test();
        sr_clint_tickdiv_test();
        sr_clint_carry_test();
        sr_clint_mtime_write_test();
        sr_clint_mti_test();
        sr_clint_mti_clear_test();
        sr_clint_random_test();
        tick(4);
        $display("sr_clint_tb: cycles=%0d apb_reads=%0d apb_writes=%0d ticks=%0d dropped_ticks=%0d irq_mti_edges=%0d unaligned_accesses=%0d",
                 cycle, n_rd, n_wr, n_ticks, n_dropped, n_mti_edges, n_unal);
        if (nfail == 0)
            $display("PASS sr_clint_tb: %0d tests, %0d checks, %0d cycles", ntests, nchk, cycle);
        else
            $display("FAIL sr_clint_tb %0d summary exp=0 got=%0d (mismatches in %0d of %0d tests, %0d checks)",
                     cycle, nfail, nbad, ntests, nchk);
        $finish;
    end

endmodule
