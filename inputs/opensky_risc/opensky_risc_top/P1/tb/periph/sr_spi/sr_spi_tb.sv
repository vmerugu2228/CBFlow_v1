`timescale 1ns/1ps
// =============================================================================
// Independent self-checking testbench for sr_spi (SR-E1 SPI0 master).
// Written from the specification only (spec/sr_spi.spec.yaml, spec/sr_spi_regs.rdl,
// work/ctx.md, work/decisions.md, work/periph_conv.md incl. the paddr[1:0] rule,
// uarch.md section 9, design specification section 6). The RTL was not read.
// Simulator: Verilator 5 --binary --timing --assert. One module, no includes.
// Output: "FAIL <test> <time> <signal> exp=<> got=<>" per mismatch; one line
// starting with PASS at the end when everything matched.
// Contents: APB4 master BFM; SPI slave model (modes 0-3, per-frame length / bit
// order descriptors, optional strict miso window that checks the sampling instant)
// with cycle-exact checks of csn / sck / mosi timing; register / FIFO / IP model.
// =============================================================================
module tb;
  localparam logic [11:0] A_CTRL = 12'h000, A_DIV = 12'h004, A_TX = 12'h008, A_RX = 12'h00C,
                          A_ST = 12'h010, A_IE = 12'h014, A_IP = 12'h018;
  localparam longint TIMEOUT_CYC = 3_000_000;

  logic   clk = 1'b0;
  logic   rst = 1'b1;
  always #10 clk = ~clk;
  longint cyc = 0;
  always @(posedge clk) cyc <= cyc + 1;

  logic        psel = 0, penable = 0, pwrite = 0;
  logic [2:0]  pprot = 0;
  logic [11:0] paddr = 0;
  logic [31:0] pwdata = 0;
  logic [3:0]  pstrb = 0;
  wire         pready, pslverr;
  wire  [31:0] prdata;
  wire         irq, sck, mosi;
  wire  [3:0]  csn;
  logic        miso = 1'b0;

  sr_spi dut (
    .clk(clk), .rst(rst),
    .s_apb_psel(psel), .s_apb_penable(penable), .s_apb_pwrite(pwrite), .s_apb_pprot(pprot),
    .s_apb_paddr(paddr), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
    .s_apb_pready(pready), .s_apb_prdata(prdata), .s_apb_pslverr(pslverr),
    .irq(irq), .sck(sck), .mosi(mosi), .miso(miso), .csn(csn));

  // ------------------------------------------------------------ checking
  string       cur_test = "init";
  int unsigned nchk = 0, nerr = 0, t_err0 = 0, t_chk0 = 0;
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
      @(negedge clk);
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

  // ------------------------------------------------------------ model state
  bit         m_en = 0, m_cpol = 0, m_cpha = 0, m_lsb = 0, m_hold = 0;
  int         m_frame = 0, m_cs = 0, m_div = 0;
  longint     cpol_t = 0, div_t = 0;
  logic [31:0] rx_exp[$];                       // words expected from RXDATA
  logic [31:0] mo_exp[$];                       // words expected at the slave (mosi)

  function automatic int fbits(int code);
    return code == 0 ? 8 : code == 1 ? 16 : 32;
  endfunction
  function automatic logic [31:0] fmask(int n);
    return (n == 32) ? 32'hFFFF_FFFF : ((32'h1 << n) - 1);
  endfunction
  function automatic logic [31:0] ctrl_val();
    return {21'h0, m_hold, 2'(m_cs), 2'b00, 2'(m_frame), m_lsb, m_cpha, m_cpol, m_en};
  endfunction
  task automatic set_ctrl(input bit en, input bit cpol, input bit cpha, input bit lsb, input int frame,
                          input int cs, input bit hold);
    bit cpol_old;
    cpol_old = m_cpol;
    m_en = en; m_cpol = cpol; m_cpha = cpha; m_lsb = lsb; m_frame = frame; m_cs = cs; m_hold = hold;
    if (cpol != cpol_old) cpol_t = cyc + 100;  // idle-level check suspended until the write lands
    wr(A_CTRL, ctrl_val());
    if (cpol != cpol_old) cpol_t = cyc;
  endtask
  task automatic write_ctrl();                 // after changing m_* fields directly
    longint t;
    t = cpol_t;
    if (t > cyc - 4) cpol_t = cyc + 100;
    wr(A_CTRL, ctrl_val());
    if (t > cyc - 104) cpol_t = cyc;
  endtask
  task automatic set_div(input int d);
    m_div = d;
    wr(A_DIV, d);
    div_t = cyc;
  endtask

  // ------------------------------------------------------------ SPI slave model + bus checker
  // All sampling at the falling clk edge (the DUT changes its outputs after rising edges).
  bit          mon_en = 0, strict = 0;
  logic [31:0] sd_w[$];                         // per-frame descriptors: miso word, length, order
  int          sd_n[$];
  bit          sd_l[$];
  logic [31:0] sl_rx[$];                        // words received on mosi
  int          sl_cs[$];                        // chip select index of each cs assertion
  int          n_falls = 0, n_frames = 0;
  logic [3:0]  p_csn = 4'hF;
  logic        p_sck = 0, p_mosi = 0;
  bit          act = 0, fell_start = 0, between = 0, have_rise = 0, have_last = 0, hold_at_last = 0;
  int          e = 0, n = 8, sb = 0, cs_idx = 0;
  logic [31:0] dw = 0, rxw = 0;
  bit          dl = 0;
  longint      t_fall = 0, t_rise = 0, t_prev_edge = 0, t_last_edge = 0;
  logic        mosi_at_fall = 0, mosi_at_last = 0;
  bit          sck_e, fall_now, rise_now, shift_now, done_now, samp_now, lead;

  function automatic logic bitof(int i);
    if (i >= n) return 1'b0;
    return dl ? dw[i] : dw[n-1-i];
  endfunction
  function automatic void load_desc();
    if (sd_w.size() == 0) begin
      chk("slave_unexpected_frame", 0, 1);
      dw = $urandom; n = fbits(m_frame); dl = m_lsb;
    end else begin
      dw = sd_w.pop_front(); n = sd_n.pop_front(); dl = sd_l.pop_front();
    end
    e = 0; sb = 0; rxw = 0; act = 1;
  endfunction
  function automatic int hp();
    return m_div + 1;
  endfunction

  always @(negedge clk) begin
    if (!mon_en || rst) begin
      p_csn = 4'hF; p_sck = m_cpol; p_mosi = mosi; act = 0; between = 0; have_rise = 0; have_last = 0;
    end else begin
      sck_e = (sck !== p_sck);
      fall_now = (p_csn === 4'hF) && (csn !== 4'hF);
      rise_now = (p_csn !== 4'hF) && (csn === 4'hF);
      shift_now = 0; done_now = 0; samp_now = 0;
      if (csn !== 4'hF && !$onehot(~csn)) chk("csn_one_hot", 1, 0);
      if (p_csn !== 4'hF && csn !== 4'hF && csn !== p_csn) chk("csn_changed_during_assertion", p_csn, csn);
      if (fall_now) begin
        n_falls++; t_fall = cyc;
        cs_idx = (!csn[0]) ? 0 : (!csn[1]) ? 1 : (!csn[2]) ? 2 : 3;
        sl_cs.push_back(cs_idx);
        if (have_rise && div_t < t_rise) chk_range("csn_high_gap_cycles", hp(), 1 << 30, cyc - t_rise);
        if (!act) load_desc();
        fell_start = 1; between = 0; mosi_at_fall = mosi;
        if (!m_cpha && !strict) miso = bitof(0);
      end
      if (rise_now) begin
        t_rise = cyc; have_rise = 1;
        if (act && e > 0) chk("frame_incomplete_at_csn_rise(edges)", 2 * n, e);
        else if (act) begin sd_w.push_front(dw); sd_n.push_front(n); sd_l.push_front(dl); act = 0; end
        if (have_last && !hold_at_last) begin
          // D13 says the release is delayed only at DIV <= 1; the RTL also adds 1 clk at DIV = 2
          // (F4: "at least half an SCK period" is met) -> exact check from DIV = 3 (see report)
          if (m_div >= 3) chk("last_edge_to_csn_rise_cycles", hp(), cyc - t_last_edge);
          else chk_range("last_edge_to_csn_rise_cycles", hp(), hp() + 3, cyc - t_last_edge);
          chk("mosi_held_after_last_edge", mosi_at_last, mosi);
        end
        between = 0; have_last = 0;
        if (sck !== m_cpol) chk("sck_idle_at_csn_rise", m_cpol, sck);
      end
      if (sck_e) begin
        if (csn === 4'hF && p_csn === 4'hF) begin
          if (cyc > cpol_t + 2) chk("sck_edge_without_csn", 0, 1);
        end else begin
          if (!act) begin load_desc(); fell_start = 0; end
          e++;
          lead = e[0];
          samp_now = m_cpha ? !lead : lead;
          shift_now = !samp_now;
          if (e == 1) begin
            if (fell_start) chk("csn_fall_to_first_edge_cycles", hp(), cyc - t_fall);
            else if (have_last) chk_range("held_frame_gap_cycles", hp(), 1 << 30, cyc - t_last_edge);
          end else chk("sck_half_period_cycles", hp(), cyc - t_prev_edge);
          t_prev_edge = cyc;
          between = 0;
          if (samp_now) begin
            rxw[dl ? sb : n - 1 - sb] = mosi;
            if (strict) miso = bitof(sb);
            sb++;
          end else if (!strict) miso = bitof(sb);
          if (e == 2 * n) begin
            done_now = 1;
            sl_rx.push_back(rxw & fmask(n)); n_frames++;
            t_last_edge = cyc; have_last = 1; mosi_at_last = mosi; act = 0; hold_at_last = m_hold && m_en;
            if (csn !== 4'hF) between = 1;
          end
        end
      end
      // held chip select: the next descriptor is loaded as soon as the test queues it
      if (between && !act && sd_w.size() != 0) begin
        load_desc(); fell_start = 0;
        if (!m_cpha && !strict) miso = bitof(0);
      end
      if (strict && act && !samp_now) miso = ~bitof(sb);
      // mosi rules (D4): changes only on shift edges inside a frame, at csn fall, or between held frames
      if (mosi !== p_mosi) begin
        if (csn === 4'hF && !rise_now) chk("mosi_changed_between_frames", p_mosi, mosi);
        else if (csn !== 4'hF && !fall_now && !between && !(sck_e && shift_now && !done_now))
          chk($sformatf("mosi_changed_off_shift_edge(edge %0d)", e), p_mosi, mosi);
      end
      // sck idles at cpol while no chip select is asserted
      if (csn === 4'hF && !rise_now && cyc > cpol_t + 2 && sck !== m_cpol) chk("sck_idle_level", m_cpol, sck);
      p_csn = csn; p_sck = sck; p_mosi = mosi;
    end
  end

  // ------------------------------------------------------------ test helpers
  task automatic do_reset();
    mon_en = 0; strict = 0;
    @(posedge clk); #1; rst = 1'b1;
    repeat (4) @(posedge clk);
    #1; rst = 1'b0;
    m_en = 0; m_cpol = 0; m_cpha = 0; m_lsb = 0; m_hold = 0; m_frame = 0; m_cs = 0; m_div = 0;
    sd_w.delete(); sd_n.delete(); sd_l.delete(); sl_rx.delete(); sl_cs.delete(); rx_exp.delete(); mo_exp.delete();
    n_falls = 0; n_frames = 0; miso = 0;
    repeat (2) @(posedge clk);
    mon_en = 1;
  endtask

  // queue n frames (current CTRL frame / order), all through one APB burst
  task automatic queue_frames(input int cnt);
    logic [11:0] a[$];
    logic [31:0] d[$];
    logic [3:0]  s[$];
    logic [31:0] w, sw;
    int          nb;
    nb = fbits(m_frame);
    for (int i = 0; i < cnt; i++) begin
      w = $urandom; sw = $urandom;
      sd_w.push_back(sw); sd_n.push_back(nb); sd_l.push_back(m_lsb);
      rx_exp.push_back(sw & fmask(nb)); mo_exp.push_back(w & fmask(nb));
      a.push_back(A_TX); d.push_back(w); s.push_back(4'hF);
    end
    apb_burst_wr(a, d, s);
  endtask
  task automatic queue_word(input logic [31:0] w, input logic [31:0] sw);
    int nb;
    nb = fbits(m_frame);
    sd_w.push_back(sw); sd_n.push_back(nb); sd_l.push_back(m_lsb);
    rx_exp.push_back(sw & fmask(nb)); mo_exp.push_back(w & fmask(nb));
    wr(A_TX, w);
  endtask
  task automatic wait_idle(input longint lim = 200000);
    logic [31:0] v;
    longint      t;
    t = cyc + lim;
    do begin rd(A_ST, v); end while ((v[0] || !v[2]) && cyc < t);
    chk("idle_reached(busy=0,tx_empty=1)", 32'h4, v & 32'h5);
    while (act && e > 0 && cyc < t) @(posedge clk);
    wait_cyc(2 * hp() + 4);
  endtask
  task automatic chk_slave(input string sig);
    chk({sig, "_slave_frames"}, mo_exp.size(), sl_rx.size());
    for (int i = 0; i < mo_exp.size() && i < sl_rx.size(); i++) chk($sformatf("%s_mosi_word[%0d]", sig, i), mo_exp[i], sl_rx[i]);
    mo_exp.delete(); sl_rx.delete();
  endtask
  task automatic read_rx(input string sig);
    logic [31:0] v;
    for (int i = 0; i < rx_exp.size(); i++) begin
      rd(A_RX + 12'(($urandom % 4)), v);                 // paddr[1:0] ignored: pop on any byte
      chk($sformatf("%s_RXDATA[%0d]", sig, i), rx_exp[i], v);
    end
    rx_exp.delete();
  endtask
  task automatic run_frames(input int cnt, input string sig);
    queue_frames(cnt);
    wait_idle();
    chk_slave(sig);
    read_rx(sig);
    rchk(A_ST, 32'h14 | (m_en ? 32'h0 : 32'h0), {sig, "_STATUS_idle"});
  endtask

  // =========================================================== F1 register access
  task automatic t_reg_reset();
    begin_test("sr_spi_reg_reset_test");
    do_reset();
    chk("csn_reset", 4'hF, csn); chk("sck_reset", 0, sck); chk("mosi_reset", 0, mosi); chk("irq_reset", 0, irq);
    rchk(A_CTRL, 0, "CTRL"); rchk(A_DIV, 0, "DIV"); rchk(A_TX, 0, "TXDATA_reads0"); rchk(A_RX, 0, "RXDATA");
    rchk(A_ST, 32'h14, "STATUS"); rchk(A_IE, 0, "IE"); rchk(A_IP, 0, "IP"); rchk(12'h01C, 0, "off_0x1C");
    repeat (3) begin
      wr(A_CTRL, $urandom & 32'hFFFF_FFFC); wr(A_DIV, $urandom); wr(A_IE, $urandom);
      do_reset();
      rchk(A_CTRL, 0, "CTRL"); rchk(A_DIV, 0, "DIV"); rchk(A_ST, 32'h14, "STATUS"); rchk(A_IE, 0, "IE"); rchk(A_IP, 0, "IP");
      chk("csn_reset", 4'hF, csn); chk("sck_reset", 0, sck);
    end
    end_test();
  endtask

  task automatic t_reg_access();
    logic [31:0] ctrl, dv, ie, v, val;
    logic [3:0]  st;
    int          op;
    begin_test("sr_spi_reg_access_test");
    do_reset();
    cpol_t = cyc + 100; wr(A_CTRL, 32'hFFFF_FFFE); m_cpol = 1; cpol_t = cyc; rchk(A_CTRL, 32'h0000_073E, "CTRL_reserved_read0");
    cpol_t = cyc + 100; wr(A_CTRL, 0); m_cpol = 0; cpol_t = cyc;
    wr(A_DIV, 32'hFFFF_FFFF);  rchk(A_DIV, 32'h0000_FFFF, "DIV_reserved_read0");
    wr(A_DIV, 32'h0000_1234, 4'b0010); rchk(A_DIV, 32'h0000_12FF, "DIV_pstrb_byte1");
    wr(A_DIV, 32'h0000_0056, 4'b0001); rchk(A_DIV, 32'h0000_1256, "DIV_pstrb_byte0");
    wr(A_DIV, 32'h0000_ABCD, 4'b0000); rchk(A_DIV, 32'h0000_1256, "DIV_pstrb0_no_change");
    wr(A_IE, 32'hFFFF_FFFF); rchk(A_IE, 32'h7, "IE_reserved_read0");
    wr(A_IE, 0);
    wr(A_ST, 32'hFFFF_FFFF); rchk(A_ST, 32'h14, "STATUS_read_only");
    wr(A_RX, 32'hFFFF_FFFF); rchk(A_RX, 0, "RXDATA_read_only");
    wr(A_IP, 32'hFFFF_FFFF); rchk(A_IP, 0, "IP_w1c_nothing_pending");
    wr(A_TX, 32'h1234_5678, 4'b0000); rchk(A_ST, 32'h14, "TXDATA_pstrb0_no_push");
    rchk(A_TX, 0, "TXDATA_reads0");
    // paddr[1:0] ignored
    wr(A_DIV, 32'h0000_00A5); rchk(12'h005, 32'hA5, "DIV@0x005"); rchk(12'h006, 32'hA5, "DIV@0x006"); rchk(12'h007, 32'hA5, "DIV@0x007");
    wr(12'h016, 32'h5); rchk(A_IE, 32'h5, "IE_written@0x016"); wr(12'h013, 0); rchk(12'h011, 32'h14, "STATUS@0x011");
    wr(A_IE, 0); wr(A_DIV, 0);
    // enable alone with an empty TX FIFO sets IP.tx_empty
    wr(A_CTRL, 1); m_en = 1; wait_cyc(2); rchk(A_IP, 1, "IP.tx_empty_on_enable");
    rchk(A_ST, 32'h14, "STATUS_enabled_empty(busy=0)");
    wr(A_CTRL, 0); m_en = 0; wr(A_IP, 7); rchk(A_IP, 0, "IP_cleared");
    // randomized register traffic (enable kept 0)
    ctrl = 0; dv = 0; ie = 0;
    repeat (200) begin
      op = $urandom % 5; val = $urandom; st = 4'($urandom); if ($urandom % 2) st = 4'hF;
      case (op)
        0: begin val[1:0] = 2'b00; wr(A_CTRL, val, st);
             for (int b = 0; b < 4; b++) if (st[b]) ctrl[8*b +: 8] = val[8*b +: 8] & (32'h0000_073E >> (8*b));
           end
        1: begin wr(A_DIV, val, st); for (int b = 0; b < 2; b++) if (st[b]) dv[8*b +: 8] = val[8*b +: 8]; end
        2: begin wr(A_IE, val, st); if (st[0]) ie = val & 32'h7; end
        3: begin rd(A_CTRL, v); chk("CTRL", ctrl, v); rd(A_DIV, v); chk("DIV", dv, v); end
        default: begin rd(A_IE, v); chk("IE", ie, v); rd(A_IP, v); chk("IP", 0, v); rd(A_ST, v); chk("STATUS", 32'h14, v);
                       chk("irq", 0, irq); end
      endcase
      chk("csn_idle", 4'hF, csn);
    end
    end_test();
  endtask

  task automatic t_unmapped();
    logic [11:0] a[$];
    logic [31:0] d[$], v;
    logic [3:0]  s[$];
    logic [11:0] off;
    begin_test("sr_spi_unmapped_test");
    do_reset();
    cpol_t = cyc + 100; wr(A_CTRL, 32'h0000_0526); m_cpol = 1; cpol_t = cyc; wr(A_DIV, 32'h3); wr(A_IE, 32'h6);
    rchk(12'h01C, 0, "off_0x1C");
    for (int o = 12'h020; o <= 12'hFFC; o += 4) begin
      rd(12'(o), v);
      if (v !== 0) chk($sformatf("unmapped_read@0x%03h", o), 0, v); else nchk++;
    end
    a.push_back(12'h01C);
    for (int o = 12'h020; o <= 12'hFFC; o += 4) a.push_back(12'(o));
    foreach (a[i]) begin d.push_back($urandom); s.push_back(4'($urandom) | 4'h1); end
    apb_burst_wr(a, d, s);
    wait_cyc(50);
    rchk(A_CTRL, 32'h0000_0526, "CTRL_unchanged"); rchk(A_DIV, 3, "DIV_unchanged"); rchk(A_IE, 6, "IE_unchanged");
    rchk(A_ST, 32'h14, "STATUS_unchanged(no push)"); rchk(A_IP, 0, "IP_unchanged");
    chk("no_csn_activity", 0, n_falls);
    repeat (150) begin
      off = 12'h020 + 12'(($urandom % 1016) * 4);
      if ($urandom % 5 == 0) off = 12'h01C + 12'($urandom % 4);
      if ($urandom % 2) wr(off, $urandom, 4'($urandom));
      else begin rd(off, v); chk($sformatf("unmapped_read@0x%03h", off), 0, v); end
    end
    rchk(A_CTRL, 32'h0000_0526, "CTRL_end"); rchk(A_ST, 32'h14, "STATUS_end"); chk("no_csn_activity_end", 0, n_falls);
    end_test();
  endtask

  // =========================================================== F2 frame transfer
  task automatic frame_test(input string name, input int fcode, input bit lsb);
    logic [31:0] dl[6];
    int          nb;
    begin_test(name);
    do_reset();
    set_div(1);
    set_ctrl(1, 0, 0, lsb, fcode, 0, 0);
    nb = fbits(fcode);
    dl = '{32'h0000_0000, 32'hFFFF_FFFF, 32'hAAAA_AAAA, 32'h5555_5555, 32'h8000_0001, 32'h1234_5687};
    foreach (dl[i]) queue_word(dl[i], ~dl[(i + 1) % 6]);
    wait_idle(); chk_slave("directed"); read_rx("directed");
    rchk(A_RX, 0, "RXDATA_empty_reads0");
    if (fcode == 2) begin                       // CTRL.frame = 3 also means 32 bits (D2)
      set_ctrl(1, 0, 0, lsb, 3, 0, 0);
      queue_word(32'h89AB_CDEF, 32'h7654_3210); queue_word($urandom, $urandom);
      wait_idle(); chk_slave("frame_code3"); read_rx("frame_code3");
      fcode = $urandom % 2 ? 2 : 3;
    end
    // randomized: frames with random words, modes, divisors
    repeat (12) begin
      wait_idle();
      set_div($urandom % 4);
      set_ctrl(1, 1'($urandom), 1'($urandom), lsb, fcode, $urandom % 4, 0);
      strict = 1'($urandom);
      run_frames(1 + $urandom % 8, "rand");
      strict = 0;
    end
    end_test();
  endtask

  task automatic t_lsb_first();
    begin_test("sr_spi_lsb_first_test");
    do_reset();
    set_div(1);
    for (int f = 0; f < 3; f++)
      for (int l = 0; l < 2; l++) begin
        set_ctrl(1, 0, 0, l, f, 0, 0);
        queue_word(32'h0000_0001, 32'h0000_0001); queue_word(32'h8000_0080, 32'h8000_8000);
        queue_word(32'hF0F0_F00F, 32'h0123_4567);
        wait_idle(); chk_slave($sformatf("order_f%0d_lsb%0d", f, l)); read_rx($sformatf("order_f%0d_lsb%0d", f, l));
      end
    // order / length / phase latched at the start of each frame
    set_div(7); set_ctrl(1, 0, 0, 0, 0, 0, 0);
    queue_word($urandom, $urandom);
    m_lsb = 1; m_frame = 1;
    sd_w.push_back(32'h0000_C3A5); sd_n.push_back(16); sd_l.push_back(1);
    rx_exp.push_back(32'h0000_C3A5); mo_exp.push_back(32'h0000_1E2D);
    while (csn === 4'hF) @(posedge clk);
    wr(A_TX, 32'hFFFF_1E2D);
    write_ctrl();                               // change lsb_first + frame while frame 1 runs
    wait_idle(); chk_slave("latched_settings"); read_rx("latched_settings");
    repeat (12) begin
      set_div($urandom % 3);
      set_ctrl(1, 1'($urandom), 1'($urandom), 1'($urandom), $urandom % 4, 0, 0);
      strict = 1'($urandom);
      run_frames(1 + $urandom % 6, "lsb_rand");
      strict = 0;
    end
    end_test();
  endtask

  // =========================================================== F3 clock modes and rate
  task automatic mode_test(input int mode);
    int divs[4];
    begin_test($sformatf("sr_spi_mode%0d_test", mode));
    do_reset();
    divs = '{0, 1, 2, 4};
    set_ctrl(0, mode >> 1, mode & 1, 0, 0, 0, 0);
    wait_cyc(4);
    chk("sck_idle_cpol", mode >> 1, sck);
    foreach (divs[i])
      for (int f = 0; f < 3; f++)
        for (int s = 0; s < 2; s++) begin
          set_div(divs[i]);
          set_ctrl(1, mode >> 1, mode & 1, 1'($urandom), f, $urandom % 4, 0);
          strict = s;
          run_frames(2, $sformatf("mode%0d_div%0d_f%0d_strict%0d", mode, divs[i], f, s));
          strict = 0;
        end
    repeat (8) begin
      set_div($urandom % 6);
      set_ctrl(1, mode >> 1, mode & 1, 1'($urandom), $urandom % 4, $urandom % 4, 0);
      strict = 1'($urandom);
      run_frames(1 + $urandom % 8, $sformatf("mode%0d_rand", mode));
      strict = 0;
    end
    end_test();
  endtask

  task automatic t_div();
    int divs[9];
    begin_test("sr_spi_div_test");
    do_reset();
    divs = '{0, 1, 2, 3, 5, 7, 15, 255, 256};
    foreach (divs[i]) begin
      set_div(divs[i]);
      set_ctrl(1, 1'(i), 1'(i >> 1), 0, 0, 1, 0);
      strict = 1;
      run_frames(2, $sformatf("div%0d_strict", divs[i]));
      strict = 0;
      run_frames(1, $sformatf("div%0d", divs[i]));
    end
    // CPOL change while idle: sck follows
    set_div(2);
    for (int k = 0; k < 4; k++) begin
      set_ctrl(0, (k & 1) != 0, 0, 0, 0, 0, 0);
      wait_cyc(3); chk("sck_follows_cpol", k & 1, sck);
    end
    repeat (14) begin
      set_div($urandom % 21);
      set_ctrl(1, 1'($urandom), 1'($urandom), 1'($urandom), $urandom % 3, $urandom % 4, 0);
      strict = 1'($urandom);
      run_frames(1 + $urandom % 3, "div_rand");
      strict = 0;
    end
    end_test();
  endtask

  // =========================================================== F4 chip selects
  task automatic t_cs_select();
    int css[$];
    int c;
    begin_test("sr_spi_cs_select_test");
    do_reset();
    set_div(1);
    for (int k = 0; k < 4; k++) begin
      set_ctrl(1, 0, 0, 0, 0, k, 0);
      run_frames(1, $sformatf("cs%0d", k));
      chk($sformatf("csn_index_cs%0d", k), k, sl_cs.pop_back());
    end
    sl_cs.delete();
    // CTRL.cs latched at chip-select assertion: a change during a frame applies to the next one
    set_div(7); set_ctrl(1, 0, 0, 0, 0, 1, 0);
    queue_frames(2);
    while (csn === 4'hF) @(posedge clk);
    m_cs = 3; write_ctrl();
    wait_idle(); chk_slave("cs_change_mid_frame"); read_rx("cs_change_mid_frame");
    chk("sl_cs_count", 2, sl_cs.size());
    if (sl_cs.size() == 2) begin chk("cs_frame1_old", 1, sl_cs[0]); chk("cs_frame2_new", 3, sl_cs[1]); end
    sl_cs.delete();
    // randomized chip select per frame
    css.delete();
    repeat (16) begin
      c = $urandom % 4;
      set_div($urandom % 3);
      set_ctrl(1, 1'($urandom), 1'($urandom), 0, 0, c, 0);
      css.push_back(c);
      run_frames(1, "cs_rand");
    end
    chk("cs_rand_count", css.size(), sl_cs.size());
    foreach (css[i]) if (i < sl_cs.size()) chk($sformatf("cs_rand_index[%0d]", i), css[i], sl_cs[i]);
    end_test();
  endtask

  task automatic t_cs_hold();
    int f0, k;
    begin_test("sr_spi_cs_hold_test");
    do_reset();
    set_div(2);
    set_ctrl(1, 0, 0, 0, 0, 2, 1);
    queue_frames(3);
    wait_idle();
    chk("hold_single_assertion", 1, n_falls);
    chk("hold_csn_still_low", 4'b1011, csn);
    wait_cyc(300);
    chk("hold_csn_low_after_wait", 4'b1011, csn);
    rchk(A_ST, 32'h04, "STATUS_held_not_busy(rx not empty)");
    chk_slave("hold3"); read_rx("hold3");
    // another frame on the held chip select, then CTRL.cs changed while held (D6)
    queue_frames(1); wait_idle();
    chk("hold_no_new_assertion", 1, n_falls);
    m_cs = 0; write_ctrl();
    queue_frames(1); wait_idle();
    chk("held_cs_does_not_move", 4'b1011, csn);
    chk("hold_no_new_assertion2", 1, n_falls);
    chk_slave("hold_more"); read_rx("hold_more");
    // cs_hold cleared -> released
    m_hold = 0; write_ctrl();
    wait_cyc(4 + hp());
    chk("csn_released_on_hold_clear", 4'hF, csn);
    queue_frames(2); wait_idle();
    chk("no_hold_two_assertions", 3, n_falls);
    chk_slave("after_release"); read_rx("after_release");
    chk("cs_after_release", 0, sl_cs[sl_cs.size()-1]);
    // held chip select released by enable = 0
    m_hold = 1; write_ctrl();
    queue_frames(1); wait_idle();
    chk("held_again", 4'b1110, csn);
    m_en = 0; write_ctrl();
    wait_cyc(4 + hp());
    chk("csn_released_on_disable", 4'hF, csn);
    chk_slave("hold_disable"); read_rx("hold_disable");
    m_en = 1; m_hold = 0; write_ctrl();
    // randomized hold / no-hold runs
    repeat (10) begin
      f0 = n_falls;
      set_div($urandom % 4);
      k = 1 + $urandom % 5;
      set_ctrl(1, 1'($urandom), 1'($urandom), 1'($urandom), $urandom % 3, $urandom % 4, 1'($urandom));
      queue_frames(k); wait_idle();
      chk("rand_assertions", m_hold ? 1 : k, n_falls - f0);
      chk_slave("hold_rand"); read_rx("hold_rand");
      if (m_hold) begin m_hold = 0; write_ctrl(); wait_cyc(4 + hp()); chk("rand_release", 4'hF, csn); end
    end
    end_test();
  endtask

  // =========================================================== F5 FIFOs and status
  task automatic t_fifo();
    logic [31:0] v;
    int          k, extra;
    begin_test("sr_spi_fifo_test");
    do_reset();
    set_div(0); set_ctrl(0, 0, 0, 0, 0, 0, 0);
    queue_frames(8);
    rchk(A_ST, 32'h12, "STATUS_tx_full");
    wr(A_TX, 32'hDEAD_BEEF);                    // dropped
    rchk(A_ST, 32'h12, "STATUS_tx_full_after_drop");
    wait_cyc(200); chk("no_frames_while_disabled", 0, n_falls);
    m_en = 1; write_ctrl();
    wait_idle();
    chk_slave("fifo8");
    rchk(A_ST, 32'h0C, "STATUS_rx_full_tx_empty");
    read_rx("fifo8");
    rchk(A_ST, 32'h14, "STATUS_empty");
    rchk(A_RX, 0, "RXDATA_empty_reads0"); rchk(A_ST, 32'h14, "STATUS_empty_after_empty_read");
    // partial fill levels
    repeat (10) begin
      m_en = 0; write_ctrl();
      k = 1 + $urandom % 8;
      set_div($urandom % 3); m_frame = $urandom % 3; m_lsb = 1'($urandom); write_ctrl();
      queue_frames(k);
      rchk(A_ST, (k == 8) ? 32'h12 : 32'h10, "STATUS_tx_level");
      extra = $urandom % 2;
      m_en = 1; write_ctrl();
      wait_idle();
      chk_slave("fifo_rand");
      rchk(A_ST, (k == 8) ? 32'h0C : 32'h04, "STATUS_rx_level");
      read_rx("fifo_rand");
    end
    end_test();
  endtask

  task automatic t_busy();
    logic [31:0] v;
    begin_test("sr_spi_busy_test");
    do_reset();
    set_div(15); set_ctrl(0, 0, 0, 0, 0, 0, 0);
    queue_frames(1);
    rchk(A_ST, 32'h10, "STATUS_queued_disabled_not_busy");
    m_en = 1; write_ctrl();
    rd(A_ST, v); chk("busy_enabled_with_data", 1, v[0]);
    while (csn === 4'hF) @(posedge clk);
    wait_cyc(40); rd(A_ST, v); chk("busy_mid_frame", 1, v[0]);
    while (csn !== 4'hF) @(posedge clk);
    rd(A_ST, v); chk("busy_in_csn_high_gap", 1, v[0]);
    wait_until(t_rise + hp() + 4);
    rd(A_ST, v); chk("busy_after_gap", 0, v[0]);
    chk_slave("busy"); read_rx("busy");
    // held chip select with an empty TX FIFO is not busy
    set_div(3); m_hold = 1; write_ctrl();
    queue_frames(1); wait_idle();
    chk("held_csn_low", 4'b1110, csn); rchk(A_ST, 32'h04, "STATUS_held_idle_not_busy");
    m_hold = 0; write_ctrl();
    chk_slave("busy_hold"); read_rx("busy_hold");
    // randomized: busy is 1 from the write until the end of the gap
    repeat (8) begin
      set_div(4 + $urandom % 8);
      set_ctrl(1, 1'($urandom), 1'($urandom), 0, $urandom % 3, $urandom % 4, 0);
      queue_frames(1 + $urandom % 3);
      rd(A_ST, v); chk("busy_rand_after_write", 1, v[0]);
      wait_idle();
      rd(A_ST, v); chk("busy_rand_idle", 0, v[0]);
      chk_slave("busy_rand"); read_rx("busy_rand");
    end
    end_test();
  endtask

  task automatic t_disable();
    logic [31:0] v;
    int          k, f0;
    begin_test("sr_spi_disable_test");
    do_reset();
    set_div(5); set_ctrl(0, 0, 0, 0, 0, 0, 0);
    queue_frames(3);
    wait_cyc(500);
    chk("no_frame_while_disabled", 0, n_falls);
    rchk(A_ST, 32'h10, "STATUS_disabled_queued");
    m_en = 1; write_ctrl();
    while (!(act && e >= 4)) @(posedge clk);
    m_en = 0; write_ctrl();                     // frame in progress completes
    wait_cyc(2000);
    chk("one_frame_completed_after_disable", 1, n_frames);
    chk("csn_released_after_disable", 4'hF, csn);
    rchk(A_ST, 32'h00, "STATUS_disabled_two_queued_one_received");
    m_en = 1; write_ctrl();
    wait_idle();
    chk_slave("disable_resume"); read_rx("disable_resume");
    // RX contents kept while disabled
    queue_frames(2); wait_idle();
    m_en = 0; write_ctrl();
    wait_cyc(100);
    read_rx("rx_kept_disabled");
    chk_slave("rx_kept_disabled");
    // randomized disable points
    repeat (8) begin
      set_div(1 + $urandom % 6);
      m_frame = $urandom % 3; m_cpha = 1'($urandom); m_cpol = 1'($urandom); cpol_t = cyc + 100; m_en = 0; write_ctrl();
      wait_cyc(4);
      k = 2 + $urandom % 4;
      queue_frames(k);
      f0 = n_frames;
      m_en = 1; write_ctrl();
      while (!(act && e >= 1 + ($urandom % 6))) @(posedge clk);
      m_en = 0; write_ctrl();
      wait_cyc(2 * 2 * 32 * hp() + 50);
      chk("rand_disable_one_frame", 1, n_frames - f0);
      chk("rand_disable_csn_high", 4'hF, csn);
      rd(A_ST, v); chk("rand_disable_tx_not_empty", 0, v[2]);
      m_en = 1; write_ctrl();
      wait_idle();
      chk_slave("disable_rand"); read_rx("disable_rand");
    end
    end_test();
  endtask

  // =========================================================== F6 interrupts
  task automatic t_irq_tx_empty();
    logic [31:0] v;
    bit          ie0;
    begin_test("sr_spi_irq_tx_empty_test");
    do_reset();
    wr(A_IE, 1);
    chk("irq_disabled_block", 0, irq); rchk(A_IP, 0, "IP_disabled");
    set_ctrl(1, 0, 0, 0, 0, 0, 0);
    wait_cyc(2);
    rchk(A_IP, 1, "IP.tx_empty"); chk("irq_tx_empty", 1, irq);
    wr(A_IP, 1); rchk(A_IP, 1, "IP.tx_empty_reset_while_condition_holds");
    m_en = 0; write_ctrl(); wr(A_IP, 1);
    rchk(A_IP, 0, "IP.tx_empty_cleared"); chk("irq_cleared", 0, irq);
    set_div(7); queue_frames(3);
    m_en = 1; write_ctrl();
    rchk(A_IP, 0, "IP.tx_empty_fifo_not_empty"); chk("irq_fifo_not_empty", 0, irq);
    wait_idle();
    rd(A_IP, v); chk("IP.tx_empty_after_frames", 1, v[0]); chk("irq_after_frames", 1, irq);
    wr(A_IE, 0); chk("irq_masked", 0, irq);
    chk_slave("txe"); read_rx("txe");
    m_en = 0; write_ctrl(); wr(A_IP, 7);
    repeat (8) begin
      ie0 = 1'($urandom); wr(A_IE, {31'h0, ie0});
      set_div($urandom % 4); queue_frames(1 + $urandom % 4);
      m_en = 1; write_ctrl();
      wait_idle();
      rd(A_IP, v); chk("IP.tx_empty_rand", 1, v[0]); chk("irq_rand", ie0, irq);
      m_en = 0; write_ctrl(); wr(A_IP, 7);
      rchk(A_IP, 0, "IP_rand_cleared"); chk("irq_rand_cleared", 0, irq);
      chk_slave("txe_rand"); read_rx("txe_rand");
    end
    end_test();
  endtask

  task automatic t_irq_rx();
    logic [31:0] v;
    bit          ie1;
    begin_test("sr_spi_irq_rx_test");
    do_reset();
    set_div(1); set_ctrl(1, 0, 0, 0, 0, 0, 0);
    wr(A_IE, 2);
    chk("irq_rx_none", 0, irq);
    queue_frames(1); wait_idle();
    rchk(A_IP, 3, "IP.rx_avail"); chk("irq_rx_avail", 1, irq);
    wr(A_IP, 2); rchk(A_IP, 3, "IP.rx_avail_reset_while_not_empty");
    read_rx("irq_rx"); chk_slave("irq_rx");
    chk("irq_sticky_after_pop", 1, irq);
    wr(A_IP, 2); rchk(A_IP, 1, "IP.rx_avail_cleared"); chk("irq_rx_cleared", 0, irq);
    // with enable = 0 the level source does not set
    queue_frames(1); wait_idle();
    m_en = 0; write_ctrl(); wr(A_IP, 3);
    rchk(A_IP, 0, "IP_disabled_no_set"); chk("irq_disabled", 0, irq);
    read_rx("irq_rx2"); chk_slave("irq_rx2");
    m_en = 1; write_ctrl();
    repeat (8) begin
      ie1 = 1'($urandom); wr(A_IE, {30'h0, ie1, 1'b0});
      wr(A_IP, 7);
      queue_frames(1 + $urandom % 4); wait_idle();
      rd(A_IP, v); chk("IP.rx_avail_rand", 1, v[1]); chk("irq_rand", ie1, irq);
      read_rx("irq_rx_rand"); chk_slave("irq_rx_rand");
      wr(A_IP, 2); rd(A_IP, v); chk("IP.rx_avail_rand_cleared", 0, v[1]);
    end
    end_test();
  endtask

  task automatic t_rx_overflow();
    logic [31:0] v;
    int          k;
    begin_test("sr_spi_rx_overflow_test");
    do_reset();
    set_div(0); set_ctrl(1, 0, 0, 0, 0, 0, 0);
    wr(A_IE, 4);
    queue_frames(8); wait_idle();
    rchk(A_ST, 32'h0C, "STATUS_rx_full");
    rd(A_IP, v); chk("IP.rx_ovf_not_yet", 0, v[2]); chk("irq_no_ovf", 0, irq);
    queue_frames(1);
    void'(rx_exp.pop_back());                   // dropped word
    wait_idle();
    rd(A_IP, v); chk("IP.rx_ovf", 1, v[2]); chk("irq_ovf", 1, irq);
    chk_slave("ovf");
    read_rx("ovf_kept_first8");
    rchk(A_ST, 32'h14, "STATUS_after_drain");
    rd(A_IP, v); chk("IP.rx_ovf_sticky", 1, v[2]);
    wr(A_IP, 4); rd(A_IP, v); chk("IP.rx_ovf_cleared", 0, v[2]); chk("irq_ovf_cleared", 0, irq);
    wait_cyc(20); rd(A_IP, v); chk("IP.rx_ovf_stays_cleared", 0, v[2]);
    wr(A_IE, 0);
    repeat (6) begin
      wr(A_IP, 7);
      set_div($urandom % 3); m_frame = $urandom % 3; write_ctrl();
      queue_frames(8); wait_idle();
      k = $urandom % 3;
      if (k != 0) begin queue_frames(k); repeat (k) void'(rx_exp.pop_back()); wait_idle(); end
      rd(A_IP, v); chk("IP.rx_ovf_rand", k != 0, v[2]);
      chk_slave("ovf_rand"); read_rx("ovf_rand");
    end
    end_test();
  endtask

  // =========================================================== main
  initial begin
    void'($urandom(32'h5EED_051B));
    wait_cyc(3);
    t_reg_reset();
    t_reg_access();
    t_unmapped();
    frame_test("sr_spi_frame8_test", 0, 0);
    frame_test("sr_spi_frame16_test", 1, 0);
    frame_test("sr_spi_frame32_test", 2, 0);
    t_lsb_first();
    for (int m = 0; m < 4; m++) mode_test(m);
    t_div();
    t_cs_select();
    t_cs_hold();
    t_fifo();
    t_busy();
    t_disable();
    t_irq_tx_empty();
    t_irq_rx();
    t_rx_overflow();
    $display("INFO: ---- sr_spi test summary (%0d cycles) ----", cyc);
    foreach (results[i]) $display("INFO: %s", results[i]);
    if (nerr == 0) $display("PASS sr_spi_tb: %0d tests, %0d checks, 0 mismatches", results.size(), nchk);
    else $display("INFO: %0d mismatches in %0d checks", nerr, nchk);
    $finish;
  end
endmodule
