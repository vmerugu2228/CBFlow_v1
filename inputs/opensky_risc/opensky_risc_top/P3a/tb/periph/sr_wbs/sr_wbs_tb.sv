// =============================================================================
// sr_wbs_tb.sv -- independent self-checking testbench for sr_wbs (SR-E1
// management slave: CTRL / STATUS / ITCM_ADDR / ITCM_DATA + ITCM loader port).
// Written from sr_wbs.spec.yaml, sr_wbs_regs.rdl, ctx.md, decisions.md and
// uarch.md section 9 only (the RTL was not read).
//
// Simulator: Verilator 5 --binary --timing --assert.  One file, no includes.
// Output: "FAIL <test> <time> <signal> exp=<> got=<>" per mismatch, one final
// line starting with PASS when everything passed.
//
// Timing convention: the clock period is 20 ns (posedge at 10 + 20k).  All
// stimulus is applied 1 ns after a posedge; DUT outputs are sampled at the
// negedge (mid-cycle), i.e. the value of the current cycle.
// =============================================================================
`timescale 1ns/1ps
module tb;
  // ---------------------------------------------------------------- clock / reset
  logic clk = 1'b0;
  logic rst = 1'b1;
  always #10 clk = ~clk;

  // ---------------------------------------------------------------- DUT signals
  logic        psel = 0, penable = 0, pwrite = 0;
  logic [2:0]  pprot = 0;
  logic [11:0] paddr = 0;
  logic [31:0] pwdata = 0;
  logic [3:0]  pstrb = 0;
  wire         pready, pslverr;
  wire  [31:0] prdata;
  wire         core_hold;
  logic        st_core_reset = 0, st_halted = 0, st_wdt = 0, st_wfi = 0;
  wire         ld_req, ld_we;
  wire  [10:0] ld_addr;
  wire  [31:0] ld_wdata;
  wire  [31:0] ld_rdata;

  sr_wbs dut (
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
    .core_hold     (core_hold),
    .st_core_reset (st_core_reset),
    .st_halted     (st_halted),
    .st_wdt        (st_wdt),
    .st_wfi        (st_wfi),
    .ld_req        (ld_req),
    .ld_we         (ld_we),
    .ld_addr       (ld_addr),
    .ld_wdata      (ld_wdata),
    .ld_rdata      (ld_rdata)
  );

  // ---------------------------------------------------------------- check helpers
  int    errs = 0;
  int    checks = 0;
  int    test_errs = 0;
  string cur_test = "init";

  task automatic report(string sig, string exp, string got);
    errs++;
    test_errs++;
    if (errs <= 200)
      $display("FAIL %s %0t %s exp=%s got=%s", cur_test, $time, sig, exp, got);
  endtask

  task automatic chk(string sig, logic [31:0] exp, logic [31:0] got);
    checks++;
    if (got !== exp) report(sig, $sformatf("0x%0h", exp), $sformatf("0x%0h", got));
  endtask

  // ---------------------------------------------------------------- ITCM memory model
  // A read ld_req at cycle n gives ld_rdata in cycle n+2 only (P3: the TCM read data is
  // registered next to the macros); every other cycle ld_rdata carries random junk so a
  // wrongly timed capture is detected.
  logic [31:0] itcm [0:2047];
  logic        rd_v1 = 0, rd_v = 0;
  logic [31:0] rd_q1 = 0, rd_q = 0;
  logic [31:0] junk = 32'hDEAD_BEEF;
  always @(posedge clk) begin
    rd_v1 <= 1'b0;
    rd_v  <= rd_v1;
    rd_q  <= rd_q1;
    junk  <= $urandom;
    if (ld_req && !rst) begin
      if (ld_we) itcm[ld_addr] <= ld_wdata;
      else begin
        rd_v1 <= 1'b1;
        rd_q1 <= itcm[ld_addr];
      end
    end
  end
  assign ld_rdata = rd_v ? rd_q : junk;

  // ---------------------------------------------------------------- loader port monitor
  typedef struct {
    bit        we;
    bit [10:0] addr;
    bit [31:0] wdata;
    int        acc;      // index of the APB access-phase cycle (1 = first)
    bit        rdy;      // pready in the ld_req cycle
    bit [11:0] pa;
    bit        sel;
  } ldrec_t;
  ldrec_t ldq[$];
  int     acc_cnt = 0;
  always @(negedge clk) begin
    if (psel && penable) acc_cnt = acc_cnt + 1;
    else acc_cnt = 0;
    if (!rst && ld_req === 1'b1)
      ldq.push_back('{ld_we, ld_addr, ld_wdata, acc_cnt, pready, paddr, psel});
    if (!rst && ld_req !== 1'b0 && ld_req !== 1'b1) report("ld_req", "0/1", "X");
  end

  // ---------------------------------------------------------------- reference model
  bit          m_hold = 0;
  bit [10:0]   m_addr = 0;
  logic [31:0] ref_mem [0:2047];

  // optional change of the st_* inputs at the first access-phase cycle of the
  // next APB transfer (to check that STATUS is live, not stored)
  bit       st_chg_pend = 0;
  bit [3:0] st_chg_val  = 0;

  // ---------------------------------------------------------------- APB4 master BFM
  // Called at posedge+1, returns at posedge+1 with the bus idle; a following call
  // in the same time step makes the transfers back-to-back.
  task automatic apb(input bit wr, input bit [11:0] a, input bit [31:0] wd, input bit [3:0] st,
                     output bit [31:0] rd, output int waits);
    psel    = 1'b1;
    penable = 1'b0;
    pwrite  = wr;
    paddr   = a;
    pwdata  = wr ? wd : $urandom;
    pstrb   = wr ? st : 4'b0000;
    pprot   = 3'($urandom);
    @(posedge clk); #1;
    penable = 1'b1;
    if (st_chg_pend) begin
      {st_wfi, st_wdt, st_halted, st_core_reset} = st_chg_val;
      st_chg_pend = 0;
    end
    waits = 0;
    forever begin
      @(negedge clk);
      if (pready === 1'b1) break;
      waits++;
      if (waits > 16) begin
        report("s_apb_pready", "1", "stuck 0");
        break;
      end
    end
    rd = prdata;
    checks++;
    if (pslverr !== 1'b0) report("s_apb_pslverr", "0", $sformatf("%b", pslverr));
    @(posedge clk); #1;
    psel    = 1'b0;
    penable = 1'b0;
    pwrite  = 1'b0;
    paddr   = 12'($urandom);
    pstrb   = 4'($urandom);
  endtask

  function automatic bit [31:0] bmask(bit [3:0] st);
    return {{8{st[3]}}, {8{st[2]}}, {8{st[1]}}, {8{st[0]}}};
  endfunction

  // One APB transfer checked against the model.
  bit [31:0] last_rd;
  task automatic op(input bit wr, input bit [11:0] a, input bit [31:0] wd, input bit [3:0] st = 4'hF);
    bit [31:0] exp_rd = 0;
    int        exp_wait = 0;
    bit        exp_ld = 0;
    bit [10:0] ld_a = m_addr;
    bit [31:0] rd;
    int        waits;
    bit [3:0]  st_now;
    bit [11:0] aw = {a[11:2], 2'b00};   // paddr[1:0] ignored (periph_conv Interface)
    // An ITCM_DATA write with pstrb = 0 is left untested: D6 (pstrb ignored, whole
    // word written) and the periph_conv rule (pstrb = 0: no side effect) disagree.
    if (wr && aw == 12'h00C && st == 4'b0000) st = 4'b0001;
    ldq.delete();
    case (aw)
      12'h000: if (wr) begin if (st[0]) m_hold = wd[0]; end
               else exp_rd = {31'b0, m_hold};
      12'h004: ;  // computed after the transfer (live inputs)
      12'h008: if (wr) begin
                 bit [31:0] cur = {19'b0, m_addr, 2'b00};
                 bit [31:0] nv  = (cur & ~bmask(st)) | (wd & bmask(st));
                 m_addr = nv[12:2];
               end else exp_rd = {19'b0, m_addr, 2'b00};
      12'h00C: if (m_hold) begin
                 exp_ld = 1;
                 if (wr) ref_mem[m_addr] = wd;
                 else begin exp_wait = 2; exp_rd = ref_mem[m_addr]; end   // P3: two wait states
                 m_addr = m_addr + 11'd1;
               end
      default: ;
    endcase
    apb(wr, a, wd, st, rd, waits);
    last_rd = rd;
    st_now = {st_wfi, st_wdt, st_halted, st_core_reset};
    if (aw == 12'h004 && !wr) exp_rd = {28'b0, st_now};
    if (!wr) chk($sformatf("prdata@0x%03h", a), exp_rd, rd);
    chk($sformatf("wait_states@0x%03h%s", a, wr ? "W" : "R"), exp_wait, waits);
    chk("ld_req_count", exp_ld, ldq.size());
    if (exp_ld && ldq.size() == 1) begin
      chk("ld_we", wr, ldq[0].we);
      chk("ld_addr", ld_a, ldq[0].addr);
      if (wr) chk("ld_wdata", wd, ldq[0].wdata);
      chk("ld_req_in_first_access_cycle", 1, ldq[0].acc);
      chk("pready_in_ld_req_cycle", wr ? 1 : 0, ldq[0].rdy);
    end
    chk("core_hold", m_hold, core_hold);
  endtask

  task automatic wr(input bit [11:0] a, input bit [31:0] d, input bit [3:0] st = 4'hF);
    op(1'b1, a, d, st);
  endtask
  task automatic rd(input bit [11:0] a);
    op(1'b0, a, 32'h0);
  endtask
  task automatic cyc(int n);
    repeat (n) @(posedge clk);
    #1;
  endtask

  task automatic begin_test(string name);
    cur_test  = name;
    test_errs = 0;
  endtask
  task automatic end_test();
    $display("[test] %-28s %s (%0d mismatches)", cur_test, test_errs == 0 ? "ok" : "BAD", test_errs);
  endtask

  task automatic do_reset();
    rst = 1'b1;
    cyc(3);
    rst = 1'b0;
    m_hold = 0;
    m_addr = 0;
    cyc(1);
  endtask

  localparam bit [11:0] A_CTRL = 12'h000, A_STATUS = 12'h004, A_ADDR = 12'h008, A_DATA = 12'h00C;

  // ---------------------------------------------------------------- timeout
  initial begin
    #5ms;
    $display("FAIL %s %0t timeout exp=finished got=running", cur_test, $time);
    $finish;
  end

  // ---------------------------------------------------------------- tests
  int seed_dummy;
  initial begin
    seed_dummy = $urandom(32'h5EED_0B51);
    for (int i = 0; i < 2048; i++) begin
      itcm[i]    = $urandom;
      ref_mem[i] = itcm[i];
    end

    // ---------------------------------------------------- reset values
    begin_test("sr_wbs_reg_reset_test");
    rst = 1'b1;
    cyc(2);
    chk("core_hold_in_reset", 0, core_hold);
    chk("ld_req_in_reset", 0, ld_req);
    cyc(2);
    rst = 1'b0;
    cyc(1);
    chk("core_hold_after_reset", 0, core_hold);
    chk("s_apb_pready_idle_no_hang", 0, pslverr);
    rd(A_CTRL);
    rd(A_STATUS);
    rd(A_ADDR);
    rd(A_DATA);      // hold = 0: reads 0, no ld_req, no wait
    rd(A_ADDR);      // still 0
    end_test();

    // ---------------------------------------------------- register access + pstrb
    begin_test("sr_wbs_reg_access_test");
    wr(A_CTRL, 32'hFFFF_FFFF);         rd(A_CTRL);   // only bit 0 is kept
    wr(A_CTRL, 32'h0000_0000);         rd(A_CTRL);
    wr(A_CTRL, 32'hFFFF_FFFF, 4'b1110); rd(A_CTRL);  // byte 0 not strobed: no change
    wr(A_CTRL, 32'h0000_0001, 4'b0001); rd(A_CTRL);
    wr(A_CTRL, 32'h0000_0000, 4'b0000); rd(A_CTRL);  // no strobe: no change (stays 1)
    wr(A_CTRL, 32'hFFFF_FFFE, 4'b1111); rd(A_CTRL);
    wr(A_ADDR, 32'hFFFF_FFFF);         rd(A_ADDR);   // 0x1FFC
    wr(A_ADDR, 32'h0000_0000);         rd(A_ADDR);
    wr(A_ADDR, 32'h1234_5678);         rd(A_ADDR);
    wr(A_ADDR, 32'hFFFF_FFFF, 4'b0001); rd(A_ADDR);  // only bits [7:2]
    wr(A_ADDR, 32'h0000_0000, 4'b0010); rd(A_ADDR);  // only bits [12:8]
    wr(A_ADDR, 32'hFFFF_FFFF, 4'b1100); rd(A_ADDR);  // no implemented bits strobed
    for (int i = 0; i < 40; i++) begin
      automatic bit [11:0] a = ($urandom_range(0, 1) == 0) ? A_CTRL : A_ADDR;
      wr(a, $urandom, 4'($urandom));
      rd(a);
    end
    // paddr[1:0] are ignored: an unaligned address reaches the aligned register
    for (int i = 0; i < 24; i++) begin
      automatic bit [11:0] a = (($urandom_range(0, 1) == 0) ? A_CTRL : A_ADDR) | 12'($urandom_range(1, 3));
      wr(a, $urandom, 4'($urandom));
      rd(a);
      rd(a & 12'hFFC);
      rd(A_STATUS | 12'($urandom_range(1, 3)));
    end
    wr(A_CTRL, 0);
    end_test();

    // ---------------------------------------------------- unmapped offsets
    begin_test("sr_wbs_unmapped_test");
    wr(A_CTRL, 1);
    wr(A_ADDR, 32'h0000_0400);
    begin
      automatic bit [11:0] offs[$] = '{12'h010, 12'h014, 12'h018, 12'h01C, 12'h020, 12'h02C, 12'h04C,
                             12'h080, 12'h08C, 12'h100, 12'h10C, 12'h400, 12'h80C, 12'hFF0, 12'hFFC};
      for (int r = 0; r < 20; r++) offs.push_back({$urandom_range(4, 1023), 2'b00});
      foreach (offs[i]) begin
        wr(offs[i], $urandom);
        rd(offs[i]);
      end
    end
    rd(A_CTRL);
    rd(A_ADDR);       // unchanged, no increment from aliased decodes
    wr(A_CTRL, 0);
    end_test();

    // ---------------------------------------------------- core hold
    begin_test("sr_wbs_hold_test");
    for (int i = 0; i < 12; i++) begin
      wr(A_CTRL, i[0] ? 32'h1 : 32'h0);
      chk("core_hold", i[0], core_hold);
      cyc($urandom_range(0, 3));
      chk("core_hold_steady", i[0], core_hold);
    end
    wr(A_CTRL, 1);
    wr(A_ADDR, 32'h0000_0ABC);
    rst = 1'b1;               // synchronous reset clears CTRL / ITCM_ADDR
    cyc(1);
    chk("core_hold_reset_sync", 0, core_hold);
    cyc(1);
    rst = 1'b0;
    m_hold = 0;
    m_addr = 0;
    cyc(1);
    rd(A_CTRL);
    rd(A_ADDR);
    end_test();

    // ---------------------------------------------------- live status
    begin_test("sr_wbs_status_test");
    for (int i = 0; i < 16; i++) begin
      {st_wfi, st_wdt, st_halted, st_core_reset} = 4'(i);
      cyc(1);
      rd(A_STATUS);
    end
    for (int i = 0; i < 30; i++) begin
      {st_wfi, st_wdt, st_halted, st_core_reset} = 4'($urandom);
      rd(A_STATUS);   // changed in the same cycle the setup phase starts
    end
    // live: inputs changed at the first access-phase cycle are returned
    for (int i = 0; i < 16; i++) begin
      st_chg_val  = 4'(i ^ 4'hA);
      st_chg_pend = 1;
      rd(A_STATUS);
    end
    // read-only: a write is ignored and touches nothing else
    {st_wfi, st_wdt, st_halted, st_core_reset} = 4'b0101;
    wr(A_STATUS, 32'hFFFF_FFFF);
    rd(A_STATUS);
    rd(A_CTRL);
    rd(A_ADDR);
    {st_wfi, st_wdt, st_halted, st_core_reset} = 4'b0000;
    cyc(1);
    rd(A_STATUS);   // not sticky
    end_test();

    // ---------------------------------------------------- ITCM write
    begin_test("sr_wbs_itcm_write_test");
    wr(A_CTRL, 1);
    wr(A_ADDR, 32'h0000_0100);
    wr(A_DATA, 32'hCAFE_0001);
    rd(A_ADDR);                                  // 0x104
    wr(A_DATA, 32'h1234_5678, 4'b0001);         // pstrb ignored: whole word
    wr(A_DATA, 32'h9ABC_DEF0, 4'b0110);
    wr(A_DATA, 32'h0F0F_0F0F, 4'b1000);
    rd(A_ADDR);
    cyc(1);
    for (int i = 64; i < 70; i++) chk($sformatf("itcm[%0d]", i), ref_mem[i], itcm[i]);
    end_test();

    // ---------------------------------------------------- ITCM bursts (back-to-back APB)
    begin_test("sr_wbs_itcm_burst_test");
    wr(A_ADDR, 32'h0000_0800);
    for (int i = 0; i < 64; i++) wr(A_DATA, $urandom);          // no idle cycles between
    rd(A_ADDR);
    wr(A_ADDR, 32'h0000_0800);
    for (int i = 0; i < 64; i++) rd(A_DATA);                    // back-to-back reads
    rd(A_ADDR);
    // interleaved read / write burst
    wr(A_ADDR, 32'h0000_1F00);
    for (int i = 0; i < 64; i++) op($urandom_range(0, 1), A_DATA, $urandom);
    rd(A_ADDR);
    end_test();

    // ---------------------------------------------------- ITCM read (two wait states, P3)
    begin_test("sr_wbs_itcm_read_test");
    for (int i = 0; i < 16; i++) begin
      automatic bit [10:0] w = 11'($urandom);
      itcm[w]    = $urandom;           // back-door load of the memory model
      ref_mem[w] = itcm[w];
      wr(A_ADDR, {19'b0, w, 2'b00});
      cyc($urandom_range(0, 2));
      rd(A_DATA);
      rd(A_ADDR);
    end
    end_test();

    // ---------------------------------------------------- ITCM write then read back
    begin_test("sr_wbs_itcm_readback_test");
    begin
      bit [10:0] ws[$];
      bit [31:0] ds[$];
      for (int i = 0; i < 24; i++) begin
        automatic bit [10:0] w = 11'($urandom);
        ws.push_back(w);
        wr(A_ADDR, {19'b0, w, 2'b00});
        wr(A_DATA, $urandom, 4'($urandom));
      end
      foreach (ws[i]) begin
        wr(A_ADDR, {19'b0, ws[i], 2'b00});
        rd(A_DATA);
      end
    end
    end_test();

    // ---------------------------------------------------- auto-increment
    begin_test("sr_wbs_addr_incr_test");
    wr(A_ADDR, 32'h0000_0000);
    for (int i = 0; i < 40; i++) begin
      op($urandom_range(0, 1), A_DATA, $urandom, 4'($urandom));
      rd(A_ADDR);
    end
    wr(A_ADDR, 32'h0000_0FFF);        // bits [1:0] dropped
    rd(A_ADDR);
    rd(A_DATA);
    rd(A_ADDR);
    end_test();

    // ---------------------------------------------------- wrap 0x1FFC -> 0
    begin_test("sr_wbs_addr_wrap_test");
    wr(A_ADDR, 32'h0000_1FF8);
    wr(A_DATA, 32'h1111_1111);
    wr(A_DATA, 32'h2222_2222);
    rd(A_ADDR);                         // 0x0000
    wr(A_DATA, 32'h3333_3333);          // word 0
    wr(A_ADDR, 32'h0000_1FFC);
    rd(A_DATA);                         // reads word 2047, wraps
    rd(A_ADDR);
    rd(A_DATA);                         // word 0
    wr(A_ADDR, 32'h0000_1FF8);
    for (int i = 0; i < 6; i++) rd(A_DATA);
    rd(A_ADDR);
    end_test();

    // ---------------------------------------------------- locked with hold = 0
    begin_test("sr_wbs_itcm_locked_test");
    wr(A_ADDR, 32'h0000_0200);
    wr(A_CTRL, 0);
    rd(A_ADDR);
    for (int i = 0; i < 8; i++) begin
      wr(A_DATA, $urandom, 4'($urandom));  // ignored
      rd(A_DATA);                          // 0, no wait, no ld_req
    end
    rd(A_ADDR);                            // unchanged
    wr(A_ADDR, 32'h0000_0300);             // ITCM_ADDR writable with hold = 0
    rd(A_ADDR);
    cyc(1);
    for (int i = 0; i < 2048; i++) if (itcm[i] !== ref_mem[i]) chk($sformatf("itcm[%0d]", i), ref_mem[i], itcm[i]);
    checks++;
    wr(A_CTRL, 1);
    wr(A_ADDR, 32'h0000_0200);
    for (int i = 0; i < 4; i++) rd(A_DATA); // contents untouched by the locked writes
    end_test();

    // ---------------------------------------------------- random traffic vs model
    begin_test("sr_wbs_random_test");
    for (int i = 0; i < 3000; i++) begin
      automatic int        k = $urandom_range(0, 99);
      bit [11:0] a;
      bit        w;
      if (k < 8)       a = A_CTRL;
      else if (k < 18) a = A_STATUS;
      else if (k < 30) a = A_ADDR;
      else if (k < 92) a = A_DATA;
      else             a = {$urandom_range(4, 1023), 2'b00};
      if ($urandom_range(0, 7) == 0) a[1:0] = 2'($urandom);
      w = $urandom_range(0, 1);
      if (a[11:2] == A_CTRL[11:2] && w) begin
        // keep hold mostly 1 so loader traffic dominates
        op(1'b1, a, {$urandom, ($urandom_range(0, 9) != 0)}, 4'($urandom) | 4'b0001 & {3'b111, $urandom_range(0, 7) != 0});
      end else if (a[11:2] == A_ADDR[11:2] && w) begin
        automatic bit [31:0] d = $urandom;
        if ($urandom_range(0, 3) == 0) d[12:2] = 11'h7F0 + 11'($urandom_range(0, 15));
        op(1'b1, a, d, 4'($urandom));
      end else begin
        if (a[11:2] == A_STATUS[11:2]) {st_wfi, st_wdt, st_halted, st_core_reset} = 4'($urandom);
        op(w, a, $urandom, 4'($urandom));
      end
      if ($urandom_range(0, 3) == 0) cyc($urandom_range(1, 3));
    end
    cyc(1);
    for (int i = 0; i < 2048; i++) if (itcm[i] !== ref_mem[i]) chk($sformatf("itcm[%0d]", i), ref_mem[i], itcm[i]);
    checks++;
    end_test();

    cyc(4);
    if (errs == 0)
      $display("PASS sr_wbs_tb: 13 tests, %0d checks, 0 mismatches", checks);
    else
      $display("sr_wbs_tb: %0d mismatches in %0d checks", errs, checks);
    $finish;
  end
endmodule
