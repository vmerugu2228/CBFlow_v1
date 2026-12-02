// =============================================================================
// sr_wdt_tb — independent self-checking testbench of sr_wdt (written from the
// specification only: sr_wdt.spec.yaml, sr_wdt_regs.rdl, decisions.md).
//
//   - APB4 master BFM (setup + access phase, honours pready, pstrb, random pprot)
//   - cycle-accurate reference model (lock, COUNT, expiry / window violation,
//     16-cycle wdt_rst pulse, STATUS[0] on por, irq), stepped once per clock
//   - always-on scoreboard: wdt_rst / irq / pslverr every cycle, every APB read
//   - two reset harness modes:
//       standalone : rst driven by the testbench (always high with por)
//       feedback   : rst = por | rst_ff, rst_ff <= por | wdt_rst (the system:
//                    rst = por | wdt_rst registered by one flop)
//   - one named test per spec feature test name: directed checks derived by
//     hand from the spec (edge numbers), plus randomized sections
//
// Convention: an APB write takes effect at the rising edge "W" ending the access
// cycle with pready = 1; a kick completing at edge K acts in the cycle before K,
// i.e. with the COUNT value after edge K-1. A read returns the state of its
// access cycle. Reads overlapping a reset are not checked (not specified).
// =============================================================================
`timescale 1ns/1ps
module tb;
  localparam int unsigned TIMEOUT_CYCLES = 1000000;
  localparam logic [11:0] A_CTRL = 12'h000, A_LOAD = 12'h004, A_WIN = 12'h008, A_CNT = 12'h00C,
                          A_KEY = 12'h010, A_STAT = 12'h014;
  localparam logic [31:0] UNLOCK = 32'h5AFE_C0DE, KICK = 32'hFEED_D060;

  logic        clk = 1'b0;
  logic        rst_tb = 1'b1, por = 1'b1, fb_mode = 1'b0, rst_ff = 1'b0;
  wire         rst = rst_tb | por | (fb_mode & rst_ff);
  logic        psel = 1'b0, penable = 1'b0, pwrite = 1'b0;
  logic [2:0]  pprot = '0;
  logic [11:0] paddr = '0;
  logic [31:0] pwdata = '0;
  logic [3:0]  pstrb = '0;
  logic        pready, pslverr;
  logic [31:0] prdata;
  logic        irq, wdt_rst;

  sr_wdt dut (
    .clk(clk), .rst(rst), .por(por),
    .s_apb_psel(psel), .s_apb_penable(penable), .s_apb_pwrite(pwrite), .s_apb_pprot(pprot),
    .s_apb_paddr(paddr), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
    .s_apb_pready(pready), .s_apb_prdata(prdata), .s_apb_pslverr(pslverr),
    .irq(irq), .wdt_rst(wdt_rst));

  always #10 clk = ~clk;
  always @(posedge clk) rst_ff <= por | wdt_rst;

  string       cur_test = "init";
  int unsigned errors = 0, checks = 0, n_tests = 0, t_err0 = 0, t_chk0 = 0;
  int          pcyc = 0;
  int          last_wr_edge = 0;
  int unsigned n_expiries = 0, n_violations = 0;
  always @(posedge clk) pcyc <= pcyc + 1;

  function automatic void chk(input string sig, input logic [31:0] exp, input logic [31:0] got);
    checks++;
    if (exp !== got) begin
      errors++;
      if (errors - t_err0 <= 6) $display("FAIL %s %0t %s exp=%08h got=%08h", cur_test, $time, sig, exp, got);
    end
  endfunction
  task automatic test_begin(input string name);
    cur_test = name; t_err0 = errors; t_chk0 = checks; n_tests++;
  endtask
  task automatic test_end();
    $display("TEST %-34s checks=%0d mismatches=%0d", cur_test, checks - t_chk0, errors - t_err0);
  endtask

  int unsigned sd_a = 32'h00D06DAD;
  function automatic int unsigned rnd();
    sd_a ^= sd_a << 13; sd_a ^= sd_a >> 17; sd_a ^= sd_a << 5; return sd_a;
  endfunction

  // --------------------------------------------------------- reference model
  logic [2:0]  m_ctrl = 0;          // [0] enable, [1] window_en, [2] irq_en
  logic [31:0] m_load = 0, m_win = 0, m_cnt = 0;
  logic        m_unl = 0, m_stat = 0;
  bit          m_stat_x = 0;        // STATUS unknown: a W1C write completed while rst was high
  int unsigned n_stat_resync = 0;
  int          m_rem = 0;           // remaining wdt_rst cycles

  function automatic logic m_irq();
    return m_ctrl[0] && m_ctrl[2] && (m_cnt < (m_load >> 1));
  endfunction
  function automatic logic [31:0] m_read(input logic [11:0] a);
    if (a[11:5] != 0) return 32'h0;
    case (a[4:0])
      5'h00: return {29'h0, m_ctrl};
      5'h04: return m_load;
      5'h08: return m_win;
      5'h0C: return m_cnt;
      5'h14: return {31'h0, m_stat};
      default: return 32'h0;
    endcase
  endfunction
  function automatic logic [31:0] merge(input logic [31:0] old, input logic [31:0] wd, input logic [3:0] s);
    logic [31:0] v = old;
    for (int k = 0; k < 4; k++) if (s[k]) v[8*k +: 8] = wd[8*k +: 8];
    return v;
  endfunction

  bit          mon_en = 1'b1;
  bit          trace_on;
  longint      trace_t0 = 0, trace_t1 = 0;
  initial begin
    trace_on = $value$plusargs("trace_t0=%d", trace_t0);
    if (!$value$plusargs("trace_t1=%d", trace_t1)) trace_t1 = trace_t0 + 2000000;
  end
  int unsigned acc_cyc = 0;
  bit          xfer_rst = 1'b0;

  always @(negedge clk) begin : scoreboard
    logic wr_done, kick, unlock, ev, viol;
    logic [4:0] off;
    if (psel && !penable) xfer_rst = rst; else if (psel) xfer_rst = xfer_rst | rst;
    if (mon_en) begin
      chk("wdt_rst", {31'h0, m_rem > 0}, {31'h0, wdt_rst});
      chk("irq", {31'h0, m_irq()}, {31'h0, irq});
      chk("s_apb_pslverr", 32'h0, {31'h0, pslverr});
      if (psel && penable) begin
        acc_cyc++;
        if (pready) begin
          if (!pwrite && !xfer_rst && m_stat_x && paddr[11:2] == A_STAT[11:2]) begin
            m_stat = prdata[0]; m_stat_x = 0; n_stat_resync++;      // adopt, then keep checking
            chk("s_apb_prdata@014(resync,upper)", 32'h0, prdata & 32'hFFFFFFFE);
          end else if (!pwrite && !xfer_rst) chk($sformatf("s_apb_prdata@%03h", paddr), m_read({paddr[11:2], 2'b00}), prdata);
          if (!xfer_rst && (paddr[11:5] != 0 || paddr[4:2] > 3'h5)) chk("unmapped_pready_cycle", 32'd1, acc_cyc);
        end else if (acc_cyc > 8 && !xfer_rst) chk("s_apb_pready(wait>8)", 32'd1, 32'd0);
      end
      if (!(psel && penable) || pready) acc_cyc = 0;
    end
    if (trace_on && $time >= trace_t0 && $time <= trace_t1)
      $display("trc t=%0t rst=%b por=%b fb=%b psel=%b pen=%b prdy=%b pw=%b a=%03h wd=%08h st=%b rd=%08h | m: ctrl=%0d cnt=%0d load=%0d win=%0d unl=%b stat=%b rem=%0d | wdt_rst=%b",
               $time, rst, por, fb_mode, psel, penable, pready, pwrite, paddr, pwdata, pstrb, prdata,
               m_ctrl, m_cnt, m_load, m_win, m_unl, m_stat, m_rem, wdt_rst);
    // ---- next state
    wr_done = psel && penable && pready && pwrite && (paddr[11:5] == 0) && !rst;
    off     = {paddr[4:2], 2'b00};
    kick    = wr_done && off == 5'h10 && pstrb == 4'hF && pwdata == KICK && m_ctrl[0];
    unlock  = wr_done && off == 5'h10 && pstrb == 4'hF && pwdata == UNLOCK;
    viol    = !rst && m_ctrl[0] && kick && m_ctrl[1] && (m_cnt > m_win);
    ev      = !rst && m_ctrl[0] && ((m_cnt == 0) || viol);
    if (ev) begin n_expiries++; if (viol && m_cnt != 0) n_violations++; end
    // pulse + STATUS (por domain)
    if (por) begin m_rem = 0; m_stat = 1'b0; m_stat_x = 1'b0; end
    else begin
      m_rem = ev ? 16 : (m_rem > 0 ? m_rem - 1 : 0);
      if (ev) begin m_stat = 1'b1; m_stat_x = 1'b0; end
      else if (wr_done && off == 5'h14 && pstrb[0] && pwdata[0]) begin m_stat = 1'b0; m_stat_x = 1'b0; end
      // not specified: an APB STATUS clear completing while rst is high (cannot
      // happen in the system, the bus is in reset too) -> STATUS unknown until read
      if (rst && psel && penable && pready && pwrite && paddr[11:2] == A_STAT[11:2] && pstrb[0] && pwdata[0])
        m_stat_x = 1'b1;
    end
    // rst domain
    if (rst) begin
      m_ctrl = 0; m_load = 0; m_win = 0; m_cnt = 0; m_unl = 0;
    end else begin
      logic [31:0] cnt_n;
      if (!m_ctrl[0]) cnt_n = m_load;
      else if (ev || kick) cnt_n = m_load;
      else cnt_n = m_cnt - 1;
      if (unlock) m_unl = 1'b1;
      if (wr_done && m_unl) begin
        if (off == 5'h00 && pstrb[0]) begin m_ctrl = pwdata[2:0]; m_unl = 1'b0; end
        if (off == 5'h04 && pstrb != 0) begin m_load = merge(m_load, pwdata, pstrb); m_unl = 1'b0; end
        if (off == 5'h08 && pstrb != 0) begin m_win = merge(m_win, pwdata, pstrb); m_unl = 1'b0; end
      end
      m_cnt = cnt_n;
    end
  end

  // edge recorders (edge number after which the output changed)
  int   wr_rise[$], wr_fall[$], irq_rise[$], irq_fall[$];
  logic wr_q = 0, irq_q = 0;
  int unsigned wr_high_cycles = 0;
  always @(negedge clk) begin
    if (wdt_rst && !wr_q) wr_rise.push_back(pcyc);
    if (!wdt_rst && wr_q) wr_fall.push_back(pcyc);
    if (irq && !irq_q) irq_rise.push_back(pcyc);
    if (!irq && irq_q) irq_fall.push_back(pcyc);
    if (wdt_rst) wr_high_cycles++;
    wr_q = wdt_rst; irq_q = irq;
  end
  task automatic clear_edges();
    wr_rise.delete(); wr_fall.delete(); irq_rise.delete(); irq_fall.delete(); wr_high_cycles = 0;
  endtask
  function automatic int q0(ref int q[$], input int i);
    return (q.size() > i) ? q[i] : -1;
  endfunction

  // ------------------------------------------------------------------- BFM
  task automatic tick(input int unsigned n = 1);
    repeat (n) @(posedge clk);
    #1;
  endtask
  task automatic tick_until(input int edge_no);
    while (pcyc < edge_no) begin @(posedge clk); #1; end
  endtask
  task automatic apb_xfer(input bit wr, input logic [11:0] addr, input logic [31:0] wdata,
                          input logic [3:0] strb, output logic [31:0] rdata);
    int unsigned waits = 0;
    psel = 1'b1; penable = 1'b0; pwrite = wr; pprot = rnd() % 8;
    // paddr[1:0] are ignored by the block (periph_conv.md): randomize them on 1/4 of the transfers
    paddr = (rnd()[1:0] == 0) ? {addr[11:2], 2'(rnd())} : addr;
    pwdata = wr ? wdata : rnd();
    pstrb  = wr ? strb : 4'b0000;
    @(posedge clk); #1;
    penable = 1'b1;
    forever begin
      @(negedge clk);
      if (pready) break;
      if (!rst) waits++;
      if (waits > 16) begin chk("s_apb_pready(timeout)", 32'd1, 32'd0); break; end
    end
    rdata = prdata;
    chk("s_apb_pslverr(xfer)", 32'h0, {31'h0, pslverr});
    @(posedge clk); #1;
    if (wr) last_wr_edge = pcyc;
    psel = 1'b0; penable = 1'b0; pwrite = 1'b0; pstrb = 4'b0;
  endtask
  task automatic wr(input logic [11:0] addr, input logic [31:0] data);
    logic [31:0] dummy; apb_xfer(1'b1, addr, data, 4'b1111, dummy);
  endtask
  task automatic wrs(input logic [11:0] addr, input logic [31:0] data, input logic [3:0] strb);
    logic [31:0] dummy; apb_xfer(1'b1, addr, data, strb, dummy);
  endtask
  task automatic rd(input logic [11:0] addr, output logic [31:0] data);
    apb_xfer(1'b0, addr, 32'h0, 4'b0, data);
  endtask
  task automatic rd_chk(input string name, input logic [11:0] addr, input logic [31:0] exp);
    logic [31:0] d; rd(addr, d); chk(name, exp, d);
  endtask
  task automatic uwr(input logic [11:0] addr, input logic [31:0] data);   // unlocked write
    wr(A_KEY, UNLOCK); wr(addr, data);
  endtask
  task automatic kick_wd();
    wr(A_KEY, KICK);
  endtask
  task automatic do_rst(input int unsigned n = 2);        // rst only
    rst_tb = 1'b1; tick(n); rst_tb = 1'b0;
  endtask
  task automatic do_por(input int unsigned n = 2);        // por together with rst
    por = 1'b1; rst_tb = 1'b1; tick(n); por = 1'b0; rst_tb = 1'b0;
  endtask
  task automatic wait_no_rst();
    while (rst || (fb_mode && wdt_rst)) tick(1);
  endtask
  // cleanly stop: disable and give the pulse time to end
  task automatic quiesce();
    wait_no_rst();
    uwr(A_CTRL, 32'h0);
    while (wdt_rst || rst) tick(1);
    tick(2);
  endtask

  logic [31:0] d;

  // F1 ----------------------------------------------------------------------
  task automatic sr_wdt_reg_reset_test();
    test_begin("sr_wdt_reg_reset_test");
    do_por(3);
    chk("wdt_rst_after_por", 32'h0, {31'h0, wdt_rst});
    chk("irq_after_por", 32'h0, {31'h0, irq});
    for (int a = 0; a <= 12'h014; a += 4) rd_chk($sformatf("reg%02h_por", a), a[11:0], 32'h0);
    tick(20);
    chk("wdt_rst_idle", 32'h0, {31'h0, wdt_rst});
    // make STATUS[0] = 1 and program everything, then rst alone
    uwr(A_LOAD, 32'd3); uwr(A_WIN, 32'h77); uwr(A_CTRL, 32'h1);
    tick(25);
    rd_chk("STATUS_set_by_expiry", A_STAT, 32'h1);
    uwr(A_CTRL, 32'h6);                     // disable, keep window / irq bits
    while (wdt_rst) tick(1);
    tick(2);
    do_rst(3);
    rd_chk("CTRL_rst",   A_CTRL, 32'h0);
    rd_chk("LOAD_rst",   A_LOAD, 32'h0);
    rd_chk("WINDOW_rst", A_WIN,  32'h0);
    rd_chk("COUNT_rst",  A_CNT,  32'h0);
    rd_chk("KEY_rst",    A_KEY,  32'h0);
    rd_chk("STATUS_kept_through_rst", A_STAT, 32'h1);
    do_por(2);
    rd_chk("STATUS_por", A_STAT, 32'h0);
    for (int a = 0; a <= 12'h014; a += 4) rd_chk($sformatf("reg%02h_por2", a), a[11:0], 32'h0);
    test_end();
  endtask

  task automatic sr_wdt_reg_access_test();
    logic [31:0] pat, exp;
    test_begin("sr_wdt_reg_access_test");
    do_por(2);
    // LOAD / WINDOW: unlocked walking ones and patterns
    for (int i = 0; i < 2; i++) begin
      logic [11:0] a;
      a = (i == 0) ? A_LOAD : A_WIN;
      uwr(a, 32'hFFFFFFFF); rd_chk($sformatf("r%02h_ones", a), a, 32'hFFFFFFFF);
      uwr(a, 32'h0);        rd_chk($sformatf("r%02h_zeros", a), a, 32'h0);
      for (int b = 0; b < 32; b++) begin
        uwr(a, 32'h1 << b); rd_chk($sformatf("r%02h_walk%0d", a, b), a, 32'h1 << b);
      end
      uwr(a, 32'h0);
      exp = 0;
      for (int s = 1; s < 16; s++) begin
        pat = rnd();
        wr(A_KEY, UNLOCK); wrs(a, pat, s[3:0]);
        for (int k = 0; k < 4; k++) if (s[k]) exp[8*k +: 8] = pat[8*k +: 8];
        rd_chk($sformatf("r%02h_strb%0h", a, s), a, exp);
      end
    end
    // CTRL: window / irq bits, reserved bits read 0 (enable checked in other tests)
    uwr(A_CTRL, 32'hFFFFFFF8); rd_chk("CTRL_reserved", A_CTRL, 32'h0);
    uwr(A_CTRL, 32'h2);        rd_chk("CTRL_window", A_CTRL, 32'h2);
    uwr(A_CTRL, 32'h4);        rd_chk("CTRL_irq", A_CTRL, 32'h4);
    uwr(A_CTRL, 32'h0);
    // COUNT is read-only (follows LOAD while disabled); KEY reads 0
    uwr(A_LOAD, 32'h1234);
    wr(A_CNT, 32'hFFFFFFFF);  rd_chk("COUNT_readonly", A_CNT, 32'h1234);
    wr(A_KEY, UNLOCK);        rd_chk("KEY_reads_0", A_KEY, 32'h0);
    wr(A_CNT, 32'h0);         rd_chk("COUNT_readonly2", A_CNT, 32'h1234);
    wr(A_LOAD, 32'h99);       // the unlock above was not used by the COUNT write
    rd_chk("COUNT_write_does_not_use_unlock", A_LOAD, 32'h99);
    // STATUS reserved bits
    wr(A_STAT, 32'hFFFFFFFE); rd_chk("STATUS_reserved", A_STAT, 32'h0);
    // unmapped offsets read 0, ignore writes (also the unlock key there)
    uwr(A_WIN, 32'h55);
    for (int a = 12'h018; a <= 12'hFFC; a += 4) begin
      if (a < 12'h100 || (a % 12'h0D4) == 0 || a >= 12'hFC0) begin
        wr(a[11:0], (a[2]) ? UNLOCK : 32'hFFFFFFFF);
        rd_chk($sformatf("unmapped_%03h", a), a[11:0], 32'h0);
      end
    end
    for (int k = 5; k < 12; k++)
      for (int o = 0; o < 32; o += 4) begin
        wr((12'h1 << k) | o[11:0], 32'hFFFFFFFF);
        rd_chk($sformatf("alias_%03h", (12'h1 << k) | o), (12'h1 << k) | o[11:0], 32'h0);
      end
    rd_chk("LOAD_after_unmapped", A_LOAD, 32'h99);
    rd_chk("WINDOW_after_unmapped", A_WIN, 32'h55);
    rd_chk("CTRL_after_unmapped", A_CTRL, 32'h0);
    rd_chk("STATUS_after_unmapped", A_STAT, 32'h0);
    // random register traffic, watchdog disabled (model-checked reads)
    for (int n = 0; n < 1500; n++) begin
      int unsigned r = rnd();
      logic [11:0] a;
      a = (r[7:4] < 13) ? {7'h0, 5'((r[11:8] % 8) * 4)} : {r[23:14], 2'b00};
      if (r[2:1] == 0) wr(A_KEY, UNLOCK);
      if (r[0]) begin
        logic [31:0] v;
        v = rnd();
        if (a == A_CTRL) v[0] = 1'b0;
        if (a == A_KEY && r[3]) v = KICK;
        wrs(a, v, (r[13:12] == 0) ? rnd()[3:0] : 4'hF);
      end else rd(a, d);
    end
    do_por(2);
    test_end();
  endtask

  // F2 ----------------------------------------------------------------------
  task automatic sr_wdt_lock_test();
    test_begin("sr_wdt_lock_test");
    do_por(2);
    // locked after reset: writes ignored
    wr(A_CTRL, 32'h7); wr(A_LOAD, 32'h1234); wr(A_WIN, 32'h55);
    rd_chk("CTRL_locked", A_CTRL, 32'h0);
    rd_chk("LOAD_locked", A_LOAD, 32'h0);
    rd_chk("WINDOW_locked", A_WIN, 32'h0);
    chk("wdt_rst_locked", 32'h0, {31'h0, wdt_rst});
    // unlock stays pending across reads, KEY writes (bad values, partial), STATUS,
    // unmapped writes, kicks (disabled and enabled)
    wr(A_KEY, UNLOCK);
    rd(A_CTRL, d); rd(A_LOAD, d); rd(A_CNT, d); rd(A_STAT, d); rd(12'h100, d);
    wr(A_KEY, 32'h12345678); wrs(A_KEY, UNLOCK, 4'b0111); wr(A_KEY, KICK);
    wr(A_STAT, 32'h1); wr(12'h018, 32'hFFFFFFFF); wr(12'h800, UNLOCK); wr(A_CNT, 32'h5);
    wr(A_LOAD, 32'd1000);
    rd_chk("LOAD_after_pending_unlock", A_LOAD, 32'd1000);
    wr(A_LOAD, 32'd2000);
    rd_chk("LOAD_relocked", A_LOAD, 32'd1000);
    uwr(A_CTRL, 32'h1);
    rd_chk("CTRL_enabled", A_CTRL, 32'h1);
    // kicks while enabled keep the unlock pending
    wr(A_KEY, UNLOCK);
    kick_wd(); kick_wd();
    wr(A_WIN, 32'd77);
    rd_chk("WINDOW_after_kicks", A_WIN, 32'd77);
    wr(A_WIN, 32'd88);
    rd_chk("WINDOW_relocked", A_WIN, 32'd77);
    // rst relocks
    wr(A_KEY, UNLOCK);
    do_rst(2);
    wr(A_LOAD, 32'd5);
    rd_chk("LOAD_locked_after_rst", A_LOAD, 32'd0);
    // two unlocks in a row are still one write
    wr(A_KEY, UNLOCK); wr(A_KEY, UNLOCK);
    wr(A_LOAD, 32'd6); wr(A_LOAD, 32'd7);
    rd_chk("LOAD_double_unlock", A_LOAD, 32'd6);
    do_por(2);
    test_end();
  endtask

  task automatic sr_wdt_unlock_single_write_test();
    logic [11:0] regs [3];
    test_begin("sr_wdt_unlock_single_write_test");
    regs = '{A_CTRL, A_LOAD, A_WIN};
    do_por(2);
    // the unlock is used by a write to one register: the next write to any of them is ignored
    for (int i = 0; i < 3; i++)
      for (int j = 0; j < 3; j++) begin
        logic [31:0] vi, vj;
        do_rst(2);
        vi = (i == 0) ? 32'h6 : 32'h100 + i;
        vj = (j == 0) ? 32'h2 : 32'h200 + j;
        wr(A_KEY, UNLOCK);
        wr(regs[i], vi);
        wr(regs[j], vj);
        rd_chk($sformatf("first_%02h", regs[i]), regs[i], vi);
        if (j != i) rd_chk($sformatf("second_%02h_ignored", regs[j]), regs[j], 32'h0);
        else        rd_chk($sformatf("second_%02h_same_ignored", regs[j]), regs[j], vi);
      end
    // a write with no strobe on implemented bits does not use the unlock
    do_rst(2);
    wr(A_KEY, UNLOCK);
    wrs(A_CTRL, 32'hFFFFFFFF, 4'b1110);
    wrs(A_LOAD, 32'hFFFFFFFF, 4'b0000);
    rd_chk("CTRL_nostrobe", A_CTRL, 32'h0);
    rd_chk("LOAD_nostrobe", A_LOAD, 32'h0);
    wrs(A_LOAD, 32'hAABBCCDD, 4'b0100);     // partial strobe: accepted, relocks
    rd_chk("LOAD_partial", A_LOAD, 32'h00BB0000);
    wr(A_LOAD, 32'h1);
    rd_chk("LOAD_partial_relocked", A_LOAD, 32'h00BB0000);
    wr(A_KEY, UNLOCK);
    wrs(A_CTRL, 32'h00000004, 4'b0001);
    rd_chk("CTRL_strobe0", A_CTRL, 32'h4);
    wrs(A_CTRL, 32'h00000002, 4'b0001);
    rd_chk("CTRL_strobe0_relocked", A_CTRL, 32'h4);
    // random sequences of unlock / register writes / other accesses (model)
    for (int n = 0; n < 2000; n++) begin
      int unsigned r = rnd();
      logic [31:0] v;
      v = rnd();
      case (r[3:0])
        0, 1, 2: wr(A_KEY, UNLOCK);
        3: wr(A_CTRL, v & 32'hFFFFFFFE);
        4: wrs(A_LOAD, v, (r[5:4] == 0) ? r[9:6] : 4'hF);
        5: wrs(A_WIN, v, (r[5:4] == 0) ? r[9:6] : 4'hF);
        6: wrs(A_CTRL, v & 32'hFFFFFFFE, r[9:6]);
        7: wr(A_KEY, v);
        8: wrs(A_KEY, UNLOCK, r[9:6]);
        9: wr(A_STAT, v);
        10: wr({r[23:16], 4'h0} | 12'h018, v);
        default: rd({7'h0, 5'((r[6:4] % 6) * 4)}, d);
      endcase
      if (r[31:24] == 0) do_rst(1);
    end
    do_por(2);
    test_end();
  endtask

  task automatic sr_wdt_bad_key_test();
    logic [31:0] bad;
    test_begin("sr_wdt_bad_key_test");
    do_por(2);
    // single bit flips of the unlock key
    for (int b = 0; b < 32; b++) begin
      wr(A_KEY, UNLOCK ^ (32'h1 << b));
      wr(A_LOAD, 32'h100 + b);
      rd_chk($sformatf("LOAD_bitflip%0d", b), A_LOAD, 32'h0);
    end
    // every partial strobe pattern of the right key
    for (int s = 0; s < 15; s++) begin
      wrs(A_KEY, UNLOCK, s[3:0]);
      wr(A_LOAD, 32'h200 + s);
      rd_chk($sformatf("LOAD_partial_key%0h", s), A_LOAD, 32'h0);
    end
    // the kick key and random values do not unlock
    wr(A_KEY, KICK); wr(A_WIN, 32'h1);
    rd_chk("WINDOW_kick_key", A_WIN, 32'h0);
    for (int n = 0; n < 300; n++) begin
      bad = rnd();
      if (bad == UNLOCK) bad = 0;
      wr(A_KEY, bad); wr(A_LOAD, bad | 1);
      rd_chk("LOAD_random_key", A_LOAD, 32'h0);
    end
    // the unlock key written elsewhere does not unlock
    wr(A_STAT, UNLOCK); wr(A_CNT, UNLOCK); wr(A_CTRL, UNLOCK); wr(12'h018, UNLOCK); wr(12'h030, UNLOCK);
    wr(A_LOAD, 32'h5);
    rd_chk("LOAD_key_elsewhere", A_LOAD, 32'h0);
    // after an unlock a bad key does not relock (decisions.md)
    wr(A_KEY, UNLOCK);
    wr(A_KEY, 32'hDEADBEEF);
    wrs(A_KEY, 32'h5AFEC0DE, 4'b0011);
    wr(A_LOAD, 32'h77);
    rd_chk("LOAD_bad_key_after_unlock", A_LOAD, 32'h77);
    do_por(2);
    test_end();
  endtask

  // F3 ----------------------------------------------------------------------
  task automatic sr_wdt_count_test();
    int E;
    test_begin("sr_wdt_count_test");
    do_por(2);
    // disabled: COUNT follows LOAD one cycle later
    wr(A_KEY, UNLOCK);
    wr(A_LOAD, 32'd500);                    // LOAD = 500 after W, COUNT = 500 after W+1
    rd_chk("COUNT_follows_LOAD", A_CNT, 32'd500);   // state after W+1
    uwr(A_LOAD, 32'hFFFFFFF0);
    rd_chk("COUNT_follows_LOAD_big", A_CNT, 32'hFFFFFFF0);
    uwr(A_LOAD, 32'd300);
    tick(10);
    rd_chk("COUNT_disabled_holds", A_CNT, 32'd300);
    // enabled: decrements by 1 per cycle: COUNT after E+k = 300 - k
    uwr(A_CTRL, 32'h1);
    E = last_wr_edge;
    for (int n = 0; n < 40; n++) begin
      rd(A_CNT, d);
      chk("COUNT_decrement", 300 - (pcyc - 1 - E), d);
      if (n % 7 == 0) tick(n % 5);
    end
    // disable (unlocked): COUNT goes back to LOAD
    uwr(A_CTRL, 32'h0);
    rd_chk("COUNT_back_to_LOAD", A_CNT, 32'd300);
    // a large LOAD counts for a long time without expiry
    uwr(A_LOAD, 32'hFFFFFFFF);
    clear_edges();
    uwr(A_CTRL, 32'h1);
    E = last_wr_edge;
    tick(5000);
    rd(A_CNT, d);
    chk("COUNT_large", 32'hFFFFFFFF - (pcyc - 1 - E), d);
    chk("no_expiry_large", 0, wr_rise.size());
    quiesce();
    // small LOAD values: expiry exactly LOAD + 1 cycles after the enable
    for (int L = 0; L < 6; L++) begin
      do_rst(2);
      uwr(A_LOAD, L);
      tick(2);
      clear_edges();
      uwr(A_CTRL, 32'h1);
      E = last_wr_edge;                     // expiry cycle [E+L, E+L+1): wdt_rst after E+L+1
      tick_until(E + L + 3);
      chk($sformatf("expiry_edge_load%0d", L), E + L + 1, q0(wr_rise, 0));
      quiesce();
    end
    do_por(2);
    test_end();
  endtask

  task automatic sr_wdt_kick_test();
    int E, K;
    test_begin("sr_wdt_kick_test");
    do_por(2);
    uwr(A_LOAD, 32'd100);
    tick(2);
    // kick while disabled: no effect (stays disabled, COUNT = LOAD)
    kick_wd();
    rd_chk("CTRL_kick_disabled", A_CTRL, 32'h0);
    rd_chk("COUNT_kick_disabled", A_CNT, 32'd100);
    uwr(A_CTRL, 32'h1);
    E = last_wr_edge;
    tick(30);
    kick_wd();                              // COUNT = 100 after K, 99 after K+1
    rd_chk("COUNT_after_kick", A_CNT, 32'd99);
    // kicked in time (every 40..95 cycles) for a long time: never expires
    clear_edges();
    for (int n = 0; n < 150; n++) begin
      tick(38 + rnd() % 56);
      kick_wd();
    end
    chk("kicked_never_expires", 0, wr_rise.size());
    rd_chk("STATUS_kicked", A_STAT, 32'h0);
    // late kick: completes at the edge where COUNT was 1 the cycle before -> OK
    kick_wd();
    K = last_wr_edge;                       // COUNT 100 after K; COUNT 1 after K+99
    tick_until(K + 98);
    kick_wd();                              // completes at K+100: acts with COUNT 1
    chk("late_kick_edge", K + 100, last_wr_edge);
    tick(3);
    chk("late_kick_no_expiry", 0, wr_rise.size());
    // kick in the expiry cycle (COUNT 0): expiry wins
    K = last_wr_edge;                       // the late kick reloaded COUNT at K
    tick_until(K + 99);
    kick_wd();                              // completes at K+101: acts with COUNT 0
    chk("expiry_kick_edge", K + 101, last_wr_edge);
    tick(2);
    chk("expiry_wins_over_kick", K + 101, q0(wr_rise, 0));   // event cycle [K+100, K+101)
    rd_chk("STATUS_expiry_wins", A_STAT, 32'h1);
    quiesce();
    wr(A_STAT, 32'h1);
    // LOAD written while enabled: COUNT continues, the new LOAD from the next kick on
    uwr(A_LOAD, 32'd1000);
    uwr(A_CTRL, 32'h1);
    E = last_wr_edge;
    tick(10);
    uwr(A_LOAD, 32'd50);
    rd(A_CNT, d);
    chk("COUNT_old_load_continues", 1000 - (pcyc - 1 - E), d);
    kick_wd();
    rd_chk("COUNT_new_load_after_kick", A_CNT, 32'd49);
    // random kick timing around the limit, model-checked
    clear_edges();
    for (int n = 0; n < 300; n++) begin
      tick(rnd() % 52);
      if (rnd()[0]) kick_wd(); else rd(A_CNT, d);
    end
    quiesce();
    do_por(2);
    test_end();
  endtask

  // F4 ----------------------------------------------------------------------
  task automatic sr_wdt_expiry_test();
    int E;
    test_begin("sr_wdt_expiry_test");
    do_por(2);
    // LOAD = 20, no rst applied: expiries every 21 cycles, COUNT reloads
    uwr(A_LOAD, 32'd20);
    tick(2);
    clear_edges();
    uwr(A_CTRL, 32'h1);
    E = last_wr_edge;                       // expiry cycles [E+20+21m, ...): rise at E+21
    tick_until(E + 21);
    rd_chk("COUNT_reloaded_at_expiry", A_CNT, 32'd19);   // 20 after E+21, 19 after E+22
    rd_chk("STATUS_expiry", A_STAT, 32'h1);
    rd_chk("CTRL_still_enabled", A_CTRL, 32'h1);
    tick_until(E + 21 + 17 + 1);
    chk("first_pulse_rise", E + 21, q0(wr_rise, 0));
    chk("first_pulse_fall", E + 37, q0(wr_fall, 0));
    tick_until(E + 42 + 17 + 1);
    chk("second_pulse_rise", E + 42, q0(wr_rise, 1));
    chk("second_pulse_fall", E + 58, q0(wr_fall, 1));
    quiesce();
    // LOAD = 0: enabling expires at once and every cycle (pulse held high)
    do_rst(2);
    wr(A_STAT, 32'h1);
    clear_edges();
    uwr(A_CTRL, 32'h1);
    E = last_wr_edge;
    tick(30);
    chk("load0_rise", E + 1, q0(wr_rise, 0));
    chk("load0_held", 0, wr_fall.size());
    rd_chk("load0_status", A_STAT, 32'h1);
    uwr(A_CTRL, 32'h0);
    E = last_wr_edge;                       // last expiry cycle [E-1, E) -> fall at E+16
    tick(20);
    chk("load0_fall_after_disable", E + 16, q0(wr_fall, 0));
    // window violation and expiry are counted in random runs with feedback reset
    do_por(2);
    fb_mode = 1'b1;
    for (int n = 0; n < 40; n++) begin
      wait_no_rst();
      uwr(A_LOAD, rnd() % 60);
      uwr(A_WIN, rnd() % 60);
      uwr(A_CTRL, {29'h0, rnd()[2:1], 1'b1});
      repeat (20) begin
        int unsigned r = rnd();
        if (rst) begin tick(1); continue; end
        case (r[1:0])
          0: kick_wd();
          1: rd(A_CNT, d);
          2: rd(A_STAT, d);
          default: tick(r[5:2]);
        endcase
      end
    end
    wait_no_rst(); tick(20);
    fb_mode = 1'b0;
    do_por(2);
    test_end();
  endtask

  task automatic sr_wdt_rst_pulse_test();
    int E, F, L, last_ev;
    test_begin("sr_wdt_rst_pulse_test");
    do_por(2);
    // standalone: exact 16 high cycles, then rst asserted during the pulse does
    // not shorten it
    for (int hold = 0; hold < 4; hold++) begin
      do_rst(2);
      uwr(A_LOAD, 32'd10);
      tick(2);
      clear_edges();
      uwr(A_CTRL, 32'h1);
      E = last_wr_edge;                     // expiry cycle [E+10, E+11): high E+11 .. E+27
      if (hold == 0) begin
        tick_until(E + 12);
        uwr(A_CTRL, 32'h0);                 // stop further expiries
      end else begin
        tick_until(E + 11 + hold);
        rst_tb = 1'b1;                      // system reset for 3..20 cycles during the pulse
        tick(hold * 6 - 3);
        rst_tb = 1'b0;
      end
      tick_until(E + 40);
      chk($sformatf("pulse_rise_h%0d", hold), E + 11, q0(wr_rise, 0));
      chk($sformatf("pulse_fall_h%0d", hold), E + 27, q0(wr_fall, 0));
      chk($sformatf("pulse_cycles_h%0d", hold), 16, wr_high_cycles);
      rd_chk($sformatf("pulse_status_h%0d", hold), A_STAT, 32'h1);
      wr(A_STAT, 32'h1);
    end
    // a new expiry during the pulse restarts the 16 cycles (LOAD 5: every 6 cycles)
    do_rst(2);
    uwr(A_LOAD, 32'd5);
    tick(2);
    clear_edges();
    uwr(A_CTRL, 32'h1);
    E = last_wr_edge;                       // expiry cycles start at edges E+5+6m
    tick(60);
    uwr(A_CTRL, 32'h0);
    F = last_wr_edge;                       // enable 0 after F: last expiry cycle edge e with e+1 <= F
    last_ev = E + 5;
    while (last_ev + 6 + 1 <= F) last_ev += 6;
    tick(25);
    chk("restart_rise", E + 6, q0(wr_rise, 0));
    chk("restart_one_pulse", 1, wr_rise.size());
    chk("restart_fall", last_ev + 17, q0(wr_fall, 0));
    // feedback reset: the expiry resets the block (CTRL / LOAD cleared) while the
    // pulse completes; STATUS kept
    for (L = 0; L < 40; L += 13) begin
      fb_mode = 1'b1;
      do_por(2);
      uwr(A_LOAD, L);
      uwr(A_WIN, 32'd3);
      tick(2);
      clear_edges();
      uwr(A_CTRL, 32'h7);
      E = last_wr_edge;                     // expiry cycle [E+L, E+L+1): wdt_rst E+L+1..E+L+17,
      tick_until(E + L + 30);               // rst from E+L+2 to E+L+18
      chk($sformatf("fb_rise_L%0d", L), E + L + 1, q0(wr_rise, 0));
      // LOAD 0: COUNT reloads to 0 and the block is still enabled in the cycle before
      // rst arrives -> a second expiry restarts the pulse (17 cycles in total)
      chk($sformatf("fb_fall_L%0d", L), E + L + 17 + (L == 0), q0(wr_fall, 0));
      chk($sformatf("fb_cycles_L%0d", L), 16 + (L == 0), wr_high_cycles);
      chk($sformatf("fb_one_pulse_L%0d", L), 1, wr_rise.size());
      rd_chk($sformatf("fb_ctrl_cleared_L%0d", L), A_CTRL, 32'h0);
      rd_chk($sformatf("fb_load_cleared_L%0d", L), A_LOAD, 32'h0);
      rd_chk($sformatf("fb_win_cleared_L%0d", L), A_WIN, 32'h0);
      rd_chk($sformatf("fb_status_kept_L%0d", L), A_STAT, 32'h1);
      wr(A_LOAD, 32'd9);
      rd_chk($sformatf("fb_relocked_L%0d", L), A_LOAD, 32'h0);
      fb_mode = 1'b0;
    end
    do_por(2);
    test_end();
  endtask

  // F5 ----------------------------------------------------------------------
  task automatic expire_once(input int load);   // standalone: one expiry, then stop
    uwr(A_LOAD, load);
    tick(2);
    uwr(A_CTRL, 32'h1);
    tick(load + 2);
    uwr(A_CTRL, 32'h0);
    while (wdt_rst) tick(1);
    tick(1);
  endtask

  task automatic sr_wdt_status_sticky_test();
    test_begin("sr_wdt_status_sticky_test");
    do_por(2);
    expire_once(4);
    rd_chk("STATUS_set", A_STAT, 32'h1);
    for (int n = 0; n < 5; n++) begin
      do_rst(1 + n);
      rd_chk($sformatf("STATUS_kept_rst%0d", n), A_STAT, 32'h1);
      tick(n);
    end
    // through the feedback reset caused by the watchdog itself, several times
    fb_mode = 1'b1;
    for (int n = 0; n < 4; n++) begin
      uwr(A_LOAD, 3 + n); uwr(A_CTRL, 32'h1);
      tick(n + 6);
      wait_no_rst(); tick(2);
      rd_chk($sformatf("STATUS_kept_fb%0d", n), A_STAT, 32'h1);
      rd_chk($sformatf("CTRL_cleared_fb%0d", n), A_CTRL, 32'h0);
    end
    fb_mode = 1'b0;
    // not set without an expiry
    do_por(2);
    uwr(A_LOAD, 32'd50); uwr(A_CTRL, 32'h1);
    repeat (20) begin tick(20); kick_wd(); end
    rd_chk("STATUS_not_set_kicked", A_STAT, 32'h0);
    do_rst(2);
    rd_chk("STATUS_not_set_by_rst", A_STAT, 32'h0);
    do_por(2);
    test_end();
  endtask

  task automatic sr_wdt_status_w1c_test();
    int E;
    test_begin("sr_wdt_status_w1c_test");
    do_por(2);
    expire_once(4);
    wr(A_STAT, 32'h0);                       rd_chk("STATUS_w0", A_STAT, 32'h1);
    wr(A_STAT, 32'hFFFFFFFE);                rd_chk("STATUS_w_upper", A_STAT, 32'h1);
    wrs(A_STAT, 32'hFFFFFFFF, 4'b1110);      rd_chk("STATUS_nostrobe0", A_STAT, 32'h1);
    wrs(A_STAT, 32'h00000001, 4'b0001);      rd_chk("STATUS_w1c", A_STAT, 32'h0);
    wr(A_STAT, 32'h1);                       rd_chk("STATUS_w1_no_set", A_STAT, 32'h0);
    // set wins: clearing write completing at the edge ending the expiry cycle
    for (int dd = -2; dd <= 2; dd++) begin
      do_rst(2);
      expire_once(3);                        // STATUS = 1
      uwr(A_LOAD, 32'd10);
      tick(2);
      uwr(A_CTRL, 32'h1);
      E = last_wr_edge;                      // expiry cycle [E+10, E+11), set at E+11
      tick_until(E + 9 + dd);
      wr(A_STAT, 32'h1);                     // completes at E+11+dd
      chk("w1c_sweep_edge", E + 11 + dd, last_wr_edge);
      rd_chk($sformatf("STATUS_setwins_%0d", dd), A_STAT, (dd == -1 || dd == 0) ? 32'h1 : 32'h0);   // dd -2: read before the set
      uwr(A_CTRL, 32'h0);
      while (wdt_rst) tick(1);
    end
    // random W1C traffic with expiries
    do_rst(2);
    uwr(A_LOAD, 32'd7); uwr(A_CTRL, 32'h1);
    for (int n = 0; n < 600; n++) begin
      int unsigned r = rnd();
      if (r[1:0] == 0) rd(A_STAT, d);
      else if (r[1:0] == 1) kick_wd();
      else wrs(A_STAT, rnd(), (r[4:2] == 0) ? rnd()[3:0] : 4'hF);
      if (r[7:5] == 0) tick(r[11:8]);
    end
    quiesce();
    do_por(2);
    test_end();
  endtask

  task automatic sr_wdt_por_test();
    int E;
    test_begin("sr_wdt_por_test");
    do_por(2);
    expire_once(4);
    rd_chk("STATUS_before_por", A_STAT, 32'h1);
    do_por(1);
    rd_chk("STATUS_after_por", A_STAT, 32'h0);
    // por clears the pulse mid-way (and wins over a STATUS write / everything)
    for (int k = 1; k < 16; k += 5) begin
      do_rst(1);
      uwr(A_LOAD, 32'd6);
      tick(2);
      clear_edges();
      uwr(A_CTRL, 32'h1);
      E = last_wr_edge;                      // pulse E+7 .. E+23
      tick_until(E + 7 + k);
      por = 1'b1; rst_tb = 1'b1;
      tick(1);                               // por at edge E+8+k
      por = 1'b0; rst_tb = 1'b0;
      tick(3);
      chk($sformatf("por_cuts_pulse_k%0d", k), E + 8 + k, q0(wr_fall, 0));
      rd_chk($sformatf("por_status_k%0d", k), A_STAT, 32'h0);
      rd_chk($sformatf("por_ctrl_k%0d", k), A_CTRL, 32'h0);
    end
    // por in feedback mode: system reset follows, no pulse
    fb_mode = 1'b1;
    do_por(3);
    tick(5);
    chk("fb_por_no_pulse", 32'h0, {31'h0, wdt_rst});
    fb_mode = 1'b0;
    do_por(2);
    test_end();
  endtask

  // F6 ----------------------------------------------------------------------
  task automatic sr_wdt_window_test();
    int E, K;
    test_begin("sr_wdt_window_test");
    // kick boundary sweep: LOAD 100, WINDOW 60; a kick completing at edge K acts with
    // COUNT = 100 - (K - 1 - E). Legal iff COUNT <= 60.
    for (int c = 57; c <= 63; c++) begin
      do_por(2);
      uwr(A_LOAD, 32'd100); uwr(A_WIN, 32'd60);
      tick(2);
      clear_edges();
      uwr(A_CTRL, 32'h3);
      E = last_wr_edge;
      K = E + 100 - c + 1;
      tick_until(K - 2);
      kick_wd();
      chk("window_kick_edge", K, last_wr_edge);
      tick(2);
      if (c > 60) begin
        chk($sformatf("window_violation_c%0d", c), K, q0(wr_rise, 0));   // event cycle [K-1, K)
        rd_chk($sformatf("window_violation_status_c%0d", c), A_STAT, 32'h1);
      end else begin
        chk($sformatf("window_legal_c%0d", c), 0, wr_rise.size());
        rd_chk($sformatf("window_legal_status_c%0d", c), A_STAT, 32'h0);
      end
      // COUNT reloaded either way
      rd(A_CNT, d);
      chk($sformatf("window_reload_c%0d", c), 100 - (pcyc - 1 - K), d);
    end
    // window_en = 0: WINDOW ignored (WINDOW 0, early kicks fine)
    do_por(2);
    uwr(A_LOAD, 32'd100); uwr(A_WIN, 32'd0);
    uwr(A_CTRL, 32'h1);
    clear_edges();
    repeat (20) begin tick(5); kick_wd(); end
    chk("window_disabled_no_violation", 0, wr_rise.size());
    // WINDOW >= LOAD: every kick legal
    uwr(A_WIN, 32'd100); uwr(A_CTRL, 32'h3);
    repeat (20) begin tick(1); kick_wd(); end
    chk("window_ge_load_legal", 0, wr_rise.size());
    // WINDOW changed while enabled takes effect at once
    uwr(A_WIN, 32'd10);
    kick_wd();                              // COUNT ~100 > 10: violation
    tick(2);
    chk("window_change_violation", 1, wr_rise.size());
    rd_chk("window_change_status", A_STAT, 32'h1);
    // violation in feedback mode: resets the block
    fb_mode = 1'b1;
    do_por(2);
    uwr(A_LOAD, 32'd200); uwr(A_WIN, 32'd5); uwr(A_CTRL, 32'h3);
    clear_edges();
    kick_wd();
    tick(25);
    chk("fb_violation_pulse", 16, wr_high_cycles);
    rd_chk("fb_violation_ctrl", A_CTRL, 32'h0);
    rd_chk("fb_violation_status", A_STAT, 32'h1);
    fb_mode = 1'b0;
    // random window runs (standalone, model)
    do_por(2);
    for (int n = 0; n < 60; n++) begin
      wait_no_rst();
      uwr(A_LOAD, 20 + rnd() % 40); uwr(A_WIN, rnd() % 50); uwr(A_CTRL, 32'h3);
      repeat (8) begin
        tick(rnd() % 30);
        if (!rst) kick_wd();
      end
      quiesce();
      if (rnd()[0]) wr(A_STAT, 32'h1);
    end
    do_por(2);
    test_end();
  endtask

  // F7 ----------------------------------------------------------------------
  task automatic sr_wdt_irq_test();
    int E, L;
    test_begin("sr_wdt_irq_test");
    // irq rises when COUNT < LOAD/2: COUNT after E+k = L-k, first k with L-k < L/2
    for (int i = 0; i < 6; i++) begin
      int h, kr;
      L = (i == 0) ? 10 : (i == 1) ? 11 : (i == 2) ? 40 : (i == 3) ? 41 : (i == 4) ? 64 : 65;
      do_por(2);
      uwr(A_LOAD, L);
      tick(2);
      clear_edges();
      uwr(A_CTRL, 32'h5);
      E = last_wr_edge;
      h = L / 2;
      kr = L - h + 1;
      tick_until(E + kr + 1);
      chk($sformatf("irq_rise_L%0d", L), E + kr, q0(irq_rise, 0));
      // falls at the kick
      kick_wd();
      tick(1);
      chk($sformatf("irq_fall_kick_L%0d", L), last_wr_edge, q0(irq_fall, 0));
      // falls at the expiry reload: rises again, then the expiry reload drops it
      tick_until(last_wr_edge + L + 2);
      chk($sformatf("irq_fall_expiry_L%0d", L), q0(wr_rise, 0), q0(irq_fall, 1));
      quiesce();
    end
    // LOAD 0 / 1 never interrupt
    for (L = 0; L < 2; L++) begin
      do_por(2);
      uwr(A_LOAD, L);
      clear_edges();
      uwr(A_CTRL, 32'h5);
      tick(10);
      chk($sformatf("irq_never_L%0d", L), 0, irq_rise.size());
      quiesce();
    end
    // masked by irq_en, and by enable
    do_por(2);
    uwr(A_LOAD, 32'd100);
    uwr(A_CTRL, 32'h1);
    tick(70);
    chk("irq_masked", 32'h0, {31'h0, irq});
    uwr(A_CTRL, 32'h5);
    chk("irq_unmasked", 32'h1, {31'h0, irq});
    uwr(A_CTRL, 32'h4);                     // disable: irq drops
    chk("irq_disabled", 32'h0, {31'h0, irq});
    // LOAD change while enabled acts on the compare at once
    uwr(A_LOAD, 32'd100);
    uwr(A_CTRL, 32'h5);
    tick(20);                               // COUNT ~ 76: not < 50
    chk("irq_before_load_change", 32'h0, {31'h0, irq});
    uwr(A_LOAD, 32'd1000);                  // 1000/2 = 500 > COUNT: irq at once
    chk("irq_load_change", 32'h1, {31'h0, irq});
    uwr(A_LOAD, 32'd2);                     // 1 > COUNT? no: irq drops
    chk("irq_load_change_back", 32'h0, {31'h0, irq});
    quiesce();
    // random (standalone, model)
    for (int n = 0; n < 50; n++) begin
      uwr(A_LOAD, rnd() % 64); uwr(A_CTRL, {29'h0, rnd()[0], 2'b01});
      repeat (10) begin
        int unsigned r = rnd();
        case (r[1:0])
          0: kick_wd();
          1: uwr(A_LOAD, rnd() % 64);
          2: uwr(A_CTRL, {29'h0, r[4:3], 1'b1});
          default: tick(r[7:2]);
        endcase
      end
      quiesce();
    end
    do_por(2);
    test_end();
  endtask

  // F8 ----------------------------------------------------------------------
  task automatic sr_wdt_disable_test();
    int E;
    test_begin("sr_wdt_disable_test");
    do_por(2);
    uwr(A_LOAD, 32'd60);
    uwr(A_CTRL, 32'h1);
    E = last_wr_edge;
    clear_edges();
    // locked writes cannot disable
    wr(A_CTRL, 32'h0);
    wrs(A_CTRL, 32'h0, 4'b0001);
    rd_chk("CTRL_locked_disable", A_CTRL, 32'h1);
    // a bad key then a write cannot disable
    wr(A_KEY, UNLOCK ^ 32'h100); wr(A_CTRL, 32'h0);
    rd_chk("CTRL_badkey_disable", A_CTRL, 32'h1);
    // a write with no strobe on CTRL[2:0] cannot disable and keeps the unlock
    wr(A_KEY, UNLOCK); wrs(A_CTRL, 32'h0, 4'b1110);
    rd_chk("CTRL_nostrobe_disable", A_CTRL, 32'h1);
    wr(A_KEY, KICK);
    wr(A_CTRL, 32'h0);                      // the pending unlock from above
    rd_chk("CTRL_unlocked_disable", A_CTRL, 32'h0);
    tick(100);
    chk("disabled_no_expiry", 0, wr_rise.size());
    // the unlock was used by another register: CTRL still locked
    uwr(A_CTRL, 32'h1);
    wr(A_KEY, UNLOCK); wr(A_WIN, 32'd5); wr(A_CTRL, 32'h0);
    rd_chk("CTRL_unlock_used", A_CTRL, 32'h1);
    // locked: keeps running into expiry
    tick(70);
    chk("locked_runs_into_expiry", 1, wr_rise.size() >= 1);
    // rst disables
    do_rst(2);
    rd_chk("CTRL_rst_disables", A_CTRL, 32'h0);
    while (wdt_rst) tick(1);
    // random attempts to disable (model)
    uwr(A_LOAD, 32'd200); uwr(A_CTRL, 32'h1);
    for (int n = 0; n < 500; n++) begin
      int unsigned r = rnd();
      case (r[2:0])
        0: wr(A_KEY, (r[3]) ? UNLOCK : rnd());
        1, 2: wrs(A_CTRL, rnd() & 32'hFFFFFFF6, (r[5:4] == 0) ? r[9:6] : 4'hF);
        3: kick_wd();
        4: rd(A_CTRL, d);
        5: if (r[10]) uwr(A_CTRL, 32'h1);
        default: tick(r[8:4]);
      endcase
    end
    quiesce();
    do_por(2);
    test_end();
  endtask

  // everything at once, both reset modes, por / rst
  task automatic sr_wdt_random_all();
    test_begin("sr_wdt_random_traffic");
    for (int phase = 0; phase < 2; phase++) begin
      fb_mode = phase[0];
      do_por(2);
      for (int n = 0; n < 4000; n++) begin
        int unsigned r = rnd();
        logic [31:0] v;
        if (rst) begin tick(1); continue; end
        v = rnd();
        case (r[3:0])
          0, 1: wr(A_KEY, UNLOCK);
          2: wr(A_KEY, KICK);
          3: wrs(A_KEY, (r[4]) ? KICK : v, (r[6:5] == 0) ? r[10:7] : 4'hF);
          4: wrs(A_CTRL, v, (r[6:5] == 0) ? r[10:7] : 4'hF);
          5: wrs(A_LOAD, (r[11]) ? v % 80 : v % 400, (r[6:5] == 0) ? r[10:7] : 4'hF);
          6: wrs(A_WIN, v % 100, (r[6:5] == 0) ? r[10:7] : 4'hF);
          7: wrs(A_STAT, v, (r[6:5] == 0) ? r[10:7] : 4'hF);
          8: wr({r[22:16], 5'h0} | {7'h0, 5'(24 + 4 * r[12])}, v);
          9: tick(r[9:4]);
          default: rd({7'h0, 5'((r[6:4] % 6) * 4)}, d);
        endcase
        if (!fb_mode && r[31:22] == 0) do_rst(1 + r[21:20]);
        if (r[31:20] == 1) do_por(1);
      end
      wait_no_rst(); tick(20);
    end
    fb_mode = 1'b0;
    do_por(2);
    test_end();
  endtask

  // -------------------------------------------------------------------- main
  initial begin
    void'($urandom(32'd20261129));
    por = 1'b1; rst_tb = 1'b1;
    tick(3);
    por = 1'b0; rst_tb = 1'b0;
    sr_wdt_reg_reset_test();
    sr_wdt_reg_access_test();
    sr_wdt_lock_test();
    sr_wdt_unlock_single_write_test();
    sr_wdt_bad_key_test();
    sr_wdt_count_test();
    sr_wdt_kick_test();
    sr_wdt_expiry_test();
    sr_wdt_rst_pulse_test();
    sr_wdt_status_sticky_test();
    sr_wdt_status_w1c_test();
    sr_wdt_por_test();
    sr_wdt_window_test();
    sr_wdt_irq_test();
    sr_wdt_disable_test();
    sr_wdt_random_all();
    tick(5);
    if (errors == 0)
      $display("PASS sr_wdt_tb: %0d tests, %0d checks, %0d cycles, %0d model expiries (%0d window violations), %0d STATUS resyncs after a write during rst",
               n_tests, checks, pcyc, n_expiries, n_violations, n_stat_resync);
    else
      $display("FAIL summary %0t mismatches exp=00000000 got=%08h (%0d checks, %0d cycles)", $time, errors, checks, pcyc);
    $finish;
  end

  initial begin
    repeat (TIMEOUT_CYCLES) @(posedge clk);
    $display("FAIL %s %0t timeout exp=00000000 got=00000001", cur_test, $time);
    $finish;
  end
endmodule
