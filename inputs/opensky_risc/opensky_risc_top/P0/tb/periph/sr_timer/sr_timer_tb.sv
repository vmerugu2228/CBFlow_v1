// =============================================================================
// sr_timer_tb — independent self-checking testbench of sr_timer (written from
// the specification only: sr_timer.spec.yaml, sr_timer_regs.rdl, decisions.md).
//
//   - APB4 master BFM (setup + access phase, honours pready, pstrb, random pprot)
//   - cycle-accurate reference model of both timers (prescale counter, COUNT,
//     IP, CTRL.enable self-clear, pwm_o, irq), stepped once per clock
//   - always-on scoreboard: pwm_o / irq / pslverr every cycle, every APB read
//   - one named test per spec feature test name: directed checks with
//     expected values derived by hand from the spec (edge timing measured on
//     pwm_o / irq), plus randomized configuration runs against the model
//
// Convention: an APB write takes effect at the rising edge that ends the access
// cycle with pready = 1 (edge number "E" below); a read returns the register
// state of the access cycle.
//
// Partial-strobe writes to COUNT / CTRL are only issued while the timer is
// disabled: the spec does not say how a partial COUNT write combines with a
// count tick in the same cycle, or whether a CTRL write without strobe on
// byte 0 counts as a "software CTRL write" that wins over the one-shot clear.
// =============================================================================
`timescale 1ns/1ps
module tb;
  localparam int unsigned TIMEOUT_CYCLES = 1000000;
  localparam logic [4:0] O_CTRL = 5'h00, O_PRE = 5'h04, O_CNT = 5'h08, O_REL = 5'h0C,
                         O_CMP = 5'h10, O_IP = 5'h14;
  localparam logic [3:0] C_EN = 4'h1, C_OS = 4'h2, C_PWM = 4'h4, C_IRQ = 4'h8;

  logic        clk = 1'b0;
  logic        rst = 1'b1;
  logic        psel = 1'b0, penable = 1'b0, pwrite = 1'b0;
  logic [2:0]  pprot = '0;
  logic [11:0] paddr = '0;
  logic [31:0] pwdata = '0;
  logic [3:0]  pstrb = '0;
  logic        pready, pslverr;
  logic [31:0] prdata;
  logic [1:0]  pwm_o, irq;

  sr_timer dut (
    .clk(clk), .rst(rst),
    .s_apb_psel(psel), .s_apb_penable(penable), .s_apb_pwrite(pwrite), .s_apb_pprot(pprot),
    .s_apb_paddr(paddr), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
    .s_apb_pready(pready), .s_apb_prdata(prdata), .s_apb_pslverr(pslverr),
    .pwm_o(pwm_o), .irq(irq));

  always #10 clk = ~clk;

  string       cur_test = "init";
  int unsigned errors = 0, checks = 0, n_tests = 0, t_err0 = 0, t_chk0 = 0;
  int          pcyc = 0;                 // rising-edge counter
  int          last_wr_edge = 0;         // edge at which the last APB write took effect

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
    $display("TEST %-28s checks=%0d mismatches=%0d", cur_test, checks - t_chk0, errors - t_err0);
  endtask

  int unsigned sd_a = 32'h5EED7173;
  function automatic int unsigned rnd();
    sd_a ^= sd_a << 13; sd_a ^= sd_a >> 17; sd_a ^= sd_a << 5; return sd_a;
  endfunction

  // --------------------------------------------------------- reference model
  logic [3:0]  m_ctrl [2];
  logic [15:0] m_pre  [2];
  logic [31:0] m_cnt  [2];
  logic [31:0] m_rel  [2];
  logic [31:0] m_cmp  [2];
  logic [1:0]  m_ip   [2];
  logic [15:0] m_pc   [2];
  int unsigned m_ticks[2];

  function automatic logic m_pwm(input int t);
    return m_ctrl[t][2] && (m_cnt[t] < m_cmp[t]);
  endfunction
  function automatic logic m_irq(input int t);
    return m_ctrl[t][3] && (m_ip[t] != 2'b00);
  endfunction
  function automatic logic [31:0] m_read(input logic [11:0] a);
    int t;
    if (a[11:6] != 0) return 32'h0;
    t = a[5];
    case (a[4:0])
      O_CTRL: return {28'h0, m_ctrl[t]};
      O_PRE:  return {16'h0, m_pre[t]};
      O_CNT:  return m_cnt[t];
      O_REL:  return m_rel[t];
      O_CMP:  return m_cmp[t];
      O_IP:   return {30'h0, m_ip[t]};
      default: return 32'h0;
    endcase
  endfunction
  function automatic logic [31:0] merge(input logic [31:0] old, input logic [31:0] wd, input logic [3:0] s);
    logic [31:0] v = old;
    for (int k = 0; k < 4; k++) if (s[k]) v[8*k +: 8] = wd[8*k +: 8];
    return v;
  endfunction

  bit          mon_en = 1'b1;
  int unsigned acc_cyc = 0;

  always @(negedge clk) begin : scoreboard
    logic wr_done;
    if (mon_en) begin
      chk("pwm_o", {30'h0, m_pwm(1), m_pwm(0)}, {30'h0, pwm_o});
      chk("irq",   {30'h0, m_irq(1), m_irq(0)}, {30'h0, irq});
      chk("s_apb_pslverr", 32'h0, {31'h0, pslverr});
      if (psel && penable) begin
        acc_cyc++;
        if (pready) begin
          if (!pwrite) chk($sformatf("s_apb_prdata@%03h", paddr), m_read({paddr[11:2], 2'b00}), prdata);
          if (paddr[11:6] != 0 || paddr[4:2] > 3'h5) chk("unmapped_pready_cycle", 32'd1, acc_cyc);
        end else if (acc_cyc > 8) chk("s_apb_pready(wait>8)", 32'd1, 32'd0);
      end
      if (!(psel && penable) || pready) acc_cyc = 0;
    end
    wr_done = psel && penable && pready && pwrite && (paddr[11:6] == 0);
    for (int t = 0; t < 2; t++) begin
      if (rst) begin
        m_ctrl[t] = 0; m_pre[t] = 0; m_cnt[t] = 0; m_rel[t] = 0; m_cmp[t] = 0; m_ip[t] = 0; m_pc[t] = 0;
      end else begin
        logic        tk, set_cmp, set_wrap, hw_clr;
        logic [31:0] cnt_hw;
        logic        w;
        tk = m_ctrl[t][0] && (m_pc[t] == m_pre[t]);
        set_cmp = 1'b0; set_wrap = 1'b0; hw_clr = 1'b0; cnt_hw = m_cnt[t];
        if (tk) begin
          m_ticks[t]++;
          set_cmp = (m_cnt[t] == m_cmp[t]);
          if (m_cnt[t] == m_rel[t]) begin cnt_hw = 0; set_wrap = 1'b1; hw_clr = m_ctrl[t][1]; end
          else cnt_hw = m_cnt[t] + 1;
        end
        m_pc[t] = !m_ctrl[t][0] ? 16'h0 : (tk ? 16'h0 : m_pc[t] + 16'h1);
        w = wr_done && (paddr[5] == t[0]);
        // CTRL
        if (w && paddr[4:2] == O_CTRL[4:2] && pstrb[0]) m_ctrl[t] = pwdata[3:0];
        else if (hw_clr) m_ctrl[t][0] = 1'b0;
        // PRESCALE
        if (w && paddr[4:2] == O_PRE[4:2]) m_pre[t] = merge({16'h0, m_pre[t]}, pwdata, {2'b00, pstrb[1:0]});
        // COUNT: software write wins over the tick
        if (w && paddr[4:2] == O_CNT[4:2] && pstrb != 0) m_cnt[t] = merge(m_cnt[t], pwdata, pstrb);
        else m_cnt[t] = cnt_hw;
        if (w && paddr[4:2] == O_REL[4:2]) m_rel[t] = merge(m_rel[t], pwdata, pstrb);
        if (w && paddr[4:2] == O_CMP[4:2]) m_cmp[t] = merge(m_cmp[t], pwdata, pstrb);
        // IP: W1C, hardware set wins
        if (w && paddr[4:2] == O_IP[4:2] && pstrb[0]) m_ip[t] = m_ip[t] & ~pwdata[1:0];
        m_ip[t] = m_ip[t] | {set_wrap, set_cmp};
      end
    end
  end

  // edge recorder for hand-derived timing checks: edge number after which the
  // output changed (sampled at the falling edge)
  int   pwm_rise[2][$], pwm_fall[2][$], irq_rise[2][$], irq_fall[2][$];
  logic pwm_q[2] = '{0, 0}, irq_q[2] = '{0, 0};
  always @(negedge clk) for (int t = 0; t < 2; t++) begin
    if (pwm_o[t] && !pwm_q[t]) pwm_rise[t].push_back(pcyc);
    if (!pwm_o[t] && pwm_q[t]) pwm_fall[t].push_back(pcyc);
    if (irq[t] && !irq_q[t]) irq_rise[t].push_back(pcyc);
    if (!irq[t] && irq_q[t]) irq_fall[t].push_back(pcyc);
    pwm_q[t] = pwm_o[t]; irq_q[t] = irq[t];
  end
  task automatic clear_edges();
    for (int t = 0; t < 2; t++) begin
      pwm_rise[t].delete(); pwm_fall[t].delete(); irq_rise[t].delete(); irq_fall[t].delete();
    end
  endtask

  // ------------------------------------------------------------------- BFM
  task automatic tick(input int unsigned n = 1);
    repeat (n) @(posedge clk);
    #1;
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
      waits++;
      if (waits > 16) begin chk("s_apb_pready(timeout)", 32'd1, 32'd0); break; end
    end
    rdata = prdata;
    chk("s_apb_pslverr(xfer)", 32'h0, {31'h0, pslverr});
    @(posedge clk);
    #1;
    if (wr) last_wr_edge = pcyc;
    psel = 1'b0; penable = 1'b0; pwrite = 1'b0; pstrb = 4'b0;
  endtask
  function automatic logic [11:0] A(input int t, input logic [4:0] off);
    return {6'h0, t[0], off};
  endfunction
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
  task automatic do_reset(input int unsigned n = 3);
    rst = 1'b1; psel = 1'b0; penable = 1'b0;
    tick(n);
    rst = 1'b0;
  endtask
  // configure timer t (disabled first)
  task automatic cfg(input int t, input logic [15:0] pre, input logic [31:0] cnt,
                     input logic [31:0] rel, input logic [31:0] cmp);
    wr(A(t, O_CTRL), 32'h0);
    wr(A(t, O_PRE), {16'h0, pre});
    wr(A(t, O_CNT), cnt);
    wr(A(t, O_REL), rel);
    wr(A(t, O_CMP), cmp);
    wr(A(t, O_IP), 32'h3);
  endtask
  task automatic tick_until(input int edge_no);   // to 1 ns after rising edge edge_no
    while (pcyc < edge_no) begin @(posedge clk); #1; end
  endtask

  logic [31:0] d;

  // F1 ----------------------------------------------------------------------
  task automatic sr_timer_reg_reset_test();
    test_begin("sr_timer_reg_reset_test");
    do_reset(4);
    chk("pwm_o_after_reset", 32'h0, {30'h0, pwm_o});
    chk("irq_after_reset", 32'h0, {30'h0, irq});
    for (int t = 0; t < 2; t++)
      for (int o = 0; o <= 5'h14; o += 4)
        rd_chk($sformatf("T%0d_reg%02h_reset", t, o), A(t, o[4:0]), 32'h0);
    // with reset values an enabled timer wraps on every tick (RELOAD = 0, CMP = 0)
    wr(A(0, O_CTRL), {28'h0, C_EN | C_IRQ});
    tick(2);
    rd_chk("T0_IP_reset_cfg_running", A(0, O_IP), 32'h3);
    rd_chk("T0_COUNT_reset_cfg_running", A(0, O_CNT), 32'h0);
    chk("irq0_reset_cfg", 32'h1, {30'h0, irq});
    // program everything with non-zero values, then reset again
    for (int t = 0; t < 2; t++) begin
      wr(A(t, O_PRE), 32'h1234); wr(A(t, O_CNT), 32'h3); wr(A(t, O_REL), 32'h10);
      wr(A(t, O_CMP), 32'h8); wr(A(t, O_CTRL), 32'hF);
    end
    tick(30);
    do_reset(2);
    chk("pwm_o_after_reset2", 32'h0, {30'h0, pwm_o});
    chk("irq_after_reset2", 32'h0, {30'h0, irq});
    for (int t = 0; t < 2; t++)
      for (int o = 0; o <= 5'h14; o += 4)
        rd_chk($sformatf("T%0d_reg%02h_reset2", t, o), A(t, o[4:0]), 32'h0);
    tick(20);   // nothing counts after reset
    rd_chk("T0_COUNT_stays_0", A(0, O_CNT), 32'h0);
    rd_chk("T1_COUNT_stays_0", A(1, O_CNT), 32'h0);
    test_end();
  endtask

  task automatic sr_timer_reg_access_test();
    logic [4:0]  ro [5];
    logic [31:0] mk [5];
    logic [31:0] pat, exp;
    test_begin("sr_timer_reg_access_test");
    do_reset(2);
    ro = '{O_CTRL, O_PRE, O_CNT, O_REL, O_CMP};
    mk = '{32'hE, 32'hFFFF, 32'hFFFFFFFF, 32'hFFFFFFFF, 32'hFFFFFFFF};   // CTRL.enable kept 0 here
    for (int t = 0; t < 2; t++)
      for (int i = 0; i < 5; i++) begin
        logic [11:0] a;
        a = A(t, ro[i]);
        wr(a, 32'hFFFFFFFE); rd_chk($sformatf("T%0d_%02h_ones", t, ro[i]), a, 32'hFFFFFFFE & mk[i]);
        wr(a, 32'h0);        rd_chk($sformatf("T%0d_%02h_zeros", t, ro[i]), a, 32'h0);
        for (int b = 1; b < 32; b++) begin
          wr(a, 32'h1 << b); rd_chk($sformatf("T%0d_%02h_walk%0d", t, ro[i], b), a, (32'h1 << b) & mk[i]);
        end
        wr(a, 32'h0);
        exp = 0;
        for (int s = 0; s < 16; s++) begin
          pat = rnd() & 32'hFFFFFFFE;
          wrs(a, pat, s[3:0]);
          for (int k = 0; k < 4; k++) if (s[k]) exp[8*k +: 8] = pat[8*k +: 8];
          rd_chk($sformatf("T%0d_%02h_strb%0h", t, ro[i], s), a, exp & mk[i]);
        end
        // the other timer is untouched
        rd_chk($sformatf("T%0d_%02h_other_timer", t, ro[i]), A(1 - t, ro[i]), 32'h0);
        wr(a, 32'h0);
      end
    // IP: writing 1 does not set, W1C on bits [1:0] only
    for (int t = 0; t < 2; t++) begin
      wr(A(t, O_IP), 32'hFFFFFFFF); rd_chk($sformatf("T%0d_IP_w1_no_set", t), A(t, O_IP), 32'h0);
    end
    // CTRL.enable read-back (timer runs briefly, RELOAD large, then stopped)
    wr(A(0, O_REL), 32'hFFFFFFFF);
    wr(A(0, O_CTRL), 32'hF); rd_chk("T0_CTRL_all", A(0, O_CTRL), 32'hF);
    wr(A(0, O_CTRL), 32'hFFFFFFF0); rd_chk("T0_CTRL_reserved", A(0, O_CTRL), 32'h0);
    wr(A(0, O_REL), 32'h0); wr(A(0, O_CNT), 32'h0);
    // unmapped offsets
    cfg(0, 16'h11, 32'h22, 32'h33, 32'h44); cfg(1, 16'h55, 32'h66, 32'h77, 32'h88);
    for (int a = 12'h018; a <= 12'hFFC; a += 4) begin
      if ((a & 12'h01F) >= 12'h018 || a >= 12'h040) begin
        if (a < 12'h100 || (a % 12'h0E4) == 0 || a >= 12'hFC0 || (a & 12'h03F) < 12'h018 && (a % 12'h040) == (a >> 6) % 12'h040) begin
          wr(a[11:0], 32'hFFFFFFFF);
          rd_chk($sformatf("unmapped_%03h", a), a[11:0], 32'h0);
        end
      end
    end
    for (int k = 6; k < 12; k++)
      for (int o = 0; o < 64; o += 4) begin
        wr((12'h1 << k) | o[11:0], 32'hFFFFFFFF);
        rd_chk($sformatf("alias_%03h", (12'h1 << k) | o), (12'h1 << k) | o[11:0], 32'h0);
      end
    rd_chk("T0_PRE_kept", A(0, O_PRE), 32'h11);  rd_chk("T0_CNT_kept", A(0, O_CNT), 32'h22);
    rd_chk("T0_REL_kept", A(0, O_REL), 32'h33);  rd_chk("T0_CMP_kept", A(0, O_CMP), 32'h44);
    rd_chk("T1_PRE_kept", A(1, O_PRE), 32'h55);  rd_chk("T1_CNT_kept", A(1, O_CNT), 32'h66);
    rd_chk("T1_REL_kept", A(1, O_REL), 32'h77);  rd_chk("T1_CMP_kept", A(1, O_CMP), 32'h88);
    rd_chk("T0_CTRL_kept", A(0, O_CTRL), 32'h0); rd_chk("T1_CTRL_kept", A(1, O_CTRL), 32'h0);
    rd_chk("T0_IP_kept", A(0, O_IP), 32'h0);     rd_chk("T1_IP_kept", A(1, O_IP), 32'h0);
    // random register traffic, timers disabled (model-checked reads)
    for (int n = 0; n < 1500; n++) begin
      int unsigned r = rnd();
      logic [11:0] a;
      a = (r[7:4] < 13) ? {6'h0, r[8], 5'((r[12:9] % 6) * 4)} : {r[23:14], 2'b00};
      if (a[4:0] == O_CTRL && a[11:6] == 0) begin wr(a, rnd() & 32'hFFFFFFFE); continue; end
      if (r[0]) wrs(a, rnd(), (r[3:1] == 0) ? rnd()[3:0] : 4'hF);
      else      rd(a, d);
    end
    do_reset(2);
    test_end();
  endtask

  // F2 ----------------------------------------------------------------------
  task automatic sr_timer_periodic_test();
    int E;
    test_begin("sr_timer_periodic_test");
    for (int t = 0; t < 2; t++) begin
      do_reset(2);
      // PRESCALE 0, RELOAD 9: COUNT after edge E+k = k mod 10, wrap at E+10, E+20, ...
      cfg(t, 16'd0, 32'd0, 32'd9, 32'hFFFF);
      wr(A(t, O_CTRL), {28'h0, C_EN});
      E = last_wr_edge;
      for (int k = 0; k < 14; k++) begin
        // read access cycle follows edge E+k+... : read started at edge X gives state after X+1
        rd(A(t, O_CNT), d);
        chk($sformatf("T%0d_COUNT_seq", t), (pcyc - 1 - E) % 10, d);
      end
      rd_chk($sformatf("T%0d_IP_wrap_set", t), A(t, O_IP), 32'h2);
      // exact wrap edge: clear wrap, IP read sampled at state after edge E+30-1 and E+30
      wr(A(t, O_IP), 32'h3);
      tick_until(E + 38);                      // wrap set at E+40
      rd_chk($sformatf("T%0d_IP_before_wrap", t), A(t, O_IP), 32'h0);   // state after E+39
      rd_chk($sformatf("T%0d_IP_at_wrap", t), A(t, O_IP), 32'h2);       // state after E+41
      // disable: COUNT holds; enabling does not clear it
      wr(A(t, O_CTRL), 32'h0);
      rd(A(t, O_CNT), d);
      tick(20);
      rd_chk($sformatf("T%0d_COUNT_hold", t), A(t, O_CNT), d);
      wr(A(t, O_CTRL), {28'h0, C_EN});
      E = last_wr_edge;
      rd_chk($sformatf("T%0d_COUNT_resume", t), A(t, O_CNT), (d + 1) % 10);   // state after E+1
      // RELOAD = 0: COUNT stays 0, wrap on every tick
      cfg(t, 16'd0, 32'd0, 32'd0, 32'h5);
      wr(A(t, O_CTRL), {28'h0, C_EN});
      for (int k = 0; k < 5; k++) begin
        rd_chk($sformatf("T%0d_COUNT_reload0", t), A(t, O_CNT), 32'h0);
        rd_chk($sformatf("T%0d_IP_reload0", t), A(t, O_IP), 32'h2);
        wr(A(t, O_IP), 32'h3);
      end
      // COUNT above RELOAD counts on, overflows at 2^32 without IP.wrap
      cfg(t, 16'd0, 32'hFFFFFFF0, 32'd5, 32'h0FFFFFFF);
      wr(A(t, O_CTRL), {28'h0, C_EN});
      E = last_wr_edge;
      rd_chk($sformatf("T%0d_COUNT_above_reload", t), A(t, O_CNT), 32'hFFFFFFF1);   // state after E+1
      tick_until(E + 16);          // COUNT after E+16 = 0 (natural overflow)
      rd_chk($sformatf("T%0d_COUNT_overflowed", t), A(t, O_CNT), 32'd1);   // state after E+17
      rd_chk($sformatf("T%0d_IP_no_wrap_at_overflow", t), A(t, O_IP), 32'h0);
      tick_until(E + 22);          // COUNT 5 after E+21, wrap at E+22
      rd_chk($sformatf("T%0d_IP_wrap_after_overflow", t), A(t, O_IP), 32'h2);
      // full random walk of RELOAD values, model-checked COUNT reads
      for (int n = 0; n < 300; n++) begin
        if (n % 30 == 0) begin
          wr(A(t, O_REL), (rnd()[2:0] == 0) ? rnd() : rnd() % 24);
          wr(A(t, O_CMP), rnd() % 30);
          wr(A(t, O_IP), 32'h3);
        end
        if (rnd()[0]) rd(A(t, O_CNT), d); else rd(A(t, O_IP), d);
        if (rnd()[3:0] == 0) wr(A(t, O_IP), 32'h3);
      end
      wr(A(t, O_CTRL), 32'h0);
    end
    do_reset(2);
    test_end();
  endtask

  task automatic sr_timer_prescale_test();
    int E;
    int unsigned plist [7] = '{0, 1, 2, 3, 7, 100, 1000};
    test_begin("sr_timer_prescale_test");
    for (int t = 0; t < 2; t++) begin
      do_reset(2);
      foreach (plist[i]) begin
        int unsigned P;
        P = plist[i];
        // RELOAD = 1, CMP = 1: pwm high while COUNT = 0, low while 1.
        cfg(t, P[15:0], 32'd0, 32'd1, 32'd1);
        clear_edges();
        wr(A(t, O_CTRL), {28'h0, C_EN | C_PWM});
        E = last_wr_edge;
        tick_until(E + 6 * (P + 1) + 1);      // edges up to E + 6(P+1) recorded
        // rise at E (pwm_en set, COUNT 0 < 1), fall at E + (P+1), rise at E + 2(P+1), ...
        chk($sformatf("T%0d_P%0d_n_falls", t, P), 3, pwm_fall[t].size());
        chk($sformatf("T%0d_P%0d_n_rises", t, P), 4, pwm_rise[t].size());
        for (int k = 0; k < 3 && k < pwm_fall[t].size(); k++)
          chk($sformatf("T%0d_P%0d_fall%0d_edge", t, P, k), E + (2 * k + 1) * (P + 1), pwm_fall[t][k]);
        for (int k = 0; k < 4 && k < pwm_rise[t].size(); k++)
          chk($sformatf("T%0d_P%0d_rise%0d_edge", t, P, k), E + (2 * k) * (P + 1), pwm_rise[t][k]);
        // prescale counter is cleared while disabled: disable mid-period, re-enable,
        // first tick again P+1 cycles after the enable
        if (P >= 2) begin
          wr(A(t, O_CTRL), 32'h0);
          wr(A(t, O_CNT), 32'h0);
          tick(3);
          clear_edges();
          wr(A(t, O_CTRL), {28'h0, C_EN | C_PWM});
          E = last_wr_edge;
          tick_until(E + (P + 1) + 1);
          chk($sformatf("T%0d_P%0d_reenable_fall", t, P), E + P + 1, (pwm_fall[t].size() > 0) ? pwm_fall[t][0] : -1);
        end
      end
      // PRESCALE byte strobes: upper byte only
      wr(A(t, O_CTRL), 32'h0);
      wr(A(t, O_PRE), 32'h0);
      wrs(A(t, O_PRE), 32'h0000_0200, 4'b0010);
      rd_chk($sformatf("T%0d_PRE_strb", t), A(t, O_PRE), 32'h200);
      // PRESCALE raised while running: the running count continues up to the new value
      cfg(t, 16'd3, 32'd0, 32'd1, 32'd1);
      clear_edges();
      wr(A(t, O_CTRL), {28'h0, C_EN | C_PWM});
      E = last_wr_edge;                       // ticks would be at E+4, E+8, ...
      wr(A(t, O_PRE), 32'd9);                 // takes effect at E+2 (pc = 2 then): next tick at E+10
      tick_until(E + 22);
      chk($sformatf("T%0d_PRE_raise_fall0", t), E + 10, (pwm_fall[t].size() > 0) ? pwm_fall[t][0] : -1);
      chk($sformatf("T%0d_PRE_raise_rise0", t), E + 20, (pwm_rise[t].size() > 1) ? pwm_rise[t][1] : -1);
      // PRESCALE lowered below the running count: runs to 0xFFFF and wraps first
      cfg(t, 16'd100, 32'd0, 32'd1, 32'd1);
      clear_edges();
      wr(A(t, O_CTRL), {28'h0, C_EN | C_PWM});
      E = last_wr_edge;
      tick_until(E + 48);
      wr(A(t, O_PRE), 32'd10);                // effect at E+50, pc = 50 then
      // pc: 50 after E+50 ... 0xFFFF after E+50+65485, 0 after E+50+65486, 10 after E+50+65496:
      // tick at edge E+50+65497
      tick_until(E + 60000);
      chk($sformatf("T%0d_PRE_lower_no_tick_yet", t), 0, pwm_fall[t].size());
      rd_chk($sformatf("T%0d_PRE_lower_count_held", t), A(t, O_CNT), 32'h0);
      tick_until(E + 50 + 65497 + 11 + 2);
      chk($sformatf("T%0d_PRE_lower_fall", t), E + 50 + 65497, (pwm_fall[t].size() > 0) ? pwm_fall[t][0] : -1);
      chk($sformatf("T%0d_PRE_lower_rise", t), E + 50 + 65497 + 11, (pwm_rise[t].size() > 1) ? pwm_rise[t][1] : -1);
      // random PRESCALE changes while running (model-checked through pwm_o / COUNT)
      wr(A(t, O_REL), 32'd6); wr(A(t, O_CMP), 32'd3);
      for (int n = 0; n < 400; n++) begin
        int unsigned r = rnd();
        case (r[2:0])
          0: wr(A(t, O_PRE), r[10:8]);
          1: wrs(A(t, O_PRE), rnd() & 32'h0000_0F07, 4'b0001);
          2, 3: rd(A(t, O_CNT), d);
          4: rd(A(t, O_IP), d);
          default: tick(1 + r[6:4]);
        endcase
      end
      wr(A(t, O_CTRL), 32'h0);
    end
    do_reset(2);
    test_end();
  endtask

  task automatic sr_timer_count_write_test();
    int E;
    test_begin("sr_timer_count_write_test");
    for (int t = 0; t < 2; t++) begin
      do_reset(2);
      // PRESCALE 0: every cycle ticks, so every COUNT write meets a tick and wins
      cfg(t, 16'd0, 32'd0, 32'd1000, 32'd50);
      wr(A(t, O_CTRL), {28'h0, C_EN});
      tick(5);
      wr(A(t, O_CNT), 32'd500);
      rd_chk($sformatf("T%0d_COUNT_write_wins", t), A(t, O_CNT), 32'd501);  // state after E+1
      wr(A(t, O_CNT), 32'd7);
      tick(3);
      rd_chk($sformatf("T%0d_COUNT_write_wins2", t), A(t, O_CNT), 32'd11);
      // flags of the tick in the write cycle are evaluated on the old COUNT:
      // write COUNT so that it completes at the edge whose tick has old COUNT == CMP (50)
      wr(A(t, O_IP), 32'h3);
      wr(A(t, O_CNT), 32'd40);
      E = last_wr_edge;                       // COUNT after E+k = 40+k; == 50 after E+10, tick at E+11
      tick_until(E + 9);                      // write from E+9 completes at E+11
      wr(A(t, O_CNT), 32'd900);
      chk($sformatf("T%0d_cmp_write_edge", t), E + 11, last_wr_edge);
      rd_chk($sformatf("T%0d_IP_cmp_old_count", t), A(t, O_IP), 32'h1);
      rd_chk($sformatf("T%0d_COUNT_after_cmp_write", t), A(t, O_CNT), 32'd903);
      // same for wrap: old COUNT == RELOAD in the write cycle -> wrap set, COUNT = written value
      wr(A(t, O_IP), 32'h3);
      wr(A(t, O_CNT), 32'd995);
      E = last_wr_edge;                       // COUNT 1000 after E+5, tick at E+6
      tick_until(E + 4);
      wr(A(t, O_CNT), 32'd20);
      rd_chk($sformatf("T%0d_IP_wrap_old_count", t), A(t, O_IP), 32'h2);
      rd_chk($sformatf("T%0d_COUNT_after_wrap_write", t), A(t, O_CNT), 32'd23);
      // writing COUNT does not touch the prescale counter: PRESCALE 4, ticks at E+5m
      cfg(t, 16'd4, 32'd0, 32'd1000, 32'd2);
      clear_edges();
      wr(A(t, O_CNT), 32'd0);
      wr(A(t, O_CMP), 32'd1);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_PWM});
      E = last_wr_edge;                       // ticks at E+5, E+10, E+15 ...
      tick_until(E + 6);                      // COUNT = 1 (pwm low)
      wr(A(t, O_CNT), 32'd0);                 // effect at E+8: pwm high again
      tick_until(E + 12);
      chk($sformatf("T%0d_cntwr_pwm_rise", t), E + 8, (pwm_rise[t].size() > 1) ? pwm_rise[t][1] : -1);
      chk($sformatf("T%0d_cntwr_pwm_fall2", t), E + 10, (pwm_fall[t].size() > 1) ? pwm_fall[t][1] : -1);
      // COUNT written while disabled and kept on enable
      wr(A(t, O_CTRL), 32'h0);
      wr(A(t, O_CNT), 32'hABCD0123);
      rd_chk($sformatf("T%0d_COUNT_write_disabled", t), A(t, O_CNT), 32'hABCD0123);
      wrs(A(t, O_CNT), 32'h00FF0000, 4'b0100);
      rd_chk($sformatf("T%0d_COUNT_strb_disabled", t), A(t, O_CNT), 32'hABFF0123);
      // random COUNT writes while running
      cfg(t, 16'd1, 32'd0, 32'd30, 32'd12);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_PWM | C_IRQ});
      for (int n = 0; n < 600; n++) begin
        int unsigned r = rnd();
        case (r[2:0])
          0, 1: wr(A(t, O_CNT), (r[3]) ? rnd() % 40 : rnd());
          2, 3: rd(A(t, O_CNT), d);
          4: rd(A(t, O_IP), d);
          5: wr(A(t, O_IP), rnd());
          6: wr(A(t, O_PRE), r[9:8]);
          default: tick(1 + r[6:4]);
        endcase
      end
      wr(A(t, O_CTRL), 32'h0);
    end
    do_reset(2);
    test_end();
  endtask

  // F3 ----------------------------------------------------------------------
  task automatic sr_timer_oneshot_test();
    int E;
    test_begin("sr_timer_oneshot_test");
    for (int t = 0; t < 2; t++) begin
      do_reset(2);
      // PRESCALE 2, RELOAD 4: ticks at E+3m; COUNT 4 after E+12, wrap tick at E+15
      cfg(t, 16'd2, 32'd0, 32'd4, 32'd99);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_OS | C_PWM});
      E = last_wr_edge;
      tick_until(E + 11);
      rd_chk($sformatf("T%0d_OS_count4", t), A(t, O_CNT), 32'd4);         // state after E+13
      rd_chk($sformatf("T%0d_OS_ctrl_running", t), A(t, O_CTRL), {28'h0, C_EN | C_OS | C_PWM});  // after E+15
      // after E+15: stopped
      tick_until(E + 16);
      rd_chk($sformatf("T%0d_OS_ctrl_stopped", t), A(t, O_CTRL), {28'h0, C_OS | C_PWM});
      rd_chk($sformatf("T%0d_OS_count0", t), A(t, O_CNT), 32'd0);
      rd_chk($sformatf("T%0d_OS_ip_wrap", t), A(t, O_IP), 32'h2);
      chk($sformatf("T%0d_OS_pwm_stopped_level", t), 32'h1, {31'h0, pwm_o[t]});   // COUNT 0 < 99
      tick(50);
      rd_chk($sformatf("T%0d_OS_count_stays0", t), A(t, O_CNT), 32'd0);
      rd_chk($sformatf("T%0d_OS_ctrl_stays", t), A(t, O_CTRL), {28'h0, C_OS | C_PWM});
      // restart
      wr(A(t, O_IP), 32'h3);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_OS | C_IRQ});
      E = last_wr_edge;
      tick_until(E + 16);
      rd_chk($sformatf("T%0d_OS_restart_stopped", t), A(t, O_CTRL), {28'h0, C_OS | C_IRQ});
      rd_chk($sformatf("T%0d_OS_restart_ip", t), A(t, O_IP), 32'h2);
      chk($sformatf("T%0d_OS_restart_irq", t), 32'h1, {31'h0, irq[t]});
      // RELOAD 0 one-shot: stops after the first tick
      cfg(t, 16'd0, 32'd0, 32'd0, 32'd99);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_OS});
      rd_chk($sformatf("T%0d_OS_reload0", t), A(t, O_CTRL), {28'h0, C_OS});
      rd_chk($sformatf("T%0d_OS_reload0_ip", t), A(t, O_IP), 32'h2);
      // a software CTRL write in the hardware-clear cycle wins.
      // PRESCALE 0, RELOAD 5: wrap tick (clear) at edge E+6.
      cfg(t, 16'd0, 32'd0, 32'd5, 32'd99);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_OS});
      E = last_wr_edge;
      tick_until(E + 4);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_OS | C_PWM});   // completes at E+6
      chk($sformatf("T%0d_OS_swwin_edge", t), E + 6, last_wr_edge);
      rd_chk($sformatf("T%0d_OS_swwin_ctrl", t), A(t, O_CTRL), {28'h0, C_EN | C_OS | C_PWM});
      rd_chk($sformatf("T%0d_OS_swwin_count", t), A(t, O_CNT), 32'd3);   // 0 after E+6, 3 after E+9
      wr(A(t, O_CTRL), 32'h0);
      // one-shot started with COUNT above RELOAD: overflows, then wraps at RELOAD and stops
      cfg(t, 16'd0, 32'hFFFFFFFE, 32'd2, 32'd99);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_OS});
      tick(10);
      rd_chk($sformatf("T%0d_OS_overflow_stop_ctrl", t), A(t, O_CTRL), {28'h0, C_OS});
      rd_chk($sformatf("T%0d_OS_overflow_stop_cnt", t), A(t, O_CNT), 32'h0);
      // random one-shot runs (model)
      for (int n = 0; n < 150; n++) begin
        cfg(t, rnd() % 3, rnd() % 6, rnd() % 8, rnd() % 10);
        wr(A(t, O_CTRL), {28'h0, C_EN | C_OS | (rnd()[3:0] & 4'hC)});
        for (int k = 0; k < 6; k++) begin
          int unsigned r = rnd();
          if (r[1:0] == 0) wr(A(t, O_CTRL), {28'h0, 4'(r[7:4] | C_OS)});
          else if (r[1:0] == 1) rd(A(t, O_CTRL), d);
          else rd(A(t, O_CNT), d);
        end
      end
    end
    do_reset(2);
    test_end();
  endtask

  // F4 ----------------------------------------------------------------------
  task automatic sr_timer_compare_test();
    int E;
    int unsigned P;
    test_begin("sr_timer_compare_test");
    for (int t = 0; t < 2; t++) begin
      for (int pi = 0; pi < 3; pi++) begin
        P = (pi == 0) ? 0 : (pi == 1) ? 2 : 5;
        do_reset(2);
        // CMP < RELOAD: pwm falls at the tick where COUNT becomes CMP, IP.cmp (irq)
        // rises one tick later (the tick on which COUNT == CMP)
        for (int c = 1; c < 6; c++) begin
          cfg(t, P[15:0], 32'd0, 32'd7, c);
          clear_edges();
          wr(A(t, O_CTRL), {28'h0, C_EN | C_PWM | C_IRQ});
          E = last_wr_edge;
          tick_until(E + (c + 1) * (P + 1) + 1);
          chk($sformatf("T%0d_P%0d_cmp%0d_pwm_fall", t, P, c), E + c * (P + 1),
              (pwm_fall[t].size() > 0) ? pwm_fall[t][0] : -1);
          chk($sformatf("T%0d_P%0d_cmp%0d_irq_rise", t, P, c), E + (c + 1) * (P + 1),
              (irq_rise[t].size() > 0) ? irq_rise[t][0] : -1);
          rd(A(t, O_IP), d);
          chk($sformatf("T%0d_P%0d_cmp%0d_ip", t, P, c), 32'h1, d & 32'h1);
        end
        // CMP = 0 matches on the first tick (COUNT 0)
        cfg(t, P[15:0], 32'd0, 32'd7, 32'd0);
        clear_edges();
        wr(A(t, O_CTRL), {28'h0, C_EN | C_IRQ});
        E = last_wr_edge;
        tick_until(E + (P + 1) + 1);
        chk($sformatf("T%0d_P%0d_cmp0_irq_rise", t, P), E + (P + 1), (irq_rise[t].size() > 0) ? irq_rise[t][0] : -1);
        rd_chk($sformatf("T%0d_P%0d_cmp0_ip", t, P), A(t, O_IP), 32'h1);
        // CMP == RELOAD: cmp and wrap on the same tick
        cfg(t, P[15:0], 32'd0, 32'd3, 32'd3);
        clear_edges();
        wr(A(t, O_CTRL), {28'h0, C_EN | C_IRQ});
        E = last_wr_edge;
        tick_until(E + 4 * (P + 1) - 3);
        rd_chk($sformatf("T%0d_P%0d_cmpeq_before", t, P), A(t, O_IP), 32'h0);   // state after E+4(P+1)-2
        tick_until(E + 4 * (P + 1) + 1);
        chk($sformatf("T%0d_P%0d_cmpeq_irq_rise", t, P), E + 4 * (P + 1), (irq_rise[t].size() > 0) ? irq_rise[t][0] : -1);
        rd_chk($sformatf("T%0d_P%0d_cmpeq_both", t, P), A(t, O_IP), 32'h3);
        // CMP > RELOAD never matches
        cfg(t, P[15:0], 32'd0, 32'd3, 32'd4);
        wr(A(t, O_CTRL), {28'h0, C_EN});
        tick(12 * (P + 1) + 3);
        rd_chk($sformatf("T%0d_P%0d_cmpgt_no_match", t, P), A(t, O_IP), 32'h2);
        // a match only on a tick: COUNT == CMP while disabled sets nothing
        cfg(t, P[15:0], 32'd5, 32'd9, 32'd5);
        tick(10);
        rd_chk($sformatf("T%0d_P%0d_no_match_disabled", t, P), A(t, O_IP), 32'h0);
      end
      // random CMP / RELOAD, model-checked
      do_reset(2);
      for (int n = 0; n < 200; n++) begin
        logic [31:0] rl;
        rl = rnd() % 12;
        cfg(t, rnd() % 3, rnd() % 14, rl, (rnd()[1:0] == 0) ? rl : rnd() % 14);
        wr(A(t, O_CTRL), {28'h0, C_EN | C_IRQ});
        repeat (4) begin rd(A(t, O_IP), d); rd(A(t, O_CNT), d); end
      end
    end
    do_reset(2);
    test_end();
  endtask

  task automatic sr_timer_ip_w1c_test();
    int E;
    test_begin("sr_timer_ip_w1c_test");
    for (int t = 0; t < 2; t++) begin
      do_reset(2);
      // RELOAD 0, CMP 0, PRESCALE 0: both flags set on every cycle -> a clear never sticks
      cfg(t, 16'd0, 32'd0, 32'd0, 32'd0);
      wr(A(t, O_CTRL), {28'h0, C_EN});
      for (int k = 0; k < 6; k++) begin
        wr(A(t, O_IP), 32'h3);
        rd_chk($sformatf("T%0d_IP_set_wins_always", t), A(t, O_IP), 32'h3);
      end
      wr(A(t, O_CTRL), 32'h0);
      tick(2);
      wr(A(t, O_IP), 32'h1);
      rd_chk($sformatf("T%0d_IP_clear_cmp_only", t), A(t, O_IP), 32'h2);
      wr(A(t, O_IP), 32'h2);
      rd_chk($sformatf("T%0d_IP_clear_wrap", t), A(t, O_IP), 32'h0);
      // sweep the clearing write around a wrap set edge: PRESCALE 0, RELOAD 9,
      // wrap set at E+10, E+20; write completing at W clears unless W <= E+10
      for (int dd = 5; dd < 13; dd++) begin
        cfg(t, 16'd0, 32'd0, 32'd9, 32'hFFFF);
        wr(A(t, O_CTRL), {28'h0, C_EN});
        E = last_wr_edge;
        tick(dd);
        wr(A(t, O_IP), 32'h2);
        chk("sweep_edge", E + dd + 2, last_wr_edge);
        tick_until(E + 16);
        rd_chk($sformatf("T%0d_IP_sweep_W%0d", t, dd + 2), A(t, O_IP), (dd + 2 <= 10) ? 32'h2 : 32'h0);
      end
      // same for cmp: CMP 4, RELOAD 9 -> cmp set at E+5
      for (int dd = 0; dd < 7; dd++) begin
        cfg(t, 16'd0, 32'd0, 32'd9, 32'd4);
        wr(A(t, O_CTRL), {28'h0, C_EN});
        E = last_wr_edge;
        tick(dd);
        wr(A(t, O_IP), 32'h1);
        tick_until(E + 8);
        rd_chk($sformatf("T%0d_IPcmp_sweep_W%0d", t, dd + 2), A(t, O_IP), (dd + 2 <= 5) ? 32'h1 : 32'h0);
      end
      wr(A(t, O_CTRL), 32'h0);
      // byte strobe without byte 0 does not clear
      wr(A(t, O_IP), 32'h3);
      cfg(t, 16'd0, 32'd0, 32'd0, 32'd0);
      wr(A(t, O_CTRL), {28'h0, C_EN});
      wr(A(t, O_CTRL), 32'h0);
      wrs(A(t, O_IP), 32'hFFFFFFFF, 4'b1110);
      rd_chk($sformatf("T%0d_IP_nostrobe", t), A(t, O_IP), 32'h3);
      wrs(A(t, O_IP), 32'h00000003, 4'b0001);
      rd_chk($sformatf("T%0d_IP_strobe0", t), A(t, O_IP), 32'h0);
      // random W1C traffic against running timer
      cfg(t, 16'd1, 32'd0, 32'd5, 32'd2);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_IRQ});
      for (int n = 0; n < 500; n++) begin
        int unsigned r = rnd();
        if (r[1:0] == 0) rd(A(t, O_IP), d);
        else wrs(A(t, O_IP), rnd(), (r[4:2] == 0) ? rnd()[3:0] : 4'hF);
        if (r[7:5] == 0) tick(r[10:8]);
      end
      wr(A(t, O_CTRL), 32'h0);
    end
    do_reset(2);
    test_end();
  endtask

  // F5 ----------------------------------------------------------------------
  task automatic sr_timer_irq_test();
    int E;
    test_begin("sr_timer_irq_test");
    for (int t = 0; t < 2; t++) begin
      do_reset(2);
      // IP set whatever irq_en says
      cfg(t, 16'd0, 32'd0, 32'd5, 32'd2);
      wr(A(t, O_CTRL), {28'h0, C_EN});
      tick(10);
      chk($sformatf("T%0d_irq_masked", t), 32'h0, {31'h0, irq[t]});
      rd_chk($sformatf("T%0d_irq_masked_ip", t), A(t, O_IP), 32'h3);
      wr(A(t, O_CTRL), {28'h0, C_EN | C_IRQ});
      chk($sformatf("T%0d_irq_enabled", t), 32'h1, {31'h0, irq[t]});
      wr(A(t, O_CTRL), {28'h0, C_IRQ});       // stop; IP and irq stay
      tick(5);
      chk($sformatf("T%0d_irq_stopped_still", t), 32'h1, {31'h0, irq[t]});
      wr(A(t, O_IP), 32'h1);
      chk($sformatf("T%0d_irq_wrap_only", t), 32'h1, {31'h0, irq[t]});
      wr(A(t, O_IP), 32'h2);
      chk($sformatf("T%0d_irq_cleared", t), 32'h0, {31'h0, irq[t]});
      // cmp only, exact rise: CMP 3, RELOAD 9, PRESCALE 1 -> cmp tick at E+8, wrap at E+20
      cfg(t, 16'd1, 32'd0, 32'd9, 32'd3);
      clear_edges();
      wr(A(t, O_CTRL), {28'h0, C_EN | C_IRQ});
      E = last_wr_edge;
      tick_until(E + 9);
      chk($sformatf("T%0d_irq_cmp_rise", t), E + 8, (irq_rise[t].size() > 0) ? irq_rise[t][0] : -1);
      rd_chk($sformatf("T%0d_irq_cmp_ip", t), A(t, O_IP), 32'h1);
      wr(A(t, O_IP), 32'h1);
      chk($sformatf("T%0d_irq_cmp_cleared", t), 32'h0, {31'h0, irq[t]});
      tick_until(E + 21);
      chk($sformatf("T%0d_irq_wrap_rise", t), E + 20, (irq_rise[t].size() > 1) ? irq_rise[t][1] : -1);
      rd_chk($sformatf("T%0d_irq_wrap_ip", t), A(t, O_IP), 32'h2);
      // irq_en toggled off and on while pending
      wr(A(t, O_CTRL), {28'h0, C_EN});
      chk($sformatf("T%0d_irq_en_off", t), 32'h0, {31'h0, irq[t]});
      wr(A(t, O_CTRL), {28'h0, C_EN | C_IRQ});
      chk($sformatf("T%0d_irq_en_on", t), 32'h1, {31'h0, irq[t]});
      // random
      for (int n = 0; n < 600; n++) begin
        int unsigned r = rnd();
        case (r[2:0])
          0: wr(A(t, O_CTRL), {28'h0, 4'(r[7:4] | C_EN)});
          1, 2: wr(A(t, O_IP), rnd());
          3: wr(A(t, O_CMP), rnd() % 12);
          4: wr(A(t, O_REL), rnd() % 12);
          5: rd(A(t, O_IP), d);
          default: tick(1 + r[6:4]);
        endcase
      end
      wr(A(t, O_CTRL), 32'h0);
    end
    do_reset(2);
    test_end();
  endtask

  // F6 ----------------------------------------------------------------------
  task automatic sr_timer_pwm_test();
    int unsigned prs [8] = '{5, 5, 5, 5, 5, 1, 0, 9};
    int unsigned cms [8] = '{0, 3, 5, 6, 1, 1, 0, 10};
    int unsigned pss [4] = '{0, 1, 3, 4};
    test_begin("sr_timer_pwm_test");
    for (int t = 0; t < 2; t++) begin
      do_reset(2);
      foreach (prs[i]) foreach (pss[j]) begin
        int unsigned R, C, P, W, hi, exp_hi, k;
        R = prs[i]; C = cms[i]; P = pss[j];
        if (i == 7) C = 32'hFFFFFFFF;          // CMP far above RELOAD
        cfg(t, P[15:0], 32'd0, R, C);
        wr(A(t, O_CTRL), {28'h0, C_EN | C_PWM});
        tick(3 * (P + 1));
        k = 3;
        W = k * (R + 1) * (P + 1);
        hi = 0;
        for (int c = 0; c < W; c++) begin @(negedge clk); hi += pwm_o[t]; end
        #11;   // back to 1 ns after a rising edge
        exp_hi = ((C > R + 1) ? (R + 1) : C) * (P + 1) * k;
        chk($sformatf("T%0d_pwm_R%0d_C%0h_P%0d_high", t, R, C, P), exp_hi, hi);
      end
      // pwm_en = 0 keeps pwm_o low
      cfg(t, 16'd0, 32'd0, 32'd5, 32'd3);
      wr(A(t, O_CTRL), {28'h0, C_EN});
      for (int c = 0; c < 30; c++) begin
        @(negedge clk); chk($sformatf("T%0d_pwm_disabled", t), 32'h0, {31'h0, pwm_o[t]});
      end
      #11;
      // pwm independent of enable: a stopped timer keeps its level
      wr(A(t, O_CTRL), 32'h0);
      wr(A(t, O_CNT), 32'd2);
      wr(A(t, O_CTRL), {28'h0, C_PWM});
      tick(20);
      chk($sformatf("T%0d_pwm_stopped_high", t), 32'h1, {31'h0, pwm_o[t]});
      wr(A(t, O_CNT), 32'd3);
      chk($sformatf("T%0d_pwm_stopped_low", t), 32'h0, {31'h0, pwm_o[t]});
      wr(A(t, O_CMP), 32'd4);
      chk($sformatf("T%0d_pwm_cmp_write", t), 32'h1, {31'h0, pwm_o[t]});
      // unsigned compare at the 32-bit extremes
      wr(A(t, O_CNT), 32'hFFFFFFFE); wr(A(t, O_CMP), 32'hFFFFFFFF);
      chk($sformatf("T%0d_pwm_max", t), 32'h1, {31'h0, pwm_o[t]});
      wr(A(t, O_CNT), 32'h80000000); wr(A(t, O_CMP), 32'h7FFFFFFF);
      chk($sformatf("T%0d_pwm_signbit", t), 32'h0, {31'h0, pwm_o[t]});
      // random duty runs
      for (int n = 0; n < 120; n++) begin
        logic [31:0] rl;
        rl = rnd() % 10;
        cfg(t, rnd() % 3, rnd() % 10, rl, rnd() % 13);
        wr(A(t, O_CTRL), {28'h0, C_EN | C_PWM | (rnd()[0] ? C_OS : 4'h0)});
        tick(rnd() % 40);
        if (rnd()[0]) wr(A(t, O_CMP), rnd() % 13);
        tick(rnd() % 40);
      end
      wr(A(t, O_CTRL), 32'h0);
    end
    do_reset(2);
    test_end();
  endtask

  // F7 ----------------------------------------------------------------------
  task automatic sr_timer_independence_test();
    int E;
    logic [31:0] c1a, c1b;
    test_begin("sr_timer_independence_test");
    do_reset(2);
    // both running concurrently with different configurations; hand check of
    // timer 1 while timer 0 is being reprogrammed / one-shot / reset of its flags
    cfg(1, 16'd3, 32'd0, 32'hFFFFFFFF, 32'd1000);
    cfg(0, 16'd0, 32'd0, 32'd4, 32'd2);
    wr(A(0, O_CTRL), {28'h0, C_EN | C_PWM | C_IRQ});
    wr(A(1, O_CTRL), {28'h0, C_EN | C_PWM});
    E = last_wr_edge;                         // timer 1: COUNT after E+k = k / 4
    for (int n = 0; n < 200; n++) begin
      int unsigned r = rnd();
      case (r[2:0])
        0: wr(A(0, O_CTRL), {28'h0, 4'(r[7:4] | C_EN)});
        1: wr(A(0, O_CNT), rnd() % 8);
        2: wr(A(0, O_IP), 32'h3);
        3: wr(A(0, O_PRE), r[9:8]);
        4: wr(A(0, O_REL), rnd() % 8);
        default: rd(A(0, O_CNT), d);
      endcase
    end
    rd(A(1, O_CNT), c1a);
    chk("T1_COUNT_undisturbed", (pcyc - 1 - E) / 4, c1a);
    rd_chk("T1_IP_undisturbed", A(1, O_IP), 32'h0);
    chk("T1_pwm_undisturbed", 32'h1, {31'h0, pwm_o[1]});
    chk("T1_irq_undisturbed", 32'h0, {31'h0, irq[1]});
    // and the other way round
    wr(A(0, O_CTRL), 32'h0);
    cfg(0, 16'd1, 32'd0, 32'hFFFFFFFF, 32'd0);
    wr(A(0, O_CTRL), {28'h0, C_EN});
    E = last_wr_edge;                         // timer 0: COUNT after E+k = k / 2
    for (int n = 0; n < 200; n++) begin
      int unsigned r = rnd();
      case (r[2:0])
        0: wr(A(1, O_CTRL), {28'h0, r[7:4]});
        1: wr(A(1, O_CNT), rnd());
        2: wr(A(1, O_IP), 32'h3);
        3: wr(A(1, O_PRE), r[9:8]);
        4: wr(A(1, O_REL), rnd() % 8);
        5: wr(A(1, O_CMP), rnd() % 8);
        default: rd(A(1, O_CNT), d);
      endcase
    end
    rd(A(0, O_CNT), c1b);
    chk("T0_COUNT_undisturbed", (pcyc - 1 - E) / 2, c1b);
    rd_chk("T0_IP_undisturbed", A(0, O_IP), 32'h1);   // CMP 0 matched once at the first tick
    // random configuration runs of both timers concurrently (cycle-accurate model)
    for (int run = 0; run < 60; run++) begin
      for (int t = 0; t < 2; t++) begin
        logic [31:0] rl;
        rl = (rnd()[2:0] == 0) ? rnd() % 200 : rnd() % 12;
        cfg(t, (rnd()[1:0] == 0) ? rnd() % 9 : rnd() % 3, (rnd()[3:0] == 0) ? rnd() : rnd() % 14,
            rl, (rnd()[1:0] == 0) ? rl : rnd() % 14);
        wr(A(t, O_CTRL), {28'h0, rnd()[3:0] | C_EN});
      end
      for (int n = 0; n < 60; n++) begin
        int unsigned r = rnd();
        int t;
        t = r[31];
        case (r[3:0])
          0: wr(A(t, O_CTRL), {28'h0, r[7:4]});
          1: wr(A(t, O_CNT), (r[8]) ? rnd() % 14 : rnd());
          2: wr(A(t, O_PRE), r[10:8]);
          3: wr(A(t, O_REL), rnd() % 14);
          4: wr(A(t, O_CMP), rnd() % 14);
          5, 6: wrs(A(t, O_IP), rnd(), (r[9:8] == 0) ? rnd()[3:0] : 4'hF);
          7, 8, 9: rd(A(t, O_CNT), d);
          10, 11: rd(A(t, O_IP), d);
          12: rd(A(t, O_CTRL), d);
          default: tick(1 + r[7:4]);
        endcase
      end
    end
    do_reset(2);
    test_end();
  endtask

  // -------------------------------------------------------------------- main
  initial begin
    void'($urandom(32'd20261129));
    for (int t = 0; t < 2; t++) m_ticks[t] = 0;
    rst = 1'b1;
    tick(3);
    sr_timer_reg_reset_test();
    sr_timer_reg_access_test();
    sr_timer_periodic_test();
    sr_timer_prescale_test();
    sr_timer_count_write_test();
    sr_timer_oneshot_test();
    sr_timer_compare_test();
    sr_timer_ip_w1c_test();
    sr_timer_irq_test();
    sr_timer_pwm_test();
    sr_timer_independence_test();
    tick(5);
    if (errors == 0)
      $display("PASS sr_timer_tb: %0d tests, %0d checks, %0d cycles, %0d/%0d model ticks", n_tests, checks, pcyc, m_ticks[0], m_ticks[1]);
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
