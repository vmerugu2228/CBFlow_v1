`timescale 1ns/1ps
// =============================================================================
// Independent self-checking testbench for sr_uart (SR-E1 UART0).
// Written from the specification only (spec/sr_uart.spec.yaml, spec/sr_uart_regs.rdl,
// work/ctx.md, work/decisions.md, work/periph_conv.md, uarch.md section 9, design
// specification section 6). The RTL was not read.
// Simulator: Verilator 5 --binary --timing --assert. One module, no includes.
// Output: "FAIL <test> <time> <signal> exp=<> got=<>" per mismatch; one line
// starting with PASS at the end when everything matched.
// Contents: APB4 master BFM, UART line partner (own baud generator, baud offset,
// parity / stop errors, break, glitches, mid-bit window), TX line monitor with
// cycle-exact bit timing, reference model of registers / FIFO / interrupts.
// =============================================================================
module tb;
  localparam logic [11:0] A_DATA = 12'h000, A_IER = 12'h004, A_IIR = 12'h008, A_FCR = 12'h008,
                          A_LCR  = 12'h00C, A_LSR = 12'h014;
  localparam longint TIMEOUT_CYC = 4_000_000;
  localparam logic [31:0] F_BADPAR = 32'h100, F_BADSTOP = 32'h200, F_BREAK = 32'h400,
                          F_WIN = 32'h800, F_PHASE = 32'h1000;

  // ------------------------------------------------------------ clock / reset
  logic   clk = 1'b0;
  logic   rst = 1'b1;
  always #10 clk = ~clk;                       // 50 MHz
  longint cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;

  // ------------------------------------------------------------ DUT
  logic        psel = 0, penable = 0, pwrite = 0;
  logic [2:0]  pprot = 0;
  logic [11:0] paddr = 0;
  logic [31:0] pwdata = 0;
  logic [3:0]  pstrb = 0;
  wire         pready, pslverr;
  wire  [31:0] prdata;
  wire         irq, tx;
  logic        prx = 1'b1;                     // line partner output
  logic        loop_en = 1'b0;
  wire         rx = loop_en ? tx : prx;

  sr_uart dut (
    .clk(clk), .rst(rst),
    .s_apb_psel(psel), .s_apb_penable(penable), .s_apb_pwrite(pwrite), .s_apb_pprot(pprot),
    .s_apb_paddr(paddr), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
    .s_apb_pready(pready), .s_apb_prdata(prdata), .s_apb_pslverr(pslverr),
    .irq(irq), .tx(tx), .rx(rx));

  // ------------------------------------------------------------ checking
  string       cur_test = "init";
  int unsigned nchk = 0, nerr = 0, ntests = 0, t_err0 = 0, t_chk0 = 0;
  string       results[$];

  function automatic void chk(string sig, logic [63:0] exp, logic [63:0] got);
    nchk++;
    if (got !== exp) begin
      nerr++;
      if (nerr <= 150) $display("FAIL %s %0t %s exp=0x%0h got=0x%0h", cur_test, $time, sig, exp, got);
    end
  endfunction

  function automatic void chk_range(string sig, longint lo, longint hi, longint got);
    nchk++;
    if (got < lo || got > hi) begin
      nerr++;
      if (nerr <= 150) $display("FAIL %s %0t %s exp=[%0d..%0d] got=%0d", cur_test, $time, sig, lo, hi, got);
    end
  endfunction

  task automatic begin_test(string name);
    cur_test = name; t_err0 = nerr; t_chk0 = nchk;
    $display("INFO: start %s at %0t", name, $time);
  endtask
  task automatic end_test();
    results.push_back($sformatf("%-28s %s  checks=%0d mismatches=%0d", cur_test,
                      (nerr == t_err0) ? "ok" : "MISMATCH", nchk - t_chk0, nerr - t_err0));
  endtask

  initial begin : watchdog
    while (cyc < TIMEOUT_CYC) @(posedge clk);
    $display("FAIL %s %0t timeout exp=finished got=running", cur_test, $time);
    $finish;
  end

  // ------------------------------------------------------------ APB4 master BFM
  task automatic apb_xfer(input bit wr, input logic [11:0] a, input logic [31:0] wd,
                          input logic [3:0] st, output logic [31:0] rdat);
    int w;
    @(posedge clk); #1;
    psel = 1; penable = 0; pwrite = wr; paddr = a; pprot = 3'($urandom);
    pwdata = wr ? wd : $urandom; pstrb = wr ? st : 4'h0;
    @(posedge clk); #1;
    penable = 1;
    w = 0;
    forever begin
      @(negedge clk);                          // value seen by the next rising edge
      if (pready === 1'b1) break;
      w++;
      if (w > 32) begin chk("pready_timeout", 1, 0); break; end
      @(posedge clk); #1;
    end
    rdat = prdata;
    chk($sformatf("pslverr@0x%03h", a), 0, pslverr);
    @(posedge clk); #1;
    psel = 0; penable = 0; pwrite = 0; pstrb = 0;
  endtask

  // back-to-back writes (next setup phase in the cycle after each access phase)
  task automatic apb_burst_wr(input logic [11:0] a[$], input logic [31:0] d[$], input logic [3:0] st[$]);
    int w;
    @(posedge clk); #1;
    for (int i = 0; i < a.size(); i++) begin
      psel = 1; penable = 0; pwrite = 1; paddr = a[i]; pwdata = d[i]; pstrb = st[i]; pprot = 3'($urandom);
      @(posedge clk); #1;
      penable = 1;
      w = 0;
      forever begin
        @(negedge clk);
        if (pready === 1'b1) break;
        w++;
        if (w > 32) begin chk("pready_timeout", 1, 0); break; end
        @(posedge clk); #1;
      end
      chk($sformatf("pslverr@0x%03h", a[i]), 0, pslverr);
      @(posedge clk); #1;
    end
    psel = 0; penable = 0; pwrite = 0; pstrb = 0;
  endtask

  task automatic wr(input logic [11:0] a, input logic [31:0] d, input logic [3:0] st = 4'hF);
    logic [31:0] x;
    apb_xfer(1'b1, a, d, st, x);
  endtask
  task automatic rd(input logic [11:0] a, output logic [31:0] d);
    apb_xfer(1'b0, a, 32'h0, 4'h0, d);
  endtask
  task automatic rchk(input logic [11:0] a, input logic [31:0] exp, input string sig);
    logic [31:0] d;
    rd(a, d);
    chk(sig, exp, d);
  endtask
  task automatic wait_cyc(input longint n);
    repeat (n) @(posedge clk);
  endtask
  task automatic wait_until(input longint c);
    while (cyc < c) @(posedge clk);
  endtask
  task automatic wait_rt(input realtime t);
    while ($realtime < t) @(posedge clk);
  endtask

  // ------------------------------------------------------------ reference model state
  int        m_div = 1, m_wl = 5, m_nstop = 1, m_trig = 1;
  bit        m_pen = 0, m_eps = 0, m_fen = 0;
  logic [7:0] m_lcr = 0;
  logic [7:0] tx_exp[$];                        // characters expected on tx
  logic [7:0] rx_exp[$];                        // characters expected from RBR

  function automatic logic [7:0] wmask(int wl);
    return 8'((32'd1 << wl) - 1);
  endfunction
  function automatic int nbits_frame();
    return 1 + m_wl + m_pen + m_nstop;
  endfunction
  function automatic logic [7:0] exp_iir(bit ls, bit rda, bit cto, bit thre, logic [2:0] ier);
    if (ier[2] && ls)   return 8'h06;
    if (ier[0] && rda)  return 8'h04;
    if (ier[0] && cto)  return 8'h0C;
    if (ier[1] && thre) return 8'h02;
    return 8'h01;
  endfunction

  // ------------------------------------------------------------ TX line monitor
  // Samples tx at every falling clk edge; a frame starts at the first low sample;
  // bit k must hold the same value for all 16 x divisor cycles of its slot.
  bit         mon_en = 0;
  int         ms = 0, mB = 16, mnb = 10, mwl = 8, mns = 1;
  bit         mpen = 0, meps = 0, mbad = 0;
  longint     mt0 = 0, m_el = 0;
  int         m_idx = 0, m_pos = 0;
  logic       mbits [0:15];
  logic [7:0] txq[$];
  longint     txt0[$];

  function automatic void mon_finish();
    logic [7:0] d;
    logic       p;
    d = 8'h0;
    for (int i = 0; i < mwl; i++) d[i] = mbits[1+i];
    if (mpen) begin
      p = mbits[1+mwl];
      chk("tx_parity_bit", meps ? ^d : ~^d, p);
    end
    for (int s = 0; s < mns; s++) chk($sformatf("tx_stop_bit%0d", s), 1, mbits[1+mwl+mpen+s]);
    txq.push_back(d);
    txt0.push_back(mt0);
  endfunction

  always @(negedge clk) begin
    if (!mon_en || rst) ms = 0;
    else begin
      if (ms == 1) begin
        m_el = cyc - mt0; m_idx = int'(m_el / mB); m_pos = int'(m_el % mB);
        if (m_idx >= mnb) begin mon_finish(); ms = 0; end
        else if (m_pos == 0) mbits[m_idx] = tx;
        else if (tx !== mbits[m_idx] && !mbad) begin
          mbad = 1;
          chk($sformatf("tx_bit%0d_timing(cyc %0d of %0d)", m_idx, m_pos, mB), mbits[m_idx], tx);
        end
      end
      if (ms == 0) begin
        if (tx === 1'b0) begin
          ms = 1; mt0 = cyc; mbits[0] = 1'b0; mbad = 0;
          if (m_div == 0) begin chk("tx_frame_with_divisor0", 0, 1); mB = 16; end
          else mB = 16 * m_div;
          mwl = m_wl; mpen = m_pen; meps = m_eps; mns = m_nstop; mnb = 1 + m_wl + m_pen + m_nstop;
        end else if (tx !== 1'b1) chk("tx_idle_level", 1, tx);
      end
    end
  end

  task automatic wait_txn(input int n, input longint lim);
    longint t;
    t = cyc + lim;
    while (txq.size() < n && cyc < t) @(posedge clk);
    while (ms != 0 && cyc < t) @(posedge clk);
  endtask

  task automatic chk_txq(input string sig);
    chk({sig, "_count"}, tx_exp.size(), txq.size());
    for (int i = 0; i < tx_exp.size() && i < txq.size(); i++) chk($sformatf("%s[%0d]", sig, i), tx_exp[i], txq[i]);
    tx_exp.delete(); txq.delete(); txt0.delete();
  endtask

  // ------------------------------------------------------------ irq edge recorder
  realtime irq_rise_t = 0;
  longint  irq_rise_cyc = 0;
  int      irq_rise_n = 0;
  always @(posedge irq) begin irq_rise_t = $realtime; irq_rise_cyc = cyc; irq_rise_n++; end

  // ------------------------------------------------------------ UART line partner
  // Own baud generator: p_bit ns per bit = 16 x divisor x 20 ns x (1 - p_off).
  real         p_bit = 320.0, p_off = 0.0;
  int          p_wl = 5, p_nstop = 1;
  bit          p_pen = 0, p_eps = 0, p_busy = 0;
  logic [31:0] pq[$];                           // [7:0] data, flags F_*, [31:16] idle after (1/16 bit)
  realtime     p_ts[$];                         // start-bit time of each character

  function automatic void p_sync();
    p_wl = m_wl; p_pen = m_pen; p_eps = m_eps; p_nstop = m_nstop;
    p_bit = 320.0 * ((m_div == 0) ? 1 : m_div) * (1.0 - p_off);
  endfunction

  task automatic p_send(input logic [31:0] d);
    logic [7:0] v;
    logic       par;
    v = d[7:0] & wmask(p_wl);
    #(3.0 + ((d & F_PHASE) != 0 ? real'($urandom % 17) : 0.0));
    p_ts.push_back($realtime);
    prx = 1'b0; #(p_bit);
    for (int i = 0; i < p_wl; i++) begin
      if ((d & F_WIN) != 0) begin               // bit valid only in [0.40, 0.72] of its slot
        prx = ~v[i]; #(p_bit * 0.40);
        prx = v[i];  #(p_bit * 0.32);
        prx = ~v[i]; #(p_bit * 0.28);
      end else begin
        prx = v[i]; #(p_bit);
      end
    end
    if (p_pen) begin
      par = p_eps ? ^v : ~^v;
      if ((d & F_BADPAR) != 0) par = ~par;
      prx = par; #(p_bit);
    end
    for (int s = 0; s < p_nstop; s++) begin
      prx = (s == 0 && (d & F_BADSTOP) != 0) ? 1'b0 : 1'b1;
      #(p_bit);
    end
    if ((d & F_BREAK) != 0) begin prx = 1'b0; #(p_bit * 30.0); end
    prx = 1'b1;
    if (d[31:16] != 0) #(p_bit * real'(d[31:16]) / 16.0);
  endtask

  initial begin : partner
    logic [31:0] d;
    forever begin
      while (pq.size() == 0) @(posedge clk);
      p_busy = 1;
      d = pq.pop_front();
      p_send(d);
      p_busy = 0;
    end
  end

  task automatic p_char(input logic [7:0] c, input logic [31:0] flags = 32'h0);
    pq.push_back({flags[31:8], c});
  endtask
  task automatic p_wait();
    while (pq.size() != 0 || p_busy) @(posedge clk);
  endtask
  task automatic p_done();
    p_wait();
    wait_cyc(16 * ((m_div == 0) ? 1 : m_div) + 8);
  endtask
  task automatic p_glitch(input real frac);
    #3.0;
    prx = 1'b0; #(p_bit * frac); prx = 1'b1;
  endtask
  function automatic realtime stop_mid_last();
    return p_ts[p_ts.size()-1] + (1.0 + p_wl + p_pen + 0.5) * p_bit;
  endfunction

  // ------------------------------------------------------------ DUT programming
  task automatic do_reset();
    mon_en = 0; loop_en = 0;
    p_wait();
    prx = 1'b1; p_off = 0.0;
    @(posedge clk); #1; rst = 1'b1;
    repeat (4) @(posedge clk);
    #1; rst = 1'b0;
    m_div = 1; m_wl = 5; m_pen = 0; m_eps = 0; m_nstop = 1; m_lcr = 0; m_fen = 0; m_trig = 1;
    p_sync();
    txq.delete(); txt0.delete(); tx_exp.delete(); rx_exp.delete(); p_ts.delete();
    repeat (2) @(posedge clk);
    mon_en = 1;
    ntests++;
  endtask

  task automatic set_lcr(input int wl, input int nstop, input bit pen, input bit eps);
    m_wl = wl; m_nstop = nstop; m_pen = pen; m_eps = eps;
    m_lcr = 8'((wl - 5) | ((nstop - 1) << 2) | (int'(pen) << 3) | (int'(eps) << 4));
    wr(A_LCR, {24'h0, m_lcr});
    p_sync();
  endtask
  task automatic set_div(input int d);
    if (d != 0) m_div = d;                     // a frame may start right after the DLL write
    wr(A_LCR, {24'h0, m_lcr | 8'h80});
    wr(A_DATA, d & 32'hFF);
    wr(A_IER, (d >> 8) & 32'hFF);
    wr(A_LCR, {24'h0, m_lcr});
    m_div = d; p_sync();
  endtask
  task automatic set_fcr(input logic [7:0] v);
    wr(A_FCR, {24'h0, v});
    m_fen = v[0];
    m_trig = !v[0] ? 1 : (v[7:6] == 2'd0 ? 1 : v[7:6] == 2'd1 ? 2 : v[7:6] == 2'd2 ? 4 : 6);
  endtask
  task automatic rand_fmt();
    set_lcr(5 + $urandom % 4, 1 + $urandom % 2, 1'($urandom), 1'($urandom));
  endtask
  task automatic wait_temt(input longint lim = 400000);
    logic [31:0] v;
    longint      t;
    t = cyc + lim;
    do begin rd(A_LSR, v); end while (!v[6] && cyc < t);
    chk("LSR.temt_reached", 1, v[6]);
    while (ms != 0 && cyc < t) @(posedge clk);
  endtask
  task automatic wait_thre(input longint lim = 400000);
    logic [31:0] v;
    longint      t;
    t = cyc + lim;
    do begin rd(A_LSR, v); end while (!v[5] && cyc < t);
    chk("LSR.thre_reached", 1, v[5]);
  endtask
  task automatic chk_iir(input logic [7:0] exp, input string tag = "IIR");
    logic [31:0] v;
    rd(A_IIR, v);
    chk(tag, {24'h0, exp}, v);
    chk({tag, ".irq_pin"}, !exp[0], irq);
  endtask
  task automatic read_rx(input string sig);     // pop every expected character
    logic [31:0] v;
    for (int i = 0; i < rx_exp.size(); i++) begin
      rd(A_DATA, v);
      chk($sformatf("%s[%0d]", sig, i), {24'h0, rx_exp[i]}, v);
    end
    rx_exp.delete();
  endtask
  task automatic tx_burst(input logic [7:0] c[$]);
    logic [11:0] a[$];
    logic [31:0] d[$];
    logic [3:0]  s[$];
    foreach (c[i]) begin a.push_back(A_DATA); d.push_back({$urandom, c[i]} ); s.push_back(4'hF); end
    apb_burst_wr(a, d, s);
  endtask

  // =========================================================== F1 register access
  task automatic t_reg_reset();
    int r;
    begin_test("sr_uart_reg_reset_test");
    do_reset();
    chk("tx_reset", 1, tx); chk("irq_reset", 0, irq);
    rchk(A_DATA, 0, "RBR"); rchk(A_IER, 0, "IER"); rchk(A_IIR, 32'h01, "IIR"); rchk(A_LCR, 0, "LCR");
    rchk(12'h010, 0, "off_0x10"); rchk(A_LSR, 32'h60, "LSR"); rchk(12'h018, 0, "off_0x18"); rchk(12'h01C, 0, "off_0x1C");
    wr(A_LCR, 32'h80); rchk(A_LCR, 32'h80, "LCR.dlab"); rchk(A_DATA, 32'h01, "DLL"); rchk(A_IER, 0, "DLM");
    wr(A_LCR, 0); rchk(A_LSR, 32'h60, "LSR");
    // randomized: scramble the registers, reset, re-check the reset values in random order
    repeat (3) begin
      wr(A_IER, $urandom); wr(A_LCR, 32'h80 | ($urandom & 32'h1F)); wr(A_DATA, $urandom); wr(A_IER, $urandom);
      wr(A_LCR, $urandom & 32'h1F); wr(A_FCR, $urandom & 32'hC1);
      do_reset();
      chk("tx_reset", 1, tx); chk("irq_reset", 0, irq);
      repeat (12) begin
        r = $urandom % 6;
        case (r)
          0: rchk(A_DATA, 0, "RBR");
          1: rchk(A_IER, 0, "IER");
          2: rchk(A_IIR, 32'h01, "IIR");
          3: rchk(A_LCR, 0, "LCR");
          4: rchk(A_LSR, 32'h60, "LSR");
          default: begin wr(A_LCR, 32'h80); rchk(A_DATA, 1, "DLL"); rchk(A_IER, 0, "DLM"); wr(A_LCR, 0); end
        endcase
      end
    end
    end_test();
  endtask

  task automatic t_reg_access();
    logic [7:0]  lcr, ier, dll, dlm;
    logic [31:0] v, val;
    logic [3:0]  st;
    int          op;
    begin_test("sr_uart_reg_access_test");
    do_reset();
    wr(A_IER, 32'hFFFF_FFFF); rchk(A_IER, 32'h07, "IER[7:3]_read0");
    wr(A_IER, 0);             rchk(A_IER, 0, "IER");
    wr(A_IER, 32'h07, 4'b1110); rchk(A_IER, 0, "IER_pstrb[0]=0_ignored");
    wr(A_IER, 32'h05, 4'b0001); rchk(A_IER, 32'h05, "IER_pstrb[0]=1");
    wr(A_IER, 0);
    wr(A_LCR, 32'hFFFF_FF7F); rchk(A_LCR, 32'h1F, "LCR_reserved[6:5]_read0");
    wr(A_LCR, 32'h0000_00E0); rchk(A_LCR, 32'h80, "LCR_dlab_only");
    wr(A_LCR, 32'h1F, 4'b1110); rchk(A_LCR, 32'h80, "LCR_pstrb[0]=0_ignored");
    wr(A_LCR, 0);             rchk(A_LCR, 0, "LCR");
    wr(A_LSR, 32'hFF);        rchk(A_LSR, 32'h60, "LSR_read_only");
    wr(A_FCR, 32'hC7);        rchk(A_IIR, 32'h01, "IIR_after_FCR_write");
    rchk(A_IIR, 32'h01, "IIR_reread");
    // paddr[1:0] ignored (periph_conv Interface rule); pstrb = 0 writes change nothing
    wr(A_LCR, 32'h1B);
    rchk(12'h00D, 32'h1B, "LCR@0x00D"); rchk(12'h00E, 32'h1B, "LCR@0x00E"); rchk(12'h00F, 32'h1B, "LCR@0x00F");
    wr(12'h006, 32'h03); rchk(A_IER, 32'h03, "IER_written@0x006");
    wr(12'h00F, 32'h03); rchk(A_LCR, 32'h03, "LCR_written@0x00F");
    wr(A_IER, 0); wr(A_LCR, 0);
    wr(A_LCR, 32'h1F, 4'h0); rchk(A_LCR, 0, "LCR_pstrb0_no_change");
    wr(A_IER, 32'h07, 4'h0); rchk(A_IER, 0, "IER_pstrb0_no_change");
    wr(A_DATA, 32'h55, 4'h0); wr(12'h001, 32'h55, 4'h0);
    rchk(A_LSR, 32'h60, "LSR_after_THR_pstrb0(no push)");
    wait_cyc(100); chk("no_tx_frame_after_pstrb0_THR", 0, txq.size() + ms);
    // randomized register traffic against the model (no THR writes: dlab = 0 offset 0 is skipped)
    lcr = 0; ier = 0; dll = 1; dlm = 0;
    repeat (200) begin
      op = $urandom % 6; val = $urandom; st = 4'($urandom); if ($urandom % 2) st = 4'hF;
      case (op)
        0: begin wr(A_LCR, val, st); if (st[0]) lcr = val[7:0] & 8'h9F; end
        1: begin wr(A_IER, val, st); if (st[0]) begin if (lcr[7]) dlm = val[7:0]; else ier = val[7:0] & 8'h07; end end
        2: if (lcr[7]) begin wr(A_DATA, val, st); if (st[0]) dll = val[7:0]; end
        3: begin rd(A_LCR, v); chk("LCR", {24'h0, lcr}, v); end
        4: begin
             rd(A_IER, v);  chk(lcr[7] ? "DLM" : "IER", lcr[7] ? {24'h0, dlm} : {24'h0, ier}, v);
             rd(A_DATA, v); chk(lcr[7] ? "DLL" : "RBR_empty", lcr[7] ? {24'h0, dll} : 32'h0, v);
           end
        default: begin
             rd(A_IIR, v); chk("IIR", ier[1] ? 32'h02 : 32'h01, v); chk("irq", ier[1], irq);
             rd(A_LSR, v); chk("LSR", 32'h60, v);
           end
      endcase
    end
    end_test();
  endtask

  task automatic t_dlab();
    logic [7:0] ier, dll, dlm, c;
    logic [31:0] v;
    int d;
    begin_test("sr_uart_dlab_test");
    do_reset();
    set_lcr(8, 1, 0, 0); wr(A_IER, 5);
    c = 8'hA5; p_char(c); p_done();
    wr(A_LCR, 32'h83); rchk(A_LCR, 32'h83, "LCR"); rchk(A_DATA, 32'h01, "DLL"); rchk(A_IER, 0, "DLM");
    wr(A_DATA, 32'hFFFF_FF5A); wr(A_IER, 32'hFFFF_FFC3);
    rchk(A_DATA, 32'h5A, "DLL"); rchk(A_IER, 32'hC3, "DLM");
    rchk(A_LSR, 32'h61, "LSR_dlab1(no THR push, no RBR pop)");
    wr(A_DATA, 32'h01); wr(A_IER, 32'h00);
    wr(A_LCR, 32'h03);
    rchk(A_IER, 32'h05, "IER_kept_under_DLM_write"); rchk(A_DATA, {24'h0, c}, "RBR_kept_under_DLL_access");
    rchk(A_LSR, 32'h60, "LSR");
    wr(A_IER, 32'h02); wr(A_LCR, 32'h83);
    rchk(A_IER, 0, "DLM_kept_under_IER_write"); rchk(A_DATA, 32'h01, "DLL_kept");
    wr(A_LCR, 32'h03); wr(A_IER, 0);
    wait_cyc(50);
    chk("no_tx_frames", 0, txq.size());
    // randomized banking: random DLL / DLM / IER with dlab toggles, then use the divisor for a frame
    ier = 0; dll = 1; dlm = 0;
    repeat (40) begin
      case ($urandom % 4)
        0: begin wr(A_LCR, 32'h83); v = $urandom; wr(A_DATA, v); dll = v[7:0]; wr(A_LCR, 32'h03); end
        1: begin wr(A_LCR, 32'h83); v = $urandom; wr(A_IER, v);  dlm = v[7:0]; wr(A_LCR, 32'h03); end
        2: begin v = $urandom; wr(A_IER, v & 32'h05); ier = v[7:0] & 8'h05; end
        default: begin
             wr(A_LCR, 32'h83); rchk(A_DATA, {24'h0, dll}, "DLL"); rchk(A_IER, {24'h0, dlm}, "DLM");
             wr(A_LCR, 32'h03); rchk(A_IER, {24'h0, ier}, "IER");
           end
      endcase
    end
    for (int k = 0; k < 3; k++) begin
      d = 1 + $urandom % 8;
      wr(A_LCR, 32'h83); wr(A_DATA, d); wr(A_IER, 0); wr(A_LCR, 32'h03);
      m_div = d; p_sync();
      c = $urandom; wr(A_DATA, c); tx_exp.push_back(c);
      wait_txn(1, 20000);
      chk_txq("tx_after_dlab_divisor");
    end
    end_test();
  endtask

  task automatic t_unmapped();
    logic [11:0] a[$];
    logic [31:0] d[$], v;
    logic [3:0]  s[$];
    logic [11:0] off;
    begin_test("sr_uart_unmapped_test");
    do_reset();
    set_lcr(8, 1, 0, 0); wr(A_IER, 32'h04);
    p_char(8'h3C); p_done();
    rchk(12'h010, 0, "off_0x10"); rchk(12'h018, 0, "off_0x18"); rchk(12'h01C, 0, "off_0x1C");
    for (int o = 12'h020; o <= 12'hFFC; o += 4) begin
      rd(12'(o), v);
      if (v !== 0) chk($sformatf("unmapped_read@0x%03h", o), 0, v); else nchk++;
    end
    a.push_back(12'h010); a.push_back(12'h018); a.push_back(12'h01C);
    for (int o = 12'h020; o <= 12'hFFC; o += 4) a.push_back(12'(o));
    foreach (a[i]) begin d.push_back($urandom); s.push_back(4'($urandom) | 4'h1); end
    apb_burst_wr(a, d, s);
    wait_cyc(200);
    chk("no_tx_frames_after_unmapped_writes", 0, txq.size());
    rchk(A_IER, 32'h04, "IER_unchanged"); rchk(A_LCR, 32'h03, "LCR_unchanged");
    rchk(A_IIR, 32'h01, "IIR_unchanged");
    rchk(A_LSR, 32'h61, "LSR_unchanged");
    rchk(A_DATA, 32'h3C, "RBR_not_popped");
    wr(A_LCR, 32'h83); rchk(A_DATA, 1, "DLL_unchanged"); rchk(A_IER, 0, "DLM_unchanged"); wr(A_LCR, 32'h03);
    rchk(12'h010, 0, "off_0x10"); rchk(12'hFFC, 0, "off_0xFFC");
    // randomized: random unmapped accesses mixed with mapped reads
    repeat (150) begin
      off = 12'h020 + 12'(($urandom % 1016) * 4);
      if ($urandom % 4 == 0) off = ($urandom % 2) ? 12'h010 : 12'h018 + 12'(($urandom % 2) * 4);
      if ($urandom % 2) wr(off, $urandom, 4'($urandom));
      else begin rd(off, v); chk($sformatf("unmapped_read@0x%03h", off), 0, v); end
      if ($urandom % 8 == 0) begin rchk(A_LCR, 32'h03, "LCR_unchanged"); rchk(A_IER, 32'h04, "IER_unchanged"); end
    end
    rchk(A_LSR, 32'h60, "LSR_end");
    chk("no_tx_frames_end", 0, txq.size());
    end_test();
  endtask

  // =========================================================== F2 transmit
  task automatic t_tx();
    logic [7:0]  dl[8];
    logic [31:0] v;
    longint      tw, t0;
    int          B, nb, n;
    begin_test("sr_uart_tx_test");
    do_reset();
    dl = '{8'h00, 8'hFF, 8'h55, 8'hAA, 8'h01, 8'h80, 8'h7E, 8'h81};
    set_lcr(8, 1, 0, 0); set_div(3);
    chk("tx_idle_high", 1, tx);
    foreach (dl[i]) begin
      tw = cyc; wr(A_DATA, {24'hABCDEF, dl[i]}); tx_exp.push_back(dl[i]);
      while (ms == 0 && cyc < tw + 5000) @(posedge clk);
      t0 = mt0; B = 16 * m_div; nb = nbits_frame();
      chk_range("tx_start_latency_cycles", 1, 16 * m_div + 10, t0 - tw);
      wait_until(t0 + nb * B - B / 2);
      rd(A_LSR, v); chk("LSR.temt_during_last_stop", 0, v[6]); chk("LSR.thre_char_in_shifter", 1, v[5]);
      wait_until(t0 + nb * B + 4);
      rd(A_LSR, v); chk("LSR_after_frame", 32'h60, v);
      chk("tx_idle_after_frame", 1, tx);
    end
    wait_txn(8, 1000);
    chk_txq("tx_char");
    // randomized: random divisor / format, characters written whenever THR is empty
    repeat (25) begin
      wait_temt();
      rand_fmt(); set_div(1 + $urandom % 5);
      n = 1 + $urandom % 3;
      repeat (n) begin
        wait_thre();
        v = $urandom; wr(A_DATA, v); tx_exp.push_back(v[7:0] & wmask(m_wl));
        wait_cyc($urandom % 64);
      end
      wait_temt();
      chk_txq("tx_rand_char");
    end
    end_test();
  endtask

  task automatic t_tx_format();
    logic [7:0] c[$];
    logic [7:0] x;
    begin_test("sr_uart_tx_format_test");
    do_reset();
    set_fcr(8'h01); set_div(2);
    for (int wl = 5; wl <= 8; wl++)
      for (int par = 0; par < 3; par++)
        for (int ns = 1; ns <= 2; ns++) begin
          wait_temt();
          set_lcr(wl, ns, par != 0, par == 2);
          c.delete();
          c.push_back(8'hFF); x = $urandom; c.push_back(x); x = $urandom; c.push_back(x); c.push_back(8'h00);
          foreach (c[i]) tx_exp.push_back(c[i] & wmask(wl));
          tx_burst(c);
          wait_temt();
          chk_txq($sformatf("tx_fmt_%0d%s%0d", wl, par == 0 ? "N" : par == 1 ? "O" : "E", ns));
        end
    // randomized formats and divisors
    repeat (20) begin
      wait_temt();
      rand_fmt(); set_div(1 + $urandom % 4);
      c.delete();
      repeat (1 + $urandom % 4) begin x = $urandom; c.push_back(x); tx_exp.push_back(x & wmask(m_wl)); end
      tx_burst(c);
      wait_temt();
      chk_txq("tx_fmt_rand");
    end
    end_test();
  endtask

  task automatic t_tx_fifo();
    logic [7:0]  c[$];
    logic [7:0]  x;
    logic [31:0] v;
    int          B, nb;
    begin_test("sr_uart_tx_fifo_test");
    do_reset();
    set_lcr(8, 1, 0, 0); set_div(2); set_fcr(8'h01);
    B = 32; nb = nbits_frame();
    // 8-deep FIFO: one character in the shifter, 8 queued, the 10th write dropped
    x = $urandom; wr(A_DATA, x); tx_exp.push_back(x);
    wait_thre();
    c.delete();
    for (int i = 0; i < 9; i++) begin x = $urandom; c.push_back(x); if (i < 8) tx_exp.push_back(x); end
    tx_burst(c);
    rd(A_LSR, v); chk("LSR_fifo_full(thre=0,temt=0)", 32'h00, v & 32'h60);
    wait_temt();
    chk("tx_frames", 9, txq.size());
    for (int i = 1; i < txt0.size(); i++) chk($sformatf("tx_back_to_back_gap[%0d]", i), nb * B, txt0[i] - txt0[i-1]);
    chk_txq("tx_fifo8");
    // FCR[0] = 0: one-byte holding register
    set_fcr(8'h00);
    x = $urandom; wr(A_DATA, x); tx_exp.push_back(x);
    wait_thre();
    x = $urandom; wr(A_DATA, x); tx_exp.push_back(x);
    rd(A_LSR, v); chk("LSR_holding_full", 32'h00, v & 32'h60);
    x = $urandom; wr(A_DATA, x);                  // dropped
    wait_temt();
    chk("tx_frames_holding", 2, txq.size());
    if (txt0.size() == 2) chk("tx_holding_back_to_back_gap", nb * B, txt0[1] - txt0[0]);
    chk_txq("tx_holding");
    // randomized: bursts that fit the FIFO, random formats
    set_fcr(8'h01);
    repeat (12) begin
      wait_temt();
      rand_fmt(); set_div(1 + $urandom % 3);
      c.delete();
      repeat (1 + $urandom % 8) begin x = $urandom; c.push_back(x); tx_exp.push_back(x & wmask(m_wl)); end
      tx_burst(c);
      wait_temt();
      for (int i = 1; i < txt0.size(); i++)
        chk($sformatf("tx_rand_gap[%0d]", i), nbits_frame() * 16 * m_div, txt0[i] - txt0[i-1]);
      chk_txq("tx_fifo_rand");
    end
    end_test();
  endtask

  // =========================================================== F3 receive
  task automatic rx_burst_check(input int n, input logic [31:0] flags, input string sig);
    logic [7:0]  x;
    logic [31:0] v;
    for (int i = 0; i < n; i++) begin x = $urandom; p_char(x, flags); rx_exp.push_back(x & wmask(m_wl)); end
    p_done();
    rd(A_LSR, v); chk({sig, "_LSR(no errors)"}, 32'h61, v);
    read_rx(sig);
    rd(A_LSR, v); chk({sig, "_LSR_empty"}, 32'h60, v);
  endtask

  task automatic t_rx();
    logic [7:0]  dl[8];
    logic [31:0] v;
    int          n0;
    int          divs[3];
    real         tick;
    begin_test("sr_uart_rx_test");
    do_reset();
    dl = '{8'h00, 8'hFF, 8'h55, 8'hAA, 8'h01, 8'h80, 8'h3C, 8'hC3};
    set_lcr(8, 1, 0, 0); set_div(4); wr(A_IER, 1);
    rchk(A_DATA, 0, "RBR_empty");
    foreach (dl[i]) begin
      n0 = irq_rise_n;
      p_char(dl[i]); p_wait(); wait_cyc(8);
      chk("irq_rise_on_push", n0 + 1, irq_rise_n);
      tick = 20.0 * m_div;
      chk_range("rx_push_vs_stop_mid_ps", longint'(-tick * 1000), longint'((tick + 6 * 20.0) * 1000),
                longint'((irq_rise_t - stop_mid_last()) * 1000));
      rchk(A_LSR, 32'h61, "LSR.dr");
      rchk(12'(i % 4), {24'h0, dl[i]}, $sformatf("RBR@0x%03h", i % 4));   // pop on any byte address
      rchk(A_LSR, 32'h60, "LSR_after_pop");
      rchk(A_DATA, 0, "RBR_empty");
      chk("irq_after_pop", 0, irq);
    end
    wr(A_IER, 0);
    set_fcr(8'h01);
    // mid-bit sampling: data bits are valid only in [0.40, 0.72] of each bit slot
    set_div(4); rx_burst_check(8, F_WIN | F_PHASE, "rx_midbit_div4");
    set_div(8); rx_burst_check(8, F_WIN | F_PHASE, "rx_midbit_div8");
    // partner baud offset +/- 2 %
    divs = '{1, 4, 13};
    foreach (divs[i]) begin
      for (int s = 0; s < 2; s++) begin
        p_off = s ? -0.02 : 0.02;
        set_lcr(8, 1, 0, 0); set_div(divs[i]); rx_burst_check(4, F_PHASE, $sformatf("rx_8N1_div%0d_off%0s", divs[i], s ? "-2" : "+2"));
        set_lcr(8, 1, 1, 1); set_div(divs[i]); rx_burst_check(4, F_PHASE, $sformatf("rx_8E1_div%0d_off%0s", divs[i], s ? "-2" : "+2"));
        set_lcr(5, 1, 0, 0); set_div(divs[i]); rx_burst_check(4, F_PHASE, $sformatf("rx_5N1_div%0d_off%0s", divs[i], s ? "-2" : "+2"));
      end
    end
    p_off = 0.0; p_sync();
    // randomized: random divisor, format, offset, gaps
    repeat (30) begin
      p_off = (real'($urandom % 41) - 20.0) / 1000.0;
      rand_fmt(); set_div(1 + $urandom % 6);
      rx_burst_check(1 + $urandom % 4, F_PHASE | ({$urandom} % 3 == 0 ? 32'h0 : 32'h0010_0000), "rx_rand");
    end
    p_off = 0.0;
    end_test();
  endtask

  task automatic t_rx_format();
    logic [7:0] x;
    begin_test("sr_uart_rx_format_test");
    do_reset();
    set_fcr(8'h01); set_div(2);
    for (int wl = 5; wl <= 8; wl++)
      for (int par = 0; par < 3; par++)
        for (int ns = 1; ns <= 2; ns++) begin
          set_lcr(wl, ns, par != 0, par == 2);
          p_char(8'hFF); rx_exp.push_back(8'hFF & wmask(wl));
          p_char(8'h00); rx_exp.push_back(8'h00);
          x = $urandom; p_char(x); rx_exp.push_back(x & wmask(wl));
          p_done();
          rchk(A_LSR, 32'h61, "LSR(no errors)");
          read_rx($sformatf("rx_fmt_%0d%s%0d", wl, par == 0 ? "N" : par == 1 ? "O" : "E", ns));
          rchk(A_LSR, 32'h60, "LSR_empty");
        end
    repeat (20) begin
      p_off = (real'($urandom % 31) - 15.0) / 1000.0;
      rand_fmt(); set_div(1 + $urandom % 4);
      rx_burst_check(1 + $urandom % 5, F_PHASE, "rx_fmt_rand");
    end
    p_off = 0.0;
    end_test();
  endtask

  task automatic t_loopback();
    logic [7:0]  c[$];
    logic [7:0]  x;
    logic [31:0] v;
    begin_test("sr_uart_loopback_test");
    do_reset();
    set_fcr(8'h01);
    loop_en = 1;
    for (int k = 0; k < 14; k++) begin
      if (k == 0) begin set_lcr(8, 1, 0, 0); set_div(1); end
      else begin rand_fmt(); set_div(1 + $urandom % 3); end
      c.delete();
      repeat (1 + $urandom % 8) begin
        x = $urandom; c.push_back(x); tx_exp.push_back(x & wmask(m_wl)); rx_exp.push_back(x & wmask(m_wl));
      end
      tx_burst(c);
      wait_temt();
      wait_cyc(16 * m_div);
      rd(A_LSR, v); chk("LSR_loopback(no errors)", 32'h61, v);
      read_rx("loopback_rx");
      chk_txq("loopback_tx");
      rchk(A_LSR, 32'h60, "LSR_loopback_empty");
    end
    loop_en = 0;
    end_test();
  endtask

  task automatic t_rx_glitch();
    real fr[5];
    real f;
    logic [7:0] x;
    begin_test("sr_uart_rx_glitch_test");
    do_reset();
    set_lcr(8, 1, 0, 0); set_div(8); set_fcr(8'h01);
    fr = '{0.05, 0.10, 0.25, 0.40, 0.45};
    foreach (fr[i]) begin
      p_glitch(fr[i]);
      wait_cyc(16 * 8 * 12);
      rchk(A_LSR, 32'h60, $sformatf("LSR_after_glitch_%0d%%", int'(fr[i] * 100)));
      rchk(A_DATA, 0, "RBR_after_glitch");
    end
    // a glitch right before a valid character
    p_glitch(0.3); #(p_bit * 1.0);
    x = 8'h96; p_char(x); rx_exp.push_back(x);
    p_done(); rchk(A_LSR, 32'h61, "LSR_char_after_glitch"); read_rx("rx_after_glitch");
    // randomized glitches and characters
    repeat (20) begin
      f = 0.04 + real'($urandom % 41) / 100.0;       // 0.04 .. 0.44 bit
      p_glitch(f);
      if ($urandom % 2) begin
        #(p_bit * (1.0 + real'($urandom % 4)));
        x = $urandom; p_char(x); rx_exp.push_back(x);
        p_done();
        rchk(A_LSR, 32'h61, "LSR_rand_char");
        read_rx("rx_rand_after_glitch");
      end else begin
        wait_cyc(16 * 8 * 12);
        rchk(A_LSR, 32'h60, "LSR_rand_glitch_only");
      end
    end
    end_test();
  endtask

  // =========================================================== F4 baud generator
  task automatic t_baud();
    int divs[6];
    logic [7:0] x;
    int d;
    begin_test("sr_uart_baud_test");
    do_reset();
    set_lcr(8, 1, 0, 0);
    divs = '{1, 2, 3, 7, 16, 257};
    foreach (divs[i]) begin
      set_div(divs[i]);
      x = $urandom; wr(A_DATA, x); tx_exp.push_back(x);
      wait_txn(1, 16 * 10 * divs[i] * 2 + 1000);
      chk_txq($sformatf("tx_div%0d", divs[i]));
      x = $urandom; p_char(x); rx_exp.push_back(x);
      p_done();
      rchk(A_LSR, 32'h61, $sformatf("LSR_rx_div%0d", divs[i]));
      read_rx($sformatf("rx_div%0d", divs[i]));
    end
    // randomized divisors
    repeat (6) begin
      d = 1 + $urandom % 40;
      rand_fmt(); set_div(d);
      x = $urandom; wr(A_DATA, x); tx_exp.push_back(x & wmask(m_wl));
      wait_txn(1, 16 * 12 * d * 2 + 1000);
      chk_txq($sformatf("tx_rand_div%0d", d));
      x = $urandom; p_char(x, F_PHASE); rx_exp.push_back(x & wmask(m_wl));
      p_done();
      rchk(A_LSR, 32'h61, "LSR_rx_rand_div");
      read_rx($sformatf("rx_rand_div%0d", d));
    end
    // divisor 0 stops the transmitter; restoring the divisor resumes it
    set_lcr(8, 1, 0, 0); set_div(1);
    set_div(0);
    wr(A_DATA, 32'h96);
    wait_cyc(3000);
    chk("tx_frames_with_divisor0", 0, txq.size() + ms);
    chk("tx_idle_with_divisor0", 1, tx);
    set_div(1);
    tx_exp.push_back(8'h96);
    wait_txn(1, 3000);
    chk_txq("tx_after_divisor0");
    // divisor 0 stops the receiver
    wait_temt();
    set_div(0);
    p_bit = 320.0;
    p_char(8'h69); p_wait(); wait_cyc(400);
    rchk(A_LSR, 32'h60, "LSR_rx_with_divisor0");
    end_test();
  endtask

  task automatic t_max_baud();
    logic [7:0]  c[$];
    logic [7:0]  x;
    int          fw[4], fp[4], fs[4];
    begin_test("sr_uart_max_baud_test");
    do_reset();
    set_fcr(8'h01);
    set_lcr(8, 1, 0, 0); set_div(1);
    // 3.125 Mbaud transmit: 9 back-to-back frames of exactly 160 cycles
    x = $urandom; wr(A_DATA, x); tx_exp.push_back(x);
    c.delete(); repeat (8) begin x = $urandom; c.push_back(x); tx_exp.push_back(x); end
    tx_burst(c);
    wait_temt();
    for (int i = 1; i < txt0.size(); i++) chk($sformatf("tx_max_gap[%0d]", i), 160, txt0[i] - txt0[i-1]);
    chk_txq("tx_max");
    // 3.125 Mbaud receive with +/-2 % partner, several formats, plus full duplex
    fw = '{8, 5, 8, 7}; fp = '{0, 0, 1, 1}; fs = '{1, 1, 2, 1};
    for (int f = 0; f < 4; f++)
      for (int s = 0; s < 2; s++) begin
        p_off = s ? -0.02 : 0.02;
        set_lcr(fw[f], fs[f], fp[f] != 0, f == 3);
        set_div(1);
        for (int i = 0; i < 8; i++) begin x = $urandom; p_char(x, F_PHASE); rx_exp.push_back(x & wmask(m_wl)); end
        c.delete(); repeat (8) begin x = $urandom; c.push_back(x); tx_exp.push_back(x & wmask(m_wl)); end
        tx_burst(c);
        p_done(); wait_temt();
        rchk(A_LSR, 32'h61, "LSR_max_rx(no errors)");
        read_rx($sformatf("rx_max_f%0d_off%0d", f, s));
        chk_txq($sformatf("tx_max_f%0d", f));
      end
    p_off = 0.0;
    end_test();
  endtask

  // =========================================================== F5 FIFOs
  task automatic t_fifo();
    logic [7:0]  c[$];
    logic [7:0]  x;
    logic [31:0] v;
    int          trig, n, nrx;
    begin_test("sr_uart_fifo_test");
    do_reset();
    set_lcr(8, 1, 0, 0); set_div(2); set_fcr(8'h01);
    // RX depth 8 without overrun
    for (int i = 0; i < 8; i++) begin x = $urandom; p_char(x); rx_exp.push_back(x); end
    p_done();
    rchk(A_LSR, 32'h61, "LSR_rx_8_no_overrun");
    read_rx("rx_fifo8");
    rchk(A_LSR, 32'h60, "LSR_rx_empty");
    // trigger levels 1 / 2 / 4 / 6
    wr(A_IER, 1);
    for (int code = 0; code < 4; code++) begin
      set_fcr(8'(1 | (code << 6)));
      trig = m_trig;
      for (int k = 1; k <= 7; k++) begin
        x = $urandom; p_char(x); rx_exp.push_back(x);
        p_done();
        chk($sformatf("irq_trig%0d_level%0d", trig, k), k >= trig, irq);
        chk_iir((k >= trig) ? 8'h04 : 8'h01, $sformatf("IIR_trig%0d_level%0d", trig, k));
      end
      read_rx($sformatf("rx_trig%0d", trig));
      chk_iir(8'h01, "IIR_after_drain");
    end
    // FCR[0] = 0: trigger is 1 whatever FCR[7:6]
    set_fcr(8'hC0);
    x = $urandom; p_char(x); rx_exp.push_back(x); p_done();
    chk("irq_holding_trigger1", 1, irq);
    chk_iir(8'h04, "IIR_holding_trigger1");
    read_rx("rx_holding");
    wr(A_IER, 0);
    // randomized full-duplex traffic against the model
    set_fcr(8'h01);
    repeat (8) begin
      p_off = (real'($urandom % 31) - 15.0) / 1000.0;
      rand_fmt(); set_div(1 + $urandom % 3);
      nrx = 1 + $urandom % 8; n = 1 + $urandom % 8;
      for (int i = 0; i < nrx; i++) begin x = $urandom; p_char(x, F_PHASE); rx_exp.push_back(x & wmask(m_wl)); end
      c.delete(); repeat (n) begin x = $urandom; c.push_back(x); tx_exp.push_back(x & wmask(m_wl)); end
      tx_burst(c);
      p_done(); wait_temt();
      rd(A_LSR, v); chk("LSR_duplex(no errors)", 32'h61, v);
      read_rx("rx_duplex");
      chk_txq("tx_duplex");
    end
    p_off = 0.0;
    end_test();
  endtask

  task automatic t_fifo_clear();
    logic [7:0]  c[$];
    logic [7:0]  x, x0;
    logic [31:0] v;
    int          n, op, rxl;
    bit          fen;
    begin_test("sr_uart_fifo_clear_test");
    do_reset();
    set_lcr(8, 1, 0, 0); set_div(2); set_fcr(8'h01);
    // RX clear
    repeat (5) begin x = $urandom; p_char(x); end
    p_done();
    rchk(A_LSR, 32'h61, "LSR_before_rx_clr");
    set_fcr(8'h03);
    rchk(A_LSR, 32'h60, "LSR_after_rx_clr");
    rchk(A_DATA, 0, "RBR_after_rx_clr");
    x = 8'h5E; p_char(x); rx_exp.push_back(x); p_done(); read_rx("rx_after_clr");
    // rx_clr is a pulse: rewriting FCR with the same fifo_en keeps the contents
    x = $urandom; p_char(x); rx_exp.push_back(x); x = $urandom; p_char(x); rx_exp.push_back(x); p_done();
    set_fcr(8'h01); set_fcr(8'h41);
    read_rx("rx_kept_after_fcr_rewrite");
    // rx_clr does not touch the receive shift register: a character in flight still lands
    x = 8'hC6; p_char(x); rx_exp.push_back(x);
    wait_cyc(5 * 32);
    set_fcr(8'h03);
    p_done(); read_rx("rx_inflight_after_clr");
    // TX clear: the character in the shifter completes, the queued ones are gone
    x0 = $urandom; wr(A_DATA, x0); tx_exp.push_back(x0);
    wait_thre();
    c.delete(); repeat (6) begin x = $urandom; c.push_back(x); end
    tx_burst(c);
    set_fcr(8'h05);
    rd(A_LSR, v); chk("LSR.thre_after_tx_clr", 1, v[5]);
    wait_temt();
    chk_txq("tx_after_tx_clr");
    // a change of fifo_en clears both FIFOs (enable -> disable)
    repeat (3) begin x = $urandom; p_char(x); end
    p_done();
    x0 = $urandom; wr(A_DATA, x0); tx_exp.push_back(x0);
    wait_thre();
    c.delete(); repeat (4) begin x = $urandom; c.push_back(x); end
    tx_burst(c);
    set_fcr(8'h00);
    rd(A_LSR, v); chk("LSR_after_fifo_en_change(dr=0,thre=1)", 32'h20, v & 32'h21);
    wait_temt(); chk_txq("tx_after_fifo_en_change");
    rchk(A_DATA, 0, "RBR_after_fifo_en_change");
    // disable -> enable with a character in the holding register
    x = $urandom; p_char(x); p_done();
    rchk(A_LSR, 32'h61, "LSR_holding_char");
    set_fcr(8'h01);
    rchk(A_LSR, 32'h60, "LSR_after_enable_change");
    // randomized clear sequences against the model (RX side)
    rxl = 0; fen = 1;
    repeat (30) begin
      op = $urandom % 4;
      case (op)
        0: begin n = 1 + $urandom % 3;
             repeat (n) begin x = $urandom; p_char(x);
               if (rxl < (fen ? 8 : 1)) begin rx_exp.push_back(x); rxl++; end end
             p_done();
           end
        1: begin set_fcr(fen ? 8'h03 : 8'h02); rx_exp.delete(); rxl = 0; end
        2: begin fen = !fen; set_fcr(fen ? 8'h01 : 8'h00); rx_exp.delete(); rxl = 0; end
        default: begin set_fcr(fen ? 8'h05 : 8'h04); end
      endcase
      rd(A_LSR, v); chk("LSR.dr_model", rxl != 0, v[0]);
      if ($urandom % 3 == 0) begin read_rx("rx_rand_clr"); rxl = 0; end
    end
    read_rx("rx_rand_clr_end");
    end_test();
  endtask

  // =========================================================== F6 line status errors
  task automatic t_overrun();
    logic [7:0]  x;
    logic [31:0] v;
    int          depth, extra;
    begin_test("sr_uart_overrun_test");
    do_reset();
    set_lcr(8, 1, 0, 0); set_div(2); set_fcr(8'h01);
    for (int i = 0; i < 9; i++) begin x = $urandom; p_char(x); if (i < 8) rx_exp.push_back(x); end
    p_done();
    rchk(A_LSR, 32'h63, "LSR_overrun(oe,dr)");
    rchk(A_LSR, 32'h61, "LSR_oe_cleared_by_read");
    read_rx("rx_kept_after_overrun");
    rchk(A_LSR, 32'h60, "LSR_empty");
    // holding register mode: depth 1
    set_fcr(8'h00);
    x = 8'h11; p_char(x); rx_exp.push_back(x); p_char(8'h22); p_done();
    rchk(A_LSR, 32'h63, "LSR_overrun_holding");
    read_rx("rx_holding_after_overrun");
    rchk(A_LSR, 32'h60, "LSR_empty_holding");
    // oe stays sticky across good characters until LSR is read
    set_fcr(8'h01);
    for (int i = 0; i < 9; i++) begin x = $urandom; p_char(x); if (i < 8) rx_exp.push_back(x); end
    p_done();
    read_rx("rx_drain");
    x = 8'h77; p_char(x); rx_exp.push_back(x); p_done();
    rchk(A_LSR, 32'h63, "LSR_oe_sticky");
    read_rx("rx_after_sticky");
    // randomized
    repeat (8) begin
      if ($urandom % 2) set_fcr(8'h01); else set_fcr(8'h00);
      depth = m_fen ? 8 : 1;
      rand_fmt();
      extra = $urandom % 3;
      for (int i = 0; i < depth + extra; i++) begin
        x = $urandom; p_char(x, F_PHASE); if (i < depth) rx_exp.push_back(x & wmask(m_wl));
      end
      p_done();
      rd(A_LSR, v); chk("LSR_rand_overrun", extra != 0 ? 32'h63 : 32'h61, v);
      read_rx("rx_rand_overrun");
      rchk(A_LSR, 32'h60, "LSR_rand_end");
    end
    end_test();
  endtask

  task automatic t_parity_error();
    logic [7:0]  x, y;
    logic [31:0] v;
    int          fw[4], fs[4];
    bit          fe_[4];
    bit          bad;
    begin_test("sr_uart_parity_error_test");
    do_reset();
    set_div(2); set_fcr(8'h01);
    fw = '{8, 8, 7, 5}; fe_ = '{1, 0, 1, 0}; fs = '{1, 1, 2, 1};
    for (int f = 0; f < 4; f++) begin
      set_lcr(fw[f], fs[f], 1, fe_[f]);
      x = $urandom; p_char(x); p_done();
      rchk(A_LSR, 32'h61, "LSR_good_parity");
      rchk(A_DATA, {24'h0, x & wmask(m_wl)}, "RBR_good_parity");
      x = $urandom; p_char(x, F_BADPAR); p_done();
      rchk(A_LSR, 32'h65, "LSR_parity_error(pe,dr)");
      rchk(A_DATA, {24'h0, x & wmask(m_wl)}, "RBR_char_with_parity_error_pushed");
      rchk(A_LSR, 32'h60, "LSR_pe_cleared_by_read");
      // sticky across a later good character
      x = $urandom; p_char(x, F_BADPAR); y = $urandom; p_char(y); p_done();
      rchk(A_LSR, 32'h65, "LSR_pe_sticky");
      rchk(A_DATA, {24'h0, x & wmask(m_wl)}, "RBR_1"); rchk(A_DATA, {24'h0, y & wmask(m_wl)}, "RBR_2");
      rchk(A_LSR, 32'h60, "LSR_end");
      // parity and framing error together
      x = $urandom; p_char(x, F_BADPAR | F_BADSTOP); p_done();
      rchk(A_LSR, 32'h6D, "LSR_pe_fe");
      rchk(A_DATA, {24'h0, x & wmask(m_wl)}, "RBR_pe_fe");
      rchk(A_LSR, 32'h60, "LSR_end2");
    end
    // randomized
    repeat (24) begin
      set_lcr(5 + $urandom % 4, 1 + $urandom % 2, 1, 1'($urandom));
      bad = 1'($urandom);
      x = $urandom; p_char(x, (bad ? F_BADPAR : 0) | F_PHASE); p_done();
      rd(A_LSR, v); chk("LSR_rand_parity", bad ? 32'h65 : 32'h61, v);
      rchk(A_DATA, {24'h0, x & wmask(m_wl)}, "RBR_rand_parity");
    end
    end_test();
  endtask

  task automatic t_framing_error();
    logic [7:0]  x, y;
    logic [31:0] v;
    bit          bad;
    begin_test("sr_uart_framing_error_test");
    do_reset();
    set_div(4); set_fcr(8'h01);
    set_lcr(8, 1, 0, 0);
    // (one idle bit after the bad stop bit: the next start bit needs a falling edge, D15)
    x = $urandom; p_char(x, F_BADSTOP | 32'h0010_0000); y = $urandom; p_char(y); p_done();
    rchk(A_LSR, 32'h69, "LSR_framing_error(fe,dr)");
    rchk(A_DATA, {24'h0, x}, "RBR_char_with_fe_pushed"); rchk(A_DATA, {24'h0, y}, "RBR_next_char");
    rchk(A_LSR, 32'h60, "LSR_fe_cleared");
    // two stop bits: a 0 first stop bit is a framing error
    set_lcr(7, 2, 1, 0);
    x = $urandom; p_char(x, F_BADSTOP); p_done();
    rchk(A_LSR, 32'h69, "LSR_fe_2stop");
    rchk(A_DATA, {24'h0, x & 8'h7F}, "RBR_fe_2stop");
    // break: the line stays low after the bad stop bit -> no second character
    set_lcr(8, 1, 0, 0);
    x = $urandom; p_char(x, F_BADSTOP | F_BREAK); p_done();
    wait_cyc(16 * 4 * 12);
    rchk(A_LSR, 32'h69, "LSR_break_one_char");
    rchk(A_DATA, {24'h0, x}, "RBR_break_char");
    rchk(A_LSR, 32'h60, "LSR_break_no_second_char");
    x = 8'h3A; p_char(x); p_done();
    rchk(A_LSR, 32'h61, "LSR_after_break");
    rchk(A_DATA, {24'h0, x}, "RBR_after_break");
    // randomized
    repeat (20) begin
      rand_fmt(); set_div(1 + $urandom % 4);
      bad = 1'($urandom);
      x = $urandom; p_char(x, (bad ? F_BADSTOP : 0) | F_PHASE); p_done();
      if (bad) wait_cyc(16 * m_div * 2);
      rd(A_LSR, v); chk("LSR_rand_framing", bad ? 32'h69 : 32'h61, v);
      rchk(A_DATA, {24'h0, x & wmask(m_wl)}, "RBR_rand_framing");
      rchk(A_LSR, 32'h60, "LSR_rand_framing_end");
    end
    end_test();
  endtask

  // =========================================================== F7 interrupts
  task automatic t_irq_rx();
    logic [7:0] x;
    bit         en;
    int         code, n;
    begin_test("sr_uart_irq_rx_test");
    do_reset();
    set_lcr(8, 1, 0, 0); set_div(2);
    x = $urandom; p_char(x); p_done();
    chk("irq_masked", 0, irq); chk_iir(8'h01, "IIR_masked");
    wr(A_IER, 1); chk("irq_enabled", 1, irq); chk_iir(8'h04, "IIR_rda");
    wr(A_IER, 0); chk("irq_disabled", 0, irq); chk_iir(8'h01, "IIR_disabled");
    wr(A_IER, 1);
    rchk(A_DATA, {24'h0, x}, "RBR");
    chk("irq_after_read", 0, irq); chk_iir(8'h01, "IIR_after_read");
    set_fcr(8'h41);                             // trigger 2
    x = $urandom; p_char(x); rx_exp.push_back(x); p_done();
    chk("irq_level1_trig2", 0, irq);
    x = $urandom; p_char(x); rx_exp.push_back(x); p_done();
    chk("irq_level2_trig2", 1, irq); chk_iir(8'h04, "IIR_level2_trig2");
    rchk(A_DATA, {24'h0, rx_exp[0]}, "RBR_1"); void'(rx_exp.pop_front());
    chk("irq_level1_after_pop", 0, irq);
    read_rx("rx_trig2");
    // randomized: enable, trigger, number of characters
    repeat (12) begin
      en = 1'($urandom); code = $urandom % 4;
      set_fcr(8'(1 | (code << 6))); wr(A_IER, en);
      n = $urandom % 8;
      for (int i = 0; i < n; i++) begin x = $urandom; p_char(x); rx_exp.push_back(x); end
      p_done();
      chk($sformatf("irq_rand_en%0d_trig%0d_n%0d", en, m_trig, n), en && (n >= m_trig), irq);
      chk_iir((en && n >= m_trig) ? 8'h04 : 8'h01, "IIR_rand_rx");
      read_rx("rx_rand_irq");
    end
    end_test();
  endtask

  task automatic t_irq_thre();
    logic [7:0] c[$];
    logic [7:0] x;
    bit         en;
    begin_test("sr_uart_irq_thre_test");
    do_reset();
    wr(A_IER, 2);
    chk("irq_thre_reset", 1, irq);
    chk_iir(8'h02, "IIR_thre"); chk_iir(8'h02, "IIR_thre_reread_no_side_effect");
    set_lcr(8, 1, 0, 0); set_div(4); set_fcr(8'h01);
    c.delete(); repeat (3) begin x = $urandom; c.push_back(x); tx_exp.push_back(x); end
    tx_burst(c);
    chk("irq_fifo_not_empty", 0, irq); chk_iir(8'h01, "IIR_fifo_not_empty");
    wait_txn(3, 20000);
    if (txt0.size() == 3)
      chk_range("thre_irq_rise_vs_last_frame_start", txt0[2] - 4, txt0[2] + 4, irq_rise_cyc);
    chk_txq("tx_thre");
    chk_iir(8'h02, "IIR_thre_after_tx");
    wr(A_IER, 0); chk("irq_thre_masked", 0, irq); chk_iir(8'h01, "IIR_thre_masked");
    // holding register mode
    set_fcr(8'h00); wr(A_IER, 2);
    x = $urandom; wr(A_DATA, x); tx_exp.push_back(x);
    wait_cyc(16 * 4);
    chk("irq_holding_char_in_shifter", 1, irq);
    x = $urandom; wr(A_DATA, x); tx_exp.push_back(x);
    chk("irq_holding_full", 0, irq);
    wait_temt(); chk("irq_holding_end", 1, irq);
    chk_txq("tx_thre_holding");
    // randomized
    set_fcr(8'h01);
    repeat (10) begin
      en = 1'($urandom); wr(A_IER, {30'h0, en, 1'b0});
      c.delete(); repeat (2 + $urandom % 6) begin x = $urandom; c.push_back(x); tx_exp.push_back(x); end
      tx_burst(c);
      chk("irq_rand_thre_busy", 0, irq);
      wait_temt();
      chk("irq_rand_thre_idle", en, irq);
      chk_iir(en ? 8'h02 : 8'h01, "IIR_rand_thre");
      chk_txq("tx_rand_thre");
    end
    end_test();
  endtask

  task automatic t_irq_ls();
    logic [7:0] x;
    logic [2:0] ier;
    int         kind;
    begin_test("sr_uart_irq_ls_test");
    do_reset();
    set_lcr(8, 1, 1, 1); set_div(2); set_fcr(8'h01);
    wr(A_IER, 4);
    x = $urandom; p_char(x, F_BADPAR); p_done();
    chk("irq_pe", 1, irq); chk_iir(8'h06, "IIR_pe");
    rchk(A_LSR, 32'h65, "LSR_pe");
    chk("irq_after_lsr_read", 0, irq); chk_iir(8'h01, "IIR_after_lsr_read");
    rchk(A_DATA, {24'h0, x}, "RBR");
    x = $urandom; p_char(x, F_BADSTOP); p_done();
    chk_iir(8'h06, "IIR_fe"); rchk(A_LSR, 32'h69, "LSR_fe"); chk_iir(8'h01, "IIR_fe_cleared");
    rchk(A_DATA, {24'h0, x}, "RBR");
    for (int i = 0; i < 9; i++) begin x = $urandom; p_char(x); if (i < 8) rx_exp.push_back(x); end
    p_done();
    chk_iir(8'h06, "IIR_oe"); rchk(A_LSR, 32'h63, "LSR_oe"); chk_iir(8'h01, "IIR_oe_cleared");
    read_rx("rx_oe");
    wr(A_IER, 0);
    x = $urandom; p_char(x, F_BADPAR); p_done();
    chk("irq_ls_masked", 0, irq); chk_iir(8'h01, "IIR_ls_masked");
    wr(A_IER, 4); chk_iir(8'h06, "IIR_ls_unmasked");
    wr(A_IER, 5); chk_iir(8'h06, "IIR_ls_over_rda");
    rchk(A_LSR, 32'h65, "LSR"); chk_iir(8'h04, "IIR_rda_after_ls");
    rchk(A_DATA, {24'h0, x}, "RBR");
    // randomized error kinds and enables
    repeat (16) begin
      ier = 3'($urandom) & 3'b101; wr(A_IER, {29'h0, ier});
      kind = $urandom % 3;
      x = $urandom;
      p_char(x, kind == 0 ? F_BADPAR : kind == 1 ? F_BADSTOP : 32'h0); p_done();
      chk_iir(exp_iir(kind != 2, 1, 0, 1, ier), "IIR_rand_ls");
      rchk(A_LSR, kind == 0 ? 32'h65 : kind == 1 ? 32'h69 : 32'h61, "LSR_rand_ls");
      chk_iir(exp_iir(0, 1, 0, 1, ier), "IIR_rand_ls_after_lsr");
      rchk(A_DATA, {24'h0, x}, "RBR_rand_ls");
    end
    end_test();
  endtask

  // character-timeout helper: expects the irq rise 4 character times after t_ref
  task automatic cto_expect(input realtime t_ref, input int n0, input string sig);
    real ct;
    ct = 16.0 * nbits_frame() * m_div * 20.0;
    wait_rt(t_ref + 3.70 * 4.0 * ct / 4.0 * 1.0 + 0.0);    // 3.70 CT: must not have fired yet
    chk({sig, "_no_early_timeout"}, n0, irq_rise_n);
    wait_rt(t_ref + 4.40 * ct);
    chk({sig, "_timeout_fired"}, n0 + 1, irq_rise_n);
    chk_range({sig, "_timeout_delay_ns"}, longint'(3.75 * ct), longint'(4.25 * ct + 400.0),
              longint'(irq_rise_t - t_ref));
  endtask

  task automatic t_irq_timeout();
    logic [7:0]  x1, x2, x3;
    realtime     tr;
    real         ct;
    int          n0, n;
    begin_test("sr_uart_irq_timeout_test");
    do_reset();
    set_lcr(8, 1, 0, 0); set_div(2); set_fcr(8'h81); wr(A_IER, 1);     // trigger 4
    ct = 16.0 * nbits_frame() * m_div * 20.0;
    n0 = irq_rise_n;
    x1 = $urandom; p_char(x1); p_wait();
    chk("irq_below_trigger", 0, irq);
    cto_expect(stop_mid_last(), n0, "cto_first");
    chk_iir(8'h0C, "IIR_cto"); chk_iir(8'h0C, "IIR_cto_reread");
    // a new character clears the timeout and restarts it
    n0 = irq_rise_n;
    x2 = $urandom; p_char(x2); p_wait(); wait_cyc(4);
    chk("irq_cleared_by_new_char", 0, irq); chk_iir(8'h01, "IIR_after_new_char");
    cto_expect(stop_mid_last(), n0, "cto_after_new_char");
    // an RBR read clears it and restarts it
    rchk(A_DATA, {24'h0, x1}, "RBR_1");
    tr = $realtime;
    chk("irq_cleared_by_rbr_read", 0, irq);
    n0 = irq_rise_n;
    cto_expect(tr, n0, "cto_after_rbr_read");
    chk_iir(8'h0C, "IIR_cto_again");
    rchk(A_DATA, {24'h0, x2}, "RBR_2");
    n0 = irq_rise_n;
    wait_cyc(longint'(6.0 * ct / 20.0));
    chk("no_timeout_when_empty", n0, irq_rise_n); chk_iir(8'h01, "IIR_empty");
    // the timeout is a pending condition: masked by IER[0], shown when enabled
    wr(A_IER, 0);
    x3 = $urandom; p_char(x3); p_wait();
    wait_cyc(longint'(5.0 * ct / 20.0));
    chk("irq_cto_masked", 0, irq); chk_iir(8'h01, "IIR_cto_masked");
    wr(A_IER, 1); chk_iir(8'h0C, "IIR_cto_unmasked");
    rchk(A_DATA, {24'h0, x3}, "RBR_3");
    wr(A_IER, 0);
    // character time counts parity and stop bits: 5O2 = 9 bits
    set_lcr(5, 2, 1, 0); wr(A_IER, 1);
    n0 = irq_rise_n;
    x1 = $urandom; p_char(x1); p_wait();
    cto_expect(stop_mid_last(), n0, "cto_5O2");
    chk_iir(8'h0C, "IIR_cto_5O2");
    rchk(A_DATA, {24'h0, x1 & 8'h1F}, "RBR_5O2");
    // randomized formats, divisors, number of characters below the trigger
    repeat (4) begin
      wr(A_IER, 0);
      rand_fmt(); set_div(1 + $urandom % 3); set_fcr(8'hC1);           // trigger 6
      wr(A_IER, 1);
      n = 1 + $urandom % 5;
      n0 = irq_rise_n;
      for (int i = 0; i < n; i++) begin x1 = $urandom; p_char(x1); rx_exp.push_back(x1 & wmask(m_wl)); end
      p_wait();
      cto_expect(stop_mid_last(), n0, $sformatf("cto_rand_n%0d", n));
      chk_iir(8'h0C, "IIR_cto_rand");
      read_rx("rx_cto_rand");
      chk_iir(8'h01, "IIR_cto_rand_drained");
    end
    end_test();
  endtask

  task automatic t_iir_priority();
    logic [7:0]  c[$];
    logic [7:0]  x;
    logic [2:0]  ier;
    real         ct;
    int          lvl, op;
    bit          ls, oe;
    begin_test("sr_uart_iir_priority_test");
    do_reset();
    set_lcr(8, 1, 1, 1); set_div(2); set_fcr(8'h01); wr(A_IER, 7);
    chk_iir(8'h02, "IIR_thre_only");
    x = $urandom; p_char(x, F_BADPAR); p_done();
    chk_iir(8'h06, "IIR_ls_over_rda_over_thre");
    rchk(A_LSR, 32'h65, "LSR");
    chk_iir(8'h04, "IIR_rda_over_thre");
    rchk(A_DATA, {24'h0, x}, "RBR");
    chk_iir(8'h02, "IIR_thre_after_pop");
    c.delete(); repeat (3) begin x = $urandom; c.push_back(x); tx_exp.push_back(x); end
    tx_burst(c);
    chk_iir(8'h01, "IIR_none_while_tx_fifo_busy");
    wait_temt(); chk_txq("tx_prio");
    chk_iir(8'h02, "IIR_thre_after_tx");
    // character timeout over THR empty
    set_fcr(8'h81);
    ct = 16.0 * nbits_frame() * m_div * 20.0;
    x = $urandom; p_char(x); rx_exp.push_back(x); p_done();
    chk_iir(8'h02, "IIR_thre_before_timeout");
    wait_cyc(longint'(5.0 * ct / 20.0));
    chk_iir(8'h0C, "IIR_cto_over_thre");
    // received data over timeout / thre
    repeat (3) begin x = $urandom; p_char(x); rx_exp.push_back(x); end
    p_done();
    chk_iir(8'h04, "IIR_rda_level4");
    x = $urandom; p_char(x, F_BADPAR); rx_exp.push_back(x); p_done();
    chk_iir(8'h06, "IIR_ls_over_rda");
    wr(A_IER, 2); chk_iir(8'h02, "IIR_mask_only_thre");
    wr(A_IER, 0); chk_iir(8'h01, "IIR_all_masked");
    wr(A_IER, 1); chk_iir(8'h04, "IIR_mask_rda_only");
    wr(A_IER, 4); chk_iir(8'h06, "IIR_mask_ls_only");
    rchk(A_LSR, 32'h65, "LSR_pe");
    wr(A_IER, 7); chk_iir(8'h04, "IIR_rda_after_ls_clear");
    read_rx("rx_prio");
    chk_iir(8'h02, "IIR_thre_end");
    // randomized events against the interrupt model (no transmit: THR empty stays pending)
    set_fcr(8'h01);
    lvl = 0; ls = 0; oe = 0; ier = 3'b111; wr(A_IER, 7);
    repeat (40) begin
      op = $urandom % 5;
      case (op)
        0: begin x = $urandom; p_char(x); p_done(); if (lvl < 8) begin rx_exp.push_back(x); lvl++; end else oe = 1; end
        1: begin x = $urandom; p_char(x, F_BADPAR); p_done(); if (lvl < 8) begin ls = 1; rx_exp.push_back(x); lvl++; end else oe = 1; end
        2: begin rchk(A_LSR, {24'h0, 8'h60 | (ls ? 8'h04 : 8'h00) | (oe ? 8'h02 : 8'h00) | (lvl != 0 ? 8'h01 : 8'h00)}, "LSR_rand_prio_probe"); ls = 0; oe = 0; end
        3: if (lvl != 0) begin rchk(A_DATA, {24'h0, rx_exp[0]}, "RBR_rand_prio"); void'(rx_exp.pop_front()); lvl--; end
        default: begin ier = 3'($urandom); wr(A_IER, {29'h0, ier}); end
      endcase
      chk_iir(exp_iir(ls | oe, lvl != 0, 0, 1, ier), "IIR_rand_prio");
    end
    end_test();
  endtask

  // =========================================================== main
  initial begin
    void'($urandom(32'h5EED_0A27));
    wait_cyc(3);
    t_reg_reset();
    t_reg_access();
    t_dlab();
    t_unmapped();
    t_tx();
    t_tx_format();
    t_tx_fifo();
    t_rx();
    t_rx_format();
    t_loopback();
    t_rx_glitch();
    t_baud();
    t_max_baud();
    t_fifo();
    t_fifo_clear();
    t_overrun();
    t_parity_error();
    t_framing_error();
    t_irq_rx();
    t_irq_thre();
    t_irq_ls();
    t_irq_timeout();
    t_iir_priority();
    $display("INFO: ---- sr_uart test summary (%0d cycles) ----", cyc);
    foreach (results[i]) $display("INFO: %s", results[i]);
    if (nerr == 0) $display("PASS sr_uart_tb: %0d tests, %0d checks, 0 mismatches", results.size(), nchk);
    else $display("INFO: %0d mismatches in %0d checks", nerr, nchk);
    $finish;
  end
endmodule
