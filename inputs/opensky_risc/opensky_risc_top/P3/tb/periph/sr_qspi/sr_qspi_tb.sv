// =============================================================================
// sr_qspi_tb.sv -- independent self-checking testbench for sr_qspi (SR-E1 QSPI
// flash controller: AHB-Lite XIP read port + APB4 registers + manual mode).
// Written from sr_qspi.spec.yaml, sr_qspi_regs.rdl, ctx.md, decisions.md,
// periph_conv.md and uarch.md 5.2 / 9 only (the RTL was not read).
//
// Simulator: Verilator 5 --binary --timing --assert.  One file, no includes.
// Output: "FAIL <test> <time> <signal> exp=<> got=<>" per mismatch and one
// final line starting with PASS when everything passed.
//
// Contents
//   - SPI NOR flash model (mode 0): 0x03, 0x0B, 0x3B, 0x6B, 0xEB (+ mode byte),
//     0x9F read ID, 0x05 read status; programmable dummy cycles per command and
//     clock-to-output delay; checks the controller's pin roles per phase,
//     sck low while csn high, and io contention (controller and flash driving
//     the same line).
//   - SPI timing monitor (clk based): SCK high / low = DIV + 1 clk cycles,
//     csn -> first rising edge = DIV + 1, outputs change only on falling edges,
//     csn rises on a falling edge, idle pins, csn high time.
//   - APB4 master BFM + register model; AHB-Lite master BFM (pipelined, other
//     slave with wait states on the shared hready) + prefetch buffer model.
//
// Timing convention: clk period 20 ns (posedges at 10 + 20k).  Stimulus is
// applied 1 ns after a posedge; DUT outputs are sampled at the negedge.
// =============================================================================
`timescale 1ns/1ps
module tb;
  // ---------------------------------------------------------------- clock / reset
  logic clk = 1'b0;
  logic rst = 1'b1;
  always #10 clk = ~clk;
  int cycn = 0;                         // index of the current clk cycle
  always @(posedge clk) cycn <= cycn + 1;

  // ---------------------------------------------------------------- DUT signals
  logic        psel = 0, penable = 0, pwrite = 0;
  logic [2:0]  pprot = 0;
  logic [11:0] paddr = 0;
  logic [31:0] pwdata = 0;
  logic [3:0]  pstrb = 0;
  wire         pready, pslverr;
  wire  [31:0] prdata;
  wire         irq, sck, csn;
  wire  [3:0]  io_i, io_o, io_oe;
  logic        hsel = 0, hwrite = 0;
  logic [1:0]  htrans = 0;
  logic [2:0]  hsize = 0;
  logic [31:0] haddr = 0;
  wire         hready;
  wire  [31:0] hrdata;
  wire         hreadyout, hresp;

  sr_qspi dut (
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
    .irq           (irq),
    .sck           (sck),
    .csn           (csn),
    .io_i          (io_i),
    .io_o          (io_o),
    .io_oe         (io_oe),
    .hsel          (hsel),
    .hready        (hready),
    .haddr         (haddr),
    .htrans        (htrans),
    .hwrite        (hwrite),
    .hsize         (hsize),
    .hrdata        (hrdata),
    .hreadyout     (hreadyout),
    .hresp         (hresp)
  );

  // ---------------------------------------------------------------- check helpers
  int    errs = 0;
  int    checks = 0;
  int    test_errs = 0;
  string cur_test = "init";
  bit    mon_en = 0;

  int rep_cnt [string];
  int idle_errs = 0;
  // tname = "" : the running test; otherwise the feature test the check belongs to
  // (the idle-pin monitor runs during every test and belongs to sr_qspi_idle_pins_test)
  task automatic report(string sig, string exp, string got, string tname = "");
    string t = (tname == "") ? cur_test : tname;
    string key = {t, "|", sig};
    errs++;
    if (tname == "") test_errs++; else idle_errs++;
    if (!rep_cnt.exists(key)) rep_cnt[key] = 0;
    rep_cnt[key]++;
    if (rep_cnt[key] <= 3)
      $display("FAIL %s %0t %s exp=%s got=%s", t, $time, sig, exp, got);
  endtask
  task automatic chk(string sig, logic [31:0] exp, logic [31:0] got);
    checks++;
    if (got !== exp) report(sig, $sformatf("0x%0h", exp), $sformatf("0x%0h", got));
  endtask
  task automatic chk_ge(string sig, int lo, int got);
    checks++;
    if (got < lo) report(sig, $sformatf(">=%0d", lo), $sformatf("%0d", got));
  endtask
  task automatic chk_rng(string sig, int lo, int hi, int got);
    checks++;
    if (got < lo || got > hi) report(sig, $sformatf("%0d..%0d", lo, hi), $sformatf("%0d", got));
  endtask

  // ---------------------------------------------------------------- flash contents
  localparam bit [31:0] FSEED = 32'h1F2E_3D4C;
  function automatic bit [7:0] fbyte(bit [23:0] a);
    bit [31:0] x = {8'h00, a} * 32'h9E37_79B1 + FSEED;
    return x[31:24] ^ x[15:8] ^ a[7:0];
  endfunction
  function automatic bit [31:0] fword(bit [31:0] haddr_v);
    bit [23:0] w = {haddr_v[23:2], 2'b00};
    return {fbyte(w + 24'd3), fbyte(w + 24'd2), fbyte(w + 24'd1), fbyte(w)};
  endfunction
  localparam bit [7:0] ID0 = 8'hEF, ID1 = 8'h40, ID2 = 8'h18;

  // ---------------------------------------------------------------- reference model (registers + buffer)
  bit        m_xip = 1;
  bit [1:0]  m_mode = 0;
  bit [3:0]  m_dummy = 0;
  bit [7:0]  m_cmd = 8'h03;
  bit        m_addr4 = 0;
  bit [7:0]  m_div = 0;
  bit        m_ie = 0, m_ip = 0, m_hit = 0, m_busy = 0;
  bit [7:0]  m_tx = 0, m_rx = 0;
  bit        m_keep = 0;        // MANUAL.keep_cs register
  bit        m_cur_keep = 0;    // keep_cs of the running manual byte
  bit        m_cs_held = 0;     // csn left low by a keep_cs manual byte
  bit        b_valid [4];
  bit [19:0] b_tag [4];
  int        b_ptr = 0;

  function automatic bit [31:0] ctrl_val();
    return {15'b0, m_addr4, m_cmd, m_dummy, 1'b0, m_mode, m_xip};
  endfunction
  task automatic inval();
    for (int i = 0; i < 4; i++) b_valid[i] = 0;
  endtask
  task automatic model_reset();
    m_xip = 1; m_mode = 0; m_dummy = 0; m_cmd = 8'h03; m_addr4 = 0; m_div = 0;
    m_ie = 0; m_ip = 0; m_hit = 0; m_busy = 0; m_tx = 0; m_rx = 0; m_keep = 0;
    m_cur_keep = 0; m_cs_held = 0; b_ptr = 0;
    inval();
  endtask

  // ---------------------------------------------------------------- SPI NOR flash model
  int        fl_tco = 0;               // clock-to-output delay after falling sck (ns)
  int        fl_dum [256];             // dummy SCK cycles per read command (EB: incl. 2 mode cycles)
  logic [3:0] fl_o = 4'h0, fl_oe = 4'h0;
  for (genvar gi = 0; gi < 4; gi++) begin : g_pad
    assign io_i[gi] = io_oe[gi] ? io_o[gi] : (fl_oe[gi] ? fl_o[gi] : 1'b1);  // pull-ups
  end
  typedef struct {
    bit [7:0]  cmd;
    bit [23:0] addr;
    int        rises;
    bit [7:0]  modeb;
  } frec_t;
  frec_t     fl_log[$];
  int        f_r = 0, f_alen = 0, f_dum = 0, f_w = 1, f_dstart = 0, f_sess = 0;
  bit        f_read = 0, f_qaddr = 0;
  bit [7:0]  f_cmd = 0, f_modeb = 0;
  bit [23:0] f_addr = 0;
  int        csn_falls = 0;

  task automatic fpin(string ph, bit [3:0] eoe, bit [3:0] moe, bit [3:0] eo, bit [3:0] mo);
    if (pins_relaxed) return;
    checks++;
    if (((io_oe ^ eoe) & moe) != 0)
      report($sformatf("io_oe[%s,rise%0d]", ph, f_r), $sformatf("%b/%b", eoe, moe), $sformatf("%b", io_oe));
    if (((io_o ^ eo) & mo) != 0)
      report($sformatf("io_o[%s,rise%0d]", ph, f_r), $sformatf("%b/%b", eo, mo), $sformatf("%b", io_o));
  endtask

  // pin roles of the dummy / data phase for a given data width
  task automatic fpin_data(string ph, int w);
    if (w == 1)      fpin(ph, 4'b1101, 4'b1111, {2'b11, 1'b0, 1'b0}, {2'b11, 1'b0, m_xip});
    else if (w == 2) fpin(ph, 4'b1100, 4'b1111, 4'b1100, 4'b1100);
    else             fpin(ph, 4'b0000, 4'b1111, 4'b0000, 4'b0000);
  endtask

  always @(negedge csn) if (mon_en) begin
    f_sess++;
    csn_falls++;
    f_r = 0; f_cmd = 0; f_addr = 0; f_read = 0; f_modeb = 0; f_alen = 0; f_dum = 0; f_qaddr = 0;
    checks++;
    if (sck !== 1'b0) report("sck_at_csn_fall", "0", $sformatf("%b", sck));
  end
  always @(posedge csn) begin
    fl_oe = 4'h0;
    pins_relaxed = 0;
    if (mon_en && f_r > 0) fl_log.push_back('{f_cmd, f_addr, f_r, f_modeb});
  end
  always @(posedge sck) if (mon_en) begin
    if (csn !== 1'b0) report("sck_rise_while_csn_high", "csn=0", $sformatf("csn=%b", csn));
    else begin
      f_r++;
      if (f_r <= 8) begin
        fpin("cmd", 4'b1101, 4'b1111, 4'b1100, 4'b1100);
        f_cmd = {f_cmd[6:0], io_o[0]};
        if (f_r == 8) begin
          f_read = 1; f_alen = 24; f_w = 1; f_qaddr = 0;
          case (f_cmd)
            8'h03, 8'h0B: f_w = 1;
            8'h3B:        f_w = 2;
            8'h6B:        f_w = 4;
            8'hEB:        begin f_w = 4; f_alen = 6; f_qaddr = 1; end
            8'h9F, 8'h05: f_alen = 0;
            default:      f_read = 0;
          endcase
          f_dum    = (f_read && f_alen != 0) ? fl_dum[f_cmd] : 0;
          f_dstart = 8 + f_alen + f_dum;
        end
      end else if (f_read && f_r <= 8 + f_alen) begin
        if (f_qaddr) begin
          fpin("addr4", 4'b1111, 4'b1111, 4'b0000, 4'b0000);
          f_addr = {f_addr[19:0], io_o[3:0]};
        end else begin
          fpin("addr", 4'b1101, 4'b1111, 4'b1100, 4'b1100);
          f_addr = {f_addr[22:0], io_o[0]};
        end
      end else if (f_read && f_r <= f_dstart) begin
        if (f_cmd == 8'hEB && f_r - 8 - f_alen <= 2) begin
          fpin("modebyte", 4'b1111, 4'b1111, 4'b1111, 4'b1111);
          f_modeb = {f_modeb[3:0], io_o[3:0]};
        end else fpin_data("dummy", f_w);
      end else if (f_read) begin
        fpin_data("data", f_w);
      end
    end
  end
  always @(negedge sck) if (mon_en && csn === 1'b0 && f_read && f_r >= f_dstart) begin
    automatic int        k = f_r - f_dstart;   // data clock index
    automatic bit [3:0]  v = 4'h0, m = 4'h0;
    automatic bit [7:0]  b;
    automatic int        s = f_sess;
    case (f_cmd)
      8'h9F: begin
        case ((k / 8) % 3) 0: b = ID0; 1: b = ID1; default: b = ID2; endcase
        v = {2'b00, b[7 - k % 8], 1'b0}; m = 4'b0010;
      end
      8'h05: begin v = 4'h0; m = 4'b0010; end
      default: begin
        if (f_w == 1) begin
          b = fbyte(f_addr + 24'(k / 8));
          v = {2'b00, b[7 - k % 8], 1'b0}; m = 4'b0010;
        end else if (f_w == 2) begin
          b = fbyte(f_addr + 24'(k / 4));
          v = {2'b00, b[7 - 2 * (k % 4)], b[6 - 2 * (k % 4)]}; m = 4'b0011;
        end else begin
          b = fbyte(f_addr + 24'(k / 2));
          v = (k % 2 == 0) ? b[7:4] : b[3:0]; m = 4'b1111;
        end
      end
    endcase
    if (fl_tco == 0) begin
      fl_o = v; fl_oe = m;
    end else begin
      fork
        begin
          #(fl_tco);
          if (csn === 1'b0 && f_sess == s) begin fl_o = v; fl_oe = m; end
        end
      join_none
    end
  end
  // contention: controller and flash driving the same line (same-time-step
  // hand-overs at a clock edge are allowed)
  always @(io_oe or fl_oe) begin
    if (mon_en && (io_oe & fl_oe) != 4'h0) begin
      #0.2;
      checks++;
      if ((io_oe & fl_oe) != 4'h0)
        report("io_contention", "no line driven by both", $sformatf("io_oe=%b flash_oe=%b", io_oe, fl_oe));
    end
  end

  // ---------------------------------------------------------------- SPI timing monitor (clk based)
  bit       p_sck = 0, p_csn = 1;
  bit [3:0] p_o = 4'b1100, p_oe = 4'b1101;
  int       last_rise = 0, last_fall = 0, csn_fall_c = 0, csn_rise_c = -1000, rises = 0, pend = -1;
  bit       exc_rise = 0;
  bit       idle_rep = 0;
  int       idle_bad_run = 0, idle_bad_max = 0;
  bit       pins_relaxed = 0;   // pin roles of a discarded (CTRL written mid-read) transfer not checked
  int       irq_rise_c = 0;
  bit       p_irq = 0;
  always @(negedge clk) begin
    if (mon_en) begin
      automatic bit s_rise = !p_sck && sck;
      automatic bit s_fall = p_sck && !sck;
      automatic bit c_fall = p_csn && !csn;
      automatic bit c_rise = !p_csn && csn;
      automatic bit chg = (io_o != p_o) || (io_oe != p_oe);
      automatic int dv1 = int'(m_div) + 1;
      if (csn) begin
        checks++;
        if (sck !== 1'b0) report("sck_while_csn_high", "0", $sformatf("%b", sck));
        // reported once per csn-high interval, with the number of cycles since csn rose
        if (io_oe !== 4'b1101 || io_o !== 4'b1100) begin
          idle_bad_run++;
          if (idle_bad_run > idle_bad_max) idle_bad_max = idle_bad_run;
        end
        if ((io_oe !== 4'b1101 || io_o !== 4'b1100) && !idle_rep) begin
          report("idle_pins_while_csn_high(io_oe,io_o)", "1101,1100",
                 $sformatf("%b,%b_%0d_cycles_after_csn_rose(during_%s)", io_oe, io_o,
                           c_rise ? 0 : cycn - csn_rise_c, cur_test), "sr_qspi_idle_pins_test");
          idle_rep = 1;
        end
      end
      if (c_fall) begin
        idle_rep = 0;
        idle_bad_run = 0;
        rises = 0;
        pend = -1;
        csn_fall_c = cycn;
        if (exc_rise) chk("csn_high_before_xip_after_keep_cs(cycles)", dv1, cycn - csn_rise_c);
        else chk_ge("csn_high_time(cycles)", 3, cycn - csn_rise_c);
        exc_rise = 0;
      end
      if (c_rise) begin
        if (!s_fall) begin
          if (m_cs_held && !p_sck) exc_rise = 1;
          else report("csn_rise_on_falling_sck", "sck falling", $sformatf("sck %b->%b", p_sck, sck));
        end
        m_cs_held = 0;
        csn_rise_c = cycn;
        pend = -1;
      end
      if (chg && !csn && !s_fall && !c_fall) pend = cycn;
      if (s_rise && !csn) begin
        rises++;
        if (rises == 1) chk("csn_fall_to_first_sck_rise(cycles)", dv1, cycn - csn_fall_c);
        else if (!m_xip && (rises - 1) % 8 == 0) chk_ge("sck_low_between_manual_bytes", dv1, cycn - last_fall);
        else chk("sck_low_time(cycles)", dv1, cycn - last_fall);
        if (pend >= 0) begin
          if (!m_xip && (rises - 1) % 8 == 0) chk_ge("manual_first_bit_setup(cycles)", dv1, cycn - pend);
          else chk("output_change_only_on_falling_sck(setup cycles)", dv1, cycn - pend);
          pend = -1;
        end
        last_rise = cycn;
      end
      if (s_fall && !c_rise) begin
        chk("sck_high_time(cycles)", dv1, cycn - last_rise);
        last_fall = cycn;
      end else if (s_fall) begin
        chk("sck_high_time(cycles)", dv1, cycn - last_rise);
        last_fall = cycn;
      end
    end
    if (irq === 1'b1 && !p_irq) irq_rise_c = cycn;
    p_irq = (irq === 1'b1);
    p_sck = sck; p_csn = csn; p_o = io_o; p_oe = io_oe;
  end

  // ---------------------------------------------------------------- APB4 master BFM
  int apb_acc_c = 0;   // cycle in which the last APB access completed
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
    waits = 0;
    forever begin
      @(negedge clk);
      if (pready === 1'b1) break;
      waits++;
      if (waits > 16) begin report("s_apb_pready", "1", "stuck 0"); break; end
    end
    rd = prdata;
    apb_acc_c = cycn;
    checks++;
    if (pslverr !== 1'b0) report("s_apb_pslverr", "0", $sformatf("%b", pslverr));
    checks++;
    if (waits != 0) report("s_apb_wait_states", "0", $sformatf("%0d", waits));
    @(posedge clk); #1;
    psel = 1'b0; penable = 1'b0; pwrite = 1'b0; paddr = 12'($urandom); pstrb = 4'($urandom);
  endtask

  localparam bit [11:0] A_CTRL = 12'h000, A_DIV = 12'h004, A_STATUS = 12'h008, A_IE = 12'h00C,
                        A_IP = 12'h010, A_MANUAL = 12'h014, A_RX = 12'h018;

  // one register access checked against the model
  bit [31:0] last_rd;
  task automatic op(input bit wr, input bit [11:0] a, input bit [31:0] wd, input bit [3:0] st = 4'hF);
    bit [11:0] aw = {a[11:2], 2'b00};
    bit [31:0] exp = 0, mask = 32'hFFFF_FFFF, rd;
    int        waits;
    case (aw)
      A_CTRL: if (wr) begin
                if (st[0]) begin m_xip = wd[0]; m_mode = wd[2:1]; m_dummy = wd[7:4]; end
                if (st[1]) m_cmd = wd[15:8];
                if (st[2]) m_addr4 = wd[16];
                if (st[2:0] != 0) inval();
              end else exp = ctrl_val();
      A_DIV:  if (wr) begin if (st[0]) m_div = wd[7:0]; end else exp = {24'b0, m_div};
      A_STATUS: begin exp = {30'b0, m_hit, m_busy}; if (m_busy) mask = 32'hFFFF_FFFE; end
      A_IE:   if (wr) begin if (st[0]) m_ie = wd[0]; end else exp = {31'b0, m_ie};
      A_IP:   if (wr) begin if (st[0] && wd[0] && !m_busy) m_ip = 0; end
              else begin exp = {31'b0, m_ip}; if (m_busy) mask = 0; end
      A_MANUAL: if (wr) begin
                  if (st[0]) m_tx = wd[7:0];
                  if (st[1]) m_keep = wd[9];
                  if (st[1] && wd[8] && !m_xip && !m_busy) begin
                    inval();
                    m_busy = 1;
                    m_cur_keep = m_keep;
                  end
                end else exp = {22'b0, m_keep, 1'b0, m_tx};
      A_RX:   if (!wr) begin exp = {24'b0, m_rx}; if (m_busy) mask = 0; end
      default: exp = 0;
    endcase
    apb(wr, a, wd, st, rd, waits);
    last_rd = rd;
    if (!wr) chk($sformatf("prdata@0x%03h", a), exp & mask, rd & mask);
    if (!m_busy) chk("irq", m_ie & m_ip, irq);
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

  // ---------------------------------------------------------------- manual transfers
  // start one manual byte (model-checked MANUAL write)
  task automatic man_start(bit [7:0] tx, bit keep);
    wr(A_MANUAL, {22'b0, keep, 1'b1, tx}, 4'b0011);
  endtask
  // poll STATUS until busy falls; then check MANUAL_RX, IP, irq, csn
  task automatic man_finish(bit [7:0] exp_rx, bit chk_busy_first = 1);
    bit [31:0] r;
    int        w, n = 0;
    bit        first = 1;
    forever begin
      apb(1'b0, A_STATUS, 0, 0, r, w);
      if (first && chk_busy_first) chk("STATUS.busy_after_manual_start", 1, r[0]);
      first = 0;
      if (r[0] == 1'b0) break;
      n++;
      if (n > 4000) begin report("STATUS.busy", "falls", "stuck 1"); break; end
    end
    m_busy = 0;
    m_ip = 1;
    m_rx = exp_rx;
    if (m_cur_keep) m_cs_held = 1;
    rd(A_RX);
    rd(A_IP);
    chk("csn_after_manual_byte", m_cur_keep ? 0 : 1, csn);
    chk("sck_after_manual_byte", 0, sck);
  endtask
  task automatic man_byte(bit [7:0] tx, bit keep, bit [7:0] exp_rx);
    man_start(tx, keep);
    man_finish(exp_rx);
  endtask
  task automatic pop_frec(string what, bit [7:0] cmd, int rises_exp);
    checks++;
    if (fl_log.size() == 0) begin report({"flash_transfer_", what}, "1 record", "none"); return; end
    begin
      frec_t r = fl_log.pop_front();
      chk({"flash_cmd_", what}, cmd, r.cmd);
      if (rises_exp >= 0) chk({"flash_sck_cycles_", what}, rises_exp, r.rises);
    end
  endtask

  // ---------------------------------------------------------------- AHB-Lite master BFM
  typedef struct {
    bit        sel;
    bit [1:0]  trans;
    bit        write;
    bit [2:0]  size;
    bit [31:0] addr;
  } ahb_t;
  ahb_t aq[$];
  // shared-bus model: hready = data-phase slave's ready; the "other" slave adds
  // 0..other_max wait states
  logic dsel = 0;
  int   other_wait = 0, other_max = 0;
  assign hready = dsel ? hreadyout : (other_wait == 0);
  always @(posedge clk) begin
    if (rst) begin
      dsel <= 0;
      other_wait <= 0;
    end else if (hready) begin
      dsel <= hsel;
      other_wait <= (!hsel && htrans[1]) ? $urandom_range(0, other_max) : 0;
    end else if (!dsel && other_wait > 0) other_wait <= other_wait - 1;
  end

  typedef enum int {K_HIT, K_MISS, K_ERR} kind_e;
  bit       lat_check = 1;
  bit [7:0] exp_pre_cmds[$];   // flash transfers expected before the next miss's line read
  int       n_hit = 0, n_miss = 0, n_err = 0;

  function automatic int nsck_line();
    int w = (m_mode == 0) ? 1 : (m_mode == 1) ? 2 : 4;
    int al = (m_mode >= 2 && m_addr4) ? 6 : 24;
    return 8 + al + int'(m_dummy) + 128 / w;
  endfunction

  task automatic drive(ahb_t a);
    hsel = a.sel; htrans = a.trans; hwrite = a.write; hsize = a.size; haddr = a.addr;
  endtask

  task automatic ahb_run();
    ahb_t      a, d;
    bit        d_v = 0;
    kind_e     kind = K_HIT;
    int        dc = 0;
    bit [31:0] dexp = 0;
    bit [19:0] dtag = 0;
    int        n_exp = 0, div_at = 0;
    bit        ro, rs, sh;
    bit [31:0] rdt;
    bit        done = 0;
    if (aq.size() != 0) a = aq.pop_front();
    else a = '{0, 2'b00, 0, 3'd2, 32'h0};
    drive(a);
    while (!done) begin
      @(negedge clk);
      sh = hready; ro = hreadyout; rs = hresp; rdt = hrdata;
      if (d_v) begin
        dc++;
        case (kind)
          K_HIT: if (dc == 1) begin
                   chk("hreadyout_hit_first_data_cycle", 1, ro);
                 end
          K_MISS: begin
                   if (dc == 1) chk("hreadyout_miss_first_data_cycle", 0, ro);
                   if (!ro) chk("hresp_during_miss_wait", 0, rs);
                 end
          K_ERR: begin
                   if (dc == 1) begin chk("hresp_err_cycle1", 1, rs); chk("hreadyout_err_cycle1", 0, ro); end
                   if (dc == 2) begin chk("hresp_err_cycle2", 1, rs); chk("hreadyout_err_cycle2", 1, ro); end
                   if (ro) chk("hrdata_err", 0, rdt);
                 end
        endcase
        if (ro) begin
          if (kind != K_ERR) begin
            chk($sformatf("hresp@%06h", d.addr[23:0]), 0, rs);
            chk($sformatf("hrdata@%06h", d.addr[23:0]), dexp, rdt);
          end
          if (kind == K_MISS) begin
            int nw = dc - 1;
            int dv1 = div_at + 1;
            if (lat_check) begin
              if (div_at == 0) chk("miss_wait_states_div0(D7)", 2 * n_exp + 3, nw);
              else chk_rng("miss_wait_states", (2 * n_exp - 1) * dv1 + 3, 2 * n_exp * dv1 + 2 * dv1 + 4, nw);
            end
            while (exp_pre_cmds.size() != 0) begin
              bit [7:0] pc = exp_pre_cmds.pop_front();
              pop_frec("before_line_read", pc, -1);
            end
            checks++;
            if (fl_log.size() == 0) report("flash_line_read", "1 transfer", "none");
            else begin
              frec_t r = fl_log.pop_front();
              chk("flash_line_cmd", m_cmd, r.cmd);
              chk("flash_line_addr", {dtag, 4'h0}, r.addr);
              chk("flash_line_sck_cycles", nsck_line(), r.rises);
              if (m_mode >= 2 && m_addr4) chk("flash_mode_byte", 8'hFF, r.modeb);
            end
          end
          d_v = 0;
        end else if (dc > 300000) begin
          report("hreadyout", "1", "stuck 0");
          d_v = 0;
        end
      end else if (!rst) begin
        checks++;
        if (ro !== 1'b1 || rs !== 1'b0) report("idle_hreadyout_hresp", "1,0", $sformatf("%b,%b", ro, rs));
        if (rdt !== 32'h0) report("hrdata_idle(D10)", "0", $sformatf("0x%0h", rdt));
      end
      if (sh) begin
        if (a.sel && a.trans[1]) begin
          d = a; d_v = 1; dc = 0;
          dexp = fword(a.addr);
          dtag = a.addr[23:4];
          if (a.write || !m_xip) begin
            kind = K_ERR; n_err++;
          end else begin
            int hit_i = -1;
            for (int i = 0; i < 4; i++) if (b_valid[i] && b_tag[i] == dtag) hit_i = i;
            if (hit_i >= 0) begin
              kind = K_HIT; m_hit = 1; n_hit++;
            end else begin
              kind = K_MISS; m_hit = 0; n_miss++;
              b_valid[b_ptr] = 1;
              b_tag[b_ptr] = dtag;
              b_ptr = (b_ptr + 1) % 4;
              n_exp = nsck_line();
              div_at = m_div;
            end
          end
        end
        if (aq.size() == 0 && !(a.sel && a.trans[1]) && !d_v) done = 1;
        if (aq.size() != 0) a = aq.pop_front();
        else a = '{1'($urandom), 2'b00, 0, 3'd2, 32'h0};
        @(posedge clk); #1;
        if (!done) drive(a);
      end else begin
        @(posedge clk); #1;
      end
    end
    drive('{0, 2'b00, 0, 3'd2, 32'h0});
    checks++;
    if (fl_log.size() != 0) begin
      report("unexpected_flash_transfer", "none", $sformatf("%0d (cmd 0x%0h)", fl_log.size(), fl_log[0].cmd));
      fl_log.delete();
    end
  endtask

  // queue helpers
  task automatic q_rd(bit [31:0] a, bit [2:0] sz = 3'd2, bit [1:0] tr = 2'b10);
    aq.push_back('{1, tr, 0, sz, a});
  endtask
  task automatic q_wr(bit [31:0] a, bit [2:0] sz = 3'd2);
    aq.push_back('{1, 2'b10, 1, sz, a});
  endtask
  task automatic q_idle(int n = 1);
    repeat (n) aq.push_back('{1'($urandom), 2'b00, 1'($urandom), 3'($urandom), $urandom});
  endtask
  task automatic q_busy();
    aq.push_back('{1, 2'b01, 0, 3'd2, $urandom});
  endtask
  task automatic q_other(int n = 1);
    repeat (n) aq.push_back('{0, 2'b10, 1'($urandom), 3'd2, $urandom});
  endtask
  // single XIP read with random don't-care bits (haddr[31:24], [1:0], hsize)
  function automatic bit [31:0] dc_addr(bit [23:0] a);
    return {8'($urandom), a[23:2], 2'($urandom)};
  endfunction
  task automatic xrd(bit [23:0] a);
    q_rd(dc_addr(a), 3'($urandom_range(0, 2)));
    ahb_run();
  endtask

  // configure the XIP read (CTRL write, model-checked) and the flash's dummy count
  task automatic set_cfg(int mode, bit [7:0] cmd, int dummy, bit addr4, bit [3:0] st = 4'b0111);
    fl_dum[cmd] = dummy;
    wr(A_CTRL, {15'b0, addr4, cmd, 4'(dummy), 1'b0, 2'(mode), 1'b1}, st);
  endtask
  task automatic set_div(int d);
    wr(A_DIV, 32'(d), 4'b0001);
  endtask

  // ---------------------------------------------------------------- test bookkeeping
  task automatic begin_test(string name);
    cur_test  = name;
    test_errs = 0;
  endtask
  task automatic end_test();
    $display("[test] %-34s %s (%0d mismatches)", cur_test, test_errs == 0 ? "ok" : "BAD", test_errs);
  endtask
  task automatic do_reset();
    mon_en = 0;
    rst = 1'b1;
    cyc(3);
    rst = 1'b0;
    model_reset();
    fl_log.delete();
    exp_pre_cmds.delete();
    fl_tco = 0;
    cyc(1);
    p_csn = csn; p_sck = sck; p_o = io_o; p_oe = io_oe;
    csn_rise_c = -1000;
    mon_en = 1;
  endtask

  // exercise one line mode: a miss + every word / size of the line, then lines
  // across the 16 MB space
  task automatic mode_lines(int nlines);
    bit [23:0] base;
    base = {4'($urandom), 16'($urandom), 4'h0};
    q_rd(dc_addr(base));                             // miss
    for (int wi = 0; wi < 4; wi++)
      for (int bi = 0; bi < 4; bi++)
        q_rd({8'($urandom), base[23:4], 2'(wi), 2'(bi)}, (bi == 0) ? 3'd2 : (bi == 2) ? 3'd1 : 3'd0);
    ahb_run();
    xrd(24'h000000);
    xrd(24'hFFFFFC);
    xrd(24'h800000);
    for (int i = 0; i < nlines; i++) xrd(24'($urandom));
  endtask

  // ---------------------------------------------------------------- timeout
  initial begin
    #200ms;
    $display("FAIL %s %0t timeout exp=finished got=running", cur_test, $time);
    $finish;
  end

  // ---------------------------------------------------------------- tests
  int seed_dummy;
  initial begin
    seed_dummy = $urandom(32'h0A5F_17E5);
    for (int i = 0; i < 256; i++) fl_dum[i] = 0;
    fl_dum[8'h0B] = 8; fl_dum[8'h3B] = 8; fl_dum[8'h6B] = 8; fl_dum[8'hEB] = 6;

    // ====================================================== F1 register access
    begin_test("sr_qspi_reg_reset_test");
    rst = 1'b1;
    cyc(2);
    chk("csn_in_reset", 1, csn);
    chk("sck_in_reset", 0, sck);
    do_reset();
    chk("csn_after_reset", 1, csn);
    chk("sck_after_reset", 0, sck);
    chk("io_oe_after_reset", 4'b1101, io_oe);
    chk("io_o_after_reset", 4'b1100, io_o);
    chk("irq_after_reset", 0, irq);
    chk("hreadyout_after_reset", 1, hreadyout);
    chk("hresp_after_reset", 0, hresp);
    chk("CTRL_reset_value", 32'h0000_0301, ctrl_val());
    rd(A_CTRL); rd(A_DIV); rd(A_STATUS); rd(A_IE); rd(A_IP); rd(A_MANUAL); rd(A_RX);
    end_test();

    begin_test("sr_qspi_reg_access_test");
    wr(A_CTRL, 32'hFFFF_FFFE);  rd(A_CTRL);     // xip_en = 0, all fields 1
    wr(A_CTRL, 32'h0000_0000);  rd(A_CTRL);
    wr(A_CTRL, 32'hFFFF_FFFF, 4'b0010); rd(A_CTRL);   // cmd only
    wr(A_CTRL, 32'hFFFF_FFFF, 4'b0100); rd(A_CTRL);   // addr4 only
    wr(A_CTRL, 32'hFFFF_FFFF, 4'b1000); rd(A_CTRL);   // no field
    wr(A_CTRL, 32'h0000_0000, 4'b0000); rd(A_CTRL);   // pstrb 0: no change
    wr(A_CTRL, 32'h0000_00F7, 4'b0001); rd(A_CTRL);
    wr(A_DIV, 32'hFFFF_FFFF);   rd(A_DIV);
    wr(A_DIV, 32'h0000_5A00, 4'b0010); rd(A_DIV);     // no implemented byte strobed
    wr(A_DIV, 32'h0000_0000);   rd(A_DIV);
    wr(A_IE, 32'hFFFF_FFFF);    rd(A_IE);
    wr(A_IE, 32'h0, 4'b1110);   rd(A_IE);
    wr(A_IE, 32'h0);            rd(A_IE);
    wr(A_IP, 32'hFFFF_FFFF);    rd(A_IP);             // W1C, cannot be set by software
    wr(A_CTRL, 32'h0000_0301);                         // back to reset value (xip on)
    wr(A_MANUAL, 32'hFFFF_FEFF); rd(A_MANUAL);        // tx / keep_cs, start = 0
    wr(A_MANUAL, 32'hFFFF_FFFF); rd(A_MANUAL);        // start with xip_en = 1: ignored, reads 0
    wr(A_MANUAL, 32'h0000_0000, 4'b0001); rd(A_MANUAL);
    wr(A_MANUAL, 32'h0000_0000, 4'b0010); rd(A_MANUAL);
    wr(A_STATUS, 32'hFFFF_FFFF); rd(A_STATUS);        // read-only
    wr(A_RX, 32'hFFFF_FFFF);     rd(A_RX);            // read-only
    chk("csn_no_manual_with_xip", 1, csn);
    // random register traffic, including unaligned paddr (paddr[1:0] ignored)
    for (int i = 0; i < 120; i++) begin
      bit [11:0] a;
      automatic bit [31:0] d = $urandom;
      automatic int k = $urandom_range(0, 5);
      a = (k == 0) ? A_CTRL : (k == 1) ? A_DIV : (k == 2) ? A_IE : (k == 3) ? A_MANUAL : (k == 4) ? A_STATUS : A_RX;
      a[1:0] = 2'($urandom);
      if (a[11:2] == A_CTRL[11:2]) d[0] = 1'b1;       // keep XIP on (no manual starts)
      wr(a, d, 4'($urandom));
      rd(a);
      rd({a[11:2], 2'b00});
    end
    wr(A_CTRL, 32'h0000_0301);
    wr(A_DIV, 0);
    wr(A_MANUAL, 0);
    wr(A_IE, 0);
    end_test();

    begin_test("sr_qspi_unmapped_test");
    begin
      automatic bit [11:0] offs[$] = '{12'h01C, 12'h020, 12'h024, 12'h03C, 12'h040, 12'h080, 12'h094,
                             12'h100, 12'h114, 12'h200, 12'h400, 12'h800, 12'hFF0, 12'hFFC};
      for (int r = 0; r < 20; r++) offs.push_back({$urandom_range(7, 1023), 2'($urandom)});
      wr(A_DIV, 32'h0000_0002);
      wr(A_IE, 1);
      foreach (offs[i]) begin
        wr(offs[i], $urandom);
        rd(offs[i]);
      end
      rd(A_CTRL); rd(A_DIV); rd(A_IE); rd(A_MANUAL); rd(A_STATUS);
      chk("csn_unmapped", 1, csn);
      wr(A_DIV, 0);
      wr(A_IE, 0);
    end
    end_test();

    // ====================================================== F2 SPI timing
    begin_test("sr_qspi_idle_pins_test");
    do_reset();
    for (int i = 0; i < 20; i++) begin
      checks++;
      if (io_oe !== 4'b1101 || io_o !== 4'b1100 || csn !== 1'b1 || sck !== 1'b0)
        report("idle_pins", "csn=1 sck=0 oe=1101 o=1100", $sformatf("csn=%b sck=%b oe=%b o=%b", csn, sck, io_oe, io_o));
      cyc(1);
    end
    xrd(24'h123450);                       // monitor checks the pins between transfers
    xrd(24'h123460);
    wr(A_CTRL, 32'h0000_0300);             // manual mode
    man_byte(8'h05, 0, 8'hFF);             // read status: cmd byte
    pop_frec("manual_05", 8'h05, 8);
    cyc(5);
    chk("idle_io_oe_after_manual", 4'b1101, io_oe);
    chk("idle_io_o_after_manual", 4'b1100, io_o);
    wr(A_CTRL, 32'h0000_0301);
    end_test();

    begin_test("sr_qspi_sck_div_test");
    begin
      automatic int divs[$] = '{0, 1, 2, 3, 5, 7, 255};
      foreach (divs[i]) begin
        set_div(divs[i]);
        rd(A_DIV);
        set_cfg(0, 8'h03, 0, 0);
        xrd(24'($urandom));
        xrd(24'($urandom));
        wr(A_CTRL, 32'h0000_0300);
        man_byte(8'h9F, 1, 8'hFF);
        man_byte(8'h00, 0, ID0);
        pop_frec("manual_9F", 8'h9F, 16);
      end
      set_div(0);
      set_cfg(0, 8'h03, 0, 0);
    end
    end_test();

    begin_test("sr_qspi_mode0_timing_test");
    // the sample point is the clk edge at which sck rises: a flash whose
    // outputs change up to (DIV + 1) clk periods - 2 ns after the falling edge
    // must still be read correctly, as must one with zero delay
    for (int dv = 0; dv <= 3; dv++) begin
      int tcos[$];
      tcos = '{0, 3, (dv + 1) * 20 - 2};
      set_div(dv);
      foreach (tcos[t]) begin
        fl_tco = tcos[t];
        set_cfg(0, 8'h03, 0, 0);
        xrd(24'($urandom));
        set_cfg(1, 8'h3B, 8, 0);
        xrd(24'($urandom));
        set_cfg(2, 8'hEB, 6, 1);
        xrd(24'($urandom));
        wr(A_CTRL, 32'h0000_0300);
        man_byte(8'h9F, 1, 8'hFF);
        man_byte(8'h00, 1, ID0);
        man_byte(8'h00, 1, ID1);
        man_byte(8'h00, 0, ID2);
        pop_frec("manual_9F", 8'h9F, 32);
      end
    end
    fl_tco = 0;
    set_div(0);
    set_cfg(0, 8'h03, 0, 0);
    end_test();

    // ====================================================== F3 single line
    begin_test("sr_qspi_xip_single_test");
    do_reset();
    mode_lines(12);                       // reset config: single, 0x03, 0 dummies
    fl_tco = 5;
    mode_lines(4);
    fl_tco = 0;
    end_test();

    begin_test("sr_qspi_xip_single_div_test");
    for (int i = 0; i < 2; i++) begin
      set_div(i == 0 ? 1 : 3);
      set_cfg(0, 8'h03, 0, 0);
      mode_lines(4);
    end
    set_div(0);
    end_test();

    begin_test("sr_qspi_xip_fast_read_test");
    for (int dv = 0; dv <= 3; dv = dv + (dv == 0 ? 1 : 2)) begin
      set_div(dv);
      set_cfg(0, 8'h0B, 8, 0);
      mode_lines(4);
    end
    set_div(0);
    set_cfg(0, 8'h0B, 3, 0);              // non-standard dummy count, flash programmed alike
    mode_lines(2);
    set_cfg(0, 8'h0B, 15, 0);
    mode_lines(2);
    end_test();

    // ====================================================== F4 dual output
    begin_test("sr_qspi_xip_dual_test");
    set_div(0);
    set_cfg(1, 8'h3B, 8, 0);
    mode_lines(10);
    fl_tco = 12;
    mode_lines(3);
    fl_tco = 0;
    set_cfg(1, 8'h3B, 2, 0);
    mode_lines(2);
    end_test();

    begin_test("sr_qspi_xip_dual_div_test");
    for (int i = 0; i < 2; i++) begin
      set_div(i == 0 ? 1 : 3);
      set_cfg(1, 8'h3B, 8, 0);
      mode_lines(4);
    end
    set_div(0);
    end_test();

    // ====================================================== F5 quad
    begin_test("sr_qspi_xip_quad_io_test");
    set_div(0);
    set_cfg(2, 8'hEB, 6, 1);
    mode_lines(10);
    set_cfg(3, 8'hEB, 6, 1);              // mode 3 = mode 2
    rd(A_CTRL);
    mode_lines(4);
    set_cfg(2, 8'hEB, 4, 1);              // 2 mode + 2 dummy cycles
    mode_lines(2);
    set_cfg(2, 8'hEB, 10, 1);
    fl_tco = 15;
    mode_lines(2);
    fl_tco = 0;
    end_test();

    begin_test("sr_qspi_xip_quad_out_test");
    set_cfg(2, 8'h6B, 8, 0);
    mode_lines(10);
    set_cfg(3, 8'h6B, 8, 0);
    mode_lines(3);
    end_test();

    begin_test("sr_qspi_xip_quad_div_test");
    for (int i = 0; i < 2; i++) begin
      set_div(i == 0 ? 1 : 3);
      set_cfg(2, 8'h6B, 8, 0);
      mode_lines(3);
      set_cfg(2, 8'hEB, 6, 1);
      mode_lines(3);
    end
    set_div(0);
    end_test();

    // ====================================================== F6 prefetch buffer
    begin_test("sr_qspi_buffer_hit_test");
    set_cfg(2, 8'hEB, 6, 1);
    begin
      automatic bit [23:0] l = 24'h3A5B70;
      xrd(l);                                  // miss
      for (int i = 0; i < 16; i++) xrd(l + 24'(i));   // all hits (every byte address of the line)
      q_rd(dc_addr(l + 4)); q_rd(dc_addr(l + 8)); q_rd(dc_addr(l + 12)); q_rd(dc_addr(l));
      ahb_run();                               // pipelined hits, no wait states
      xrd(l + 24'h10);                         // neighbour line: miss
      xrd(l + 24'h0F);                         // still a hit
    end
    end_test();

    begin_test("sr_qspi_buffer_replace_test");
    set_cfg(1, 8'h3B, 8, 0);                   // invalidates; pointer keeps counting
    begin
      bit [23:0] L[8];
      for (int i = 0; i < 8; i++) L[i] = {4'(i), 16'($urandom), 4'h0};
      for (int i = 0; i < 4; i++) xrd(L[i]);   // fill 4 lines
      for (int i = 0; i < 4; i++) xrd(L[i] + 24'(4 * i));   // all hit
      xrd(L[0]); xrd(L[0]);                    // hits do not move the pointer
      xrd(L[4]);                               // replaces the oldest
      for (int i = 0; i < 5; i++) xrd(L[i]);   // model decides hit / miss (round robin)
      for (int i = 0; i < 40; i++) xrd(L[$urandom_range(0, 5)] + 24'($urandom_range(0, 15)));
      // cyclic access over 5 lines: round robin misses every time
      for (int r = 0; r < 3; r++) for (int i = 0; i < 5; i++) xrd(L[i]);
    end
    end_test();

    begin_test("sr_qspi_status_hit_test");
    do_reset();
    rd(A_STATUS);                              // hit = 0 after reset
    xrd(24'h010000); rd(A_STATUS);             // miss -> 0
    xrd(24'h010004); rd(A_STATUS);             // hit -> 1
    q_wr(24'h010008); ahb_run(); rd(A_STATUS); // errored write: unchanged (1)
    xrd(24'h020000); rd(A_STATUS);             // miss -> 0
    q_wr(24'h010000); ahb_run(); rd(A_STATUS); // unchanged (0)
    xrd(24'h010000); rd(A_STATUS);             // hit -> 1
    wr(A_CTRL, 32'h0000_0300);                 // XIP off
    q_rd(24'h010000); ahb_run(); rd(A_STATUS); // error: unchanged (1)
    wr(A_CTRL, 32'h0000_0301);
    // STATUS.busy during a line read (APB read while the AHB access waits)
    fork
      begin q_rd(24'h777770); ahb_run(); end
      begin
        bit [31:0] r; int w;
        cyc(40);
        apb(1'b0, A_STATUS, 0, 0, r, w);
        chk("STATUS.busy_during_line_read", 1, r[0]);
      end
    join
    rd(A_STATUS);                              // busy 0, hit 0
    end_test();

    // ====================================================== F7 AHB protocol
    begin_test("sr_qspi_ahb_write_error_test");
    do_reset();
    xrd(24'h0ABC00);                           // line A valid, pointer 1
    for (int i = 0; i < 6; i++) begin
      q_wr(dc_addr(24'h0ABC00 + 24'(4 * (i % 4))), 3'($urandom_range(0, 2)));   // write to a buffered line
      q_wr(dc_addr(24'($urandom)));                                            // write to an unbuffered line
    end
    ahb_run();
    q_wr(24'h0ABC04); q_rd(24'h0ABC08); q_wr(24'h0ABC0C); q_rd(24'h0ABC00); q_wr(24'h111110);
    ahb_run();                                 // writes between hits, pipelined
    xrd(24'h0ABC00);                           // still a hit (buffer unchanged)
    for (int i = 0; i < 3; i++) xrd(24'h200000 + 24'(i * 16));   // pointer was not moved by the writes
    xrd(24'h0ABC00);                           // still a hit
    xrd(24'h300000);                           // evicts line A (slot 0)
    xrd(24'h0ABC00);                           // miss
    end_test();

    begin_test("sr_qspi_xip_disabled_error_test");
    xrd(24'h456780);
    wr(A_CTRL, 32'h0000_0300);
    for (int i = 0; i < 6; i++) q_rd(dc_addr(24'($urandom)), 3'($urandom_range(0, 2)));
    q_rd(24'h456780); q_wr(24'h456784); q_rd(24'h456788);
    ahb_run();                                 // all errors, no flash transfer
    chk("csn_no_transfer_xip_off", 1, csn);
    rd(A_STATUS);
    wr(A_CTRL, 32'h0000_0301);
    xrd(24'h456780);                           // CTRL write invalidated: miss
    end_test();

    begin_test("sr_qspi_ahb_back_to_back_test");
    set_cfg(2, 8'h6B, 8, 0);
    other_max = 3;
    begin
      automatic bit [23:0] A = 24'h5A0000, B = 24'h5A0010, C = 24'hA50020;
      // pipelined: miss, hits, miss, write error, hits, read across lines, SEQ
      q_rd(A); q_rd(A + 4, 3'd2, 2'b11); q_rd(A + 8, 3'd2, 2'b11); q_rd(B); q_rd(A + 12);
      q_wr(B + 4); q_rd(B + 4); q_rd(C, 3'd0); q_rd(C + 1, 3'd0); q_rd(A); q_rd(B + 8, 3'd1);
      ahb_run();
      // BUSY / IDLE / other-slave transfers (not accepted) between ours
      q_rd(A); q_busy(); q_rd(B); q_idle(2); q_rd(C); q_other(2); q_rd(A + 4); q_other(1);
      q_rd(24'h010100); q_other(1); q_rd(B); q_idle(1); q_wr(C); q_other(3); q_rd(C);
      ahb_run();
      // hsel with htrans IDLE only
      q_idle(5); ahb_run();
      for (int r = 0; r < 20; r++) begin
        automatic int k = $urandom_range(0, 9);
        if (k < 5) q_rd(dc_addr((($urandom_range(0, 1) == 0) ? A : B) + 24'($urandom_range(0, 15))), 3'($urandom_range(0, 2)), {1'b1, 1'($urandom)});
        else if (k == 5) q_rd(dc_addr(24'($urandom)));
        else if (k == 6) q_wr(dc_addr(24'($urandom)));
        else if (k == 7) q_other(1);
        else if (k == 8) q_busy();
        else q_idle(1);
      end
      ahb_run();
    end
    other_max = 0;
    end_test();

    // ====================================================== F8 manual transfer
    begin_test("sr_qspi_manual_byte_test");
    do_reset();
    for (int dv = 0; dv <= 3; dv++) begin
      automatic bit [23:0] fa = 24'($urandom);
      set_div(dv);
      wr(A_CTRL, 32'h0000_0300);
      // manual 0x03 read: cmd, 3 address bytes, 4 data bytes
      man_byte(8'h03, 1, 8'hFF);
      man_byte(fa[23:16], 1, 8'hFF);
      man_byte(fa[15:8], 1, 8'hFF);
      man_byte(fa[7:0], 1, 8'hFF);
      for (int i = 0; i < 4; i++) man_byte(8'($urandom), i != 3, fbyte(fa + 24'(i)));
      checks++;
      if (fl_log.size() == 1) chk("flash_addr_manual_read", fa, fl_log[0].addr);
      pop_frec("manual_03", 8'h03, 64);
      // single bytes with keep_cs = 0 (unknown command 0x06: flash ignores)
      man_byte(8'h06, 0, 8'hFF);
      pop_frec("manual_06", 8'h06, 8);
      man_byte(8'h05, 0, 8'hFF);
      pop_frec("manual_05", 8'h05, 8);
    end
    set_div(0);
    wr(A_CTRL, 32'h0000_0301);
    end_test();

    begin_test("sr_qspi_manual_keep_cs_test");
    wr(A_CTRL, 32'h0000_0300);
    begin
      automatic int f0 = csn_falls;
      man_byte(8'h9F, 1, 8'hFF);
      chk("csn_low_keep_cs", 0, csn);
      cyc(10);
      chk("csn_still_low_keep_cs", 0, csn);
      man_byte(8'h00, 1, ID0);
      man_byte(8'h00, 1, ID1);
      cyc($urandom_range(0, 20));
      man_byte(8'h00, 0, ID2);
      chk("csn_high_after_keep_cs_0", 1, csn);
      chk("csn_falls_in_keep_cs_sequence", 1, csn_falls - f0);
      pop_frec("manual_9F", 8'h9F, 32);
      // keep_cs from the register: write keep_cs first, start later with tx only strobes
      wr(A_MANUAL, 32'h0000_0200, 4'b0010);        // keep_cs = 1, no start
      rd(A_MANUAL);
      man_byte(8'h9F, 1, 8'hFF);
      man_byte(8'hA5, 0, ID0);
      pop_frec("manual_9F_2", 8'h9F, 16);
    end
    wr(A_CTRL, 32'h0000_0301);
    end_test();

    begin_test("sr_qspi_manual_ignored_test");
    begin
      int f0;
      // (a) start with xip_en = 1: no transfer, no busy, no IP, buffer kept
      wr(A_CTRL, 32'h0000_0301);
      xrd(24'h0C0C00);
      f0 = csn_falls;
      wr(A_MANUAL, 32'h0000_0105);
      cyc(40);
      chk("csn_falls_start_with_xip", 0, csn_falls - f0);
      rd(A_STATUS);
      rd(A_IP);
      xrd(24'h0C0C04);                           // still a hit (not an accepted transfer)
      // (b) start while busy: ignored (same tx / keep_cs written again)
      wr(A_CTRL, 32'h0000_0300);
      set_div(3);
      f0 = csn_falls;
      man_start(8'h9F, 0);
      for (int i = 0; i < 6; i++) begin
        wr(A_MANUAL, {22'b0, 1'b0, 1'b1, 8'h9F}, 4'b0011);   // model ignores (busy)
        cyc($urandom_range(0, 4));
      end
      man_finish(8'hFF, 0);
      pop_frec("manual_9F_once", 8'h9F, 8);
      chk("csn_falls_start_while_busy", 1, csn_falls - f0);
      wr(A_IP, 1);
      cyc(80);
      rd(A_IP);                                  // no second done event
      rd(A_STATUS);
      checks++;
      if (fl_log.size() != 0) begin report("extra_manual_transfer", "none", "present"); fl_log.delete(); end
      set_div(0);
      wr(A_CTRL, 32'h0000_0301);
    end
    end_test();

    // ====================================================== F9 interrupt
    begin_test("sr_qspi_irq_test");
    wr(A_CTRL, 32'h0000_0300);
    wr(A_IP, 1);
    wr(A_IE, 1);
    begin
      int t_start, prev_busy_c, busy0_c, w;
      bit [31:0] r;
      man_start(8'h05, 0);
      t_start = apb_acc_c;
      prev_busy_c = t_start;
      forever begin
        apb(1'b0, A_STATUS, 0, 0, r, w);
        if (r[0] == 0) begin busy0_c = apb_acc_c; break; end
        prev_busy_c = apb_acc_c;
        if (apb_acc_c - t_start > 2000) begin report("STATUS.busy", "falls", "stuck"); break; end
      end
      // irq (IE = 1) rises together with busy falling
      chk_rng("irq_rise_vs_busy_fall(cycle)", prev_busy_c + 1, busy0_c, irq_rise_c);
      m_busy = 0; m_ip = 1; m_rx = 8'hFF;
      pop_frec("manual_05", 8'h05, 8);
      rd(A_IP);
      chk("irq_level", 1, irq);
      cyc(30);
      chk("irq_level_held", 1, irq);
      wr(A_IE, 0);  chk("irq_IE0", 0, irq);
      wr(A_IE, 1);  chk("irq_IE1", 1, irq);
      wr(A_IP, 1);  chk("irq_after_clear", 0, irq);
      rd(A_IP);
      // IE = 0: IP still set, irq low
      wr(A_IE, 0);
      man_byte(8'h05, 0, 8'hFF);
      pop_frec("manual_05b", 8'h05, 8);
      chk("irq_masked", 0, irq);
      wr(A_IE, 1);
      chk("irq_unmasked", 1, irq);
      // combinational relation irq = IE & IP in the IP read cycle
      wr(A_IP, 1);
      wr(A_IE, 0);
    end
    wr(A_CTRL, 32'h0000_0301);
    end_test();

    begin_test("sr_qspi_ip_w1c_test");
    wr(A_CTRL, 32'h0000_0300);
    wr(A_IE, 1);
    man_byte(8'h05, 0, 8'hFF);
    pop_frec("manual_05", 8'h05, 8);
    wr(A_IP, 32'hFFFF_FFFE);  rd(A_IP);          // writing 0 does not clear
    wr(A_IP, 32'h0000_0001, 4'b0000); rd(A_IP);  // pstrb = 0: no effect
    wr(A_IP, 32'h0000_0001, 4'b1110); rd(A_IP);  // byte 0 not strobed
    wr(A_IP, 32'h0000_0001, 4'b0001); rd(A_IP);  // cleared
    // a done event in the same cycle as a W1C write wins
    begin
      int t0, L, c, w;
      bit [31:0] r;
      // calibrate: cycles from the MANUAL write's access cycle to irq rising
      man_start(8'h05, 0);
      t0 = apb_acc_c;
      for (int i = 0; i < 1000 && irq !== 1'b1; i++) cyc(1);
      cyc(1);
      L = irq_rise_c - t0;          // IP set at the edge ending cycle t0 + L - 1
      man_finish(8'hFF, 0);
      pop_frec("manual_05_cal", 8'h05, 8);
      for (int delta = -2; delta <= 2; delta++) begin
        // IP = 1 here; W1C write with access phase in cycle c
        man_start(8'h05, 0);
        t0 = apb_acc_c;
        c = t0 + L - 1 + delta;
        cyc((c - 1) - cycn);
        apb(1'b1, A_IP, 32'h1, 4'b0001, r, w);
        chk($sformatf("w1c_access_cycle(delta=%0d)", delta), c, apb_acc_c);
        // wait for the end of the byte, then IP: 1 if the clear was not after the set
        for (int i = 0; i < 2000; i++) begin apb(1'b0, A_STATUS, 0, 0, r, w); if (r[0] == 0) break; end
        m_busy = 0; m_rx = 8'hFF;
        apb(1'b0, A_IP, 0, 0, r, w);
        chk($sformatf("IP_after_w1c_vs_done(delta=%0d)", delta), delta <= 0 ? 1 : 0, r[0]);
        chk("irq_eq_IE_and_IP", r[0], irq);
        m_ip = r[0];
        pop_frec("manual_05_sweep", 8'h05, 8);
        // make sure IP = 1 for the next round
        if (!m_ip) begin man_byte(8'h05, 0, 8'hFF); pop_frec("manual_05_re", 8'h05, 8); end
      end
    end
    wr(A_IP, 1);
    wr(A_IE, 0);
    wr(A_CTRL, 32'h0000_0301);
    end_test();

    // ====================================================== F10 buffer invalidation
    begin_test("sr_qspi_invalidate_manual_test");
    // note: entering / leaving manual mode needs CTRL writes, which invalidate as
    // well, so the manual-transfer invalidation is checked together with them;
    // an ignored start (xip_en = 1) must not invalidate (manual_ignored_test).
    do_reset();
    for (int i = 0; i < 4; i++) xrd(24'h0F0000 + 24'(i * 16));
    for (int i = 0; i < 4; i++) xrd(24'h0F0004 + 24'(i * 16));   // hits
    wr(A_CTRL, 32'h0000_0300);
    man_byte(8'h9F, 0, 8'hFF);
    pop_frec("manual_9F", 8'h9F, 8);
    wr(A_CTRL, 32'h0000_0301);
    for (int i = 0; i < 4; i++) xrd(24'h0F0008 + 24'(i * 16));   // misses again
    wr(A_MANUAL, 32'h0000_0100);                                  // start with XIP on: ignored
    for (int i = 0; i < 4; i++) xrd(24'h0F000C + 24'(i * 16));   // still hits
    end_test();

    begin_test("sr_qspi_invalidate_ctrl_test");
    begin
      automatic bit [23:0] L0 = 24'hC00000;
      for (int i = 0; i < 4; i++) xrd(L0 + 24'(i * 16));
      wr(A_CTRL, ctrl_val());                                        // same value: invalidates
      for (int i = 0; i < 4; i++) xrd(L0 + 24'(i * 16 + 4));         // misses
      wr(A_CTRL, 32'hFFFF_FFFF, 4'b1000);                            // no field written: kept
      for (int i = 0; i < 4; i++) xrd(L0 + 24'(i * 16 + 8));         // hits
      wr(A_CTRL, {16'b0, m_cmd, 8'h0}, 4'b0010);                     // cmd byte only (same value)
      xrd(L0);                                                       // miss
      xrd(L0 + 4);                                                   // hit
      wr(A_CTRL, {15'b0, m_addr4, 16'h0}, 4'b0100);                  // addr4 byte only
      xrd(L0);                                                       // miss
      set_div(2);                                                    // DIV write: no invalidation
      xrd(L0 + 8);                                                   // hit
      set_div(0);
      wr(A_IE, 0); wr(A_IP, 1); wr(A_MANUAL, 0); wr(A_STATUS, 0); wr(12'h040, 32'hFFFF_FFFF);
      xrd(L0 + 12);                                                  // hit
      // mode change: the next miss uses the new settings
      set_cfg(2, 8'hEB, 6, 1);
      xrd(L0);
      set_cfg(1, 8'h3B, 8, 0, 4'b0011);
      xrd(L0 + 4);
      set_cfg(0, 8'h03, 0, 0);
      // CTRL write during a line read: the line is read again with the new settings
      for (int k = 0; k < 4; k++) begin
        automatic bit [23:0] la = {4'h9, 16'($urandom), 4'h0};
        automatic bit [7:0]  old_cmd = m_cmd;
        int        vslot;
        lat_check = 0;
        fork
          begin q_rd(dc_addr(la)); ahb_run(); end
          begin
            cyc((k == 3) ? 100 : 30 + 40 * k);   // k = 3: inside the 0x6B data phase
            vslot = (b_ptr + 3) % 4;              // victim of the waiting access (model)
            exp_pre_cmds.push_back(old_cmd);      // the discarded read
            pins_relaxed = 1;                     // contention is still checked
            if (k == 0) set_cfg(0, 8'h0B, 8, 0);
            else if (k == 1) set_cfg(2, 8'h6B, 8, 0);
            else if (k == 2) set_cfg(2, 8'hEB, 6, 1);
            else set_cfg(0, 8'h03, 0, 0);         // quad -> single while the flash drives io[3:0]
            // model: the re-read takes the next round-robin slot
            b_valid[(vslot + 1) % 4] = 1;
            b_tag[(vslot + 1) % 4] = la[23:4];
            b_ptr = (vslot + 2) % 4;
          end
        join
        lat_check = 1;
        xrd(la + 4);                               // the re-read line is valid: hit
        if (k == 2) set_cfg(2, 8'h6B, 8, 0);       // k = 3 starts from quad output
        else set_cfg(0, 8'h03, 0, 0);
      end
    end
    end_test();

    begin_test("sr_qspi_keep_cs_then_xip_test");
    for (int dv = 0; dv <= 3; dv = dv + (dv == 0 ? 1 : 2)) begin
      set_div(dv);
      set_cfg(2, 8'hEB, 6, 1);
      xrd(24'h0D0D00);
      wr(A_CTRL, ctrl_val() & 32'hFFFF_FFFE);
      man_byte(8'h9F, 1, 8'hFF);
      man_byte(8'h00, 1, ID0);
      chk("csn_held_low", 0, csn);
      wr(A_CTRL, ctrl_val() | 32'h1);              // XIP on, csn still low
      chk("csn_low_until_xip_read", 0, csn);
      exp_pre_cmds.push_back(8'h9F);               // the manual session ends first
      lat_check = 0;
      xrd(24'h0D0D04);                             // csn high for DIV + 1 cycles, then line read
      lat_check = 1;
      xrd(24'h0D0D08);                             // hit
    end
    set_div(0);
    set_cfg(0, 8'h03, 0, 0);
    end_test();

    // ====================================================== random traffic
    begin_test("sr_qspi_random_test");
    begin
      bit [23:0] hot[8];
      for (int i = 0; i < 8; i++) hot[i] = {8'($urandom), 12'($urandom), 4'h0};
      for (int it = 0; it < 350; it++) begin
        automatic int k = $urandom_range(0, 99);
        if (k < 55) begin
          // a pipelined AHB burst of 1-8 transfers
          automatic int n = $urandom_range(1, 8);
          other_max = $urandom_range(0, 2);
          for (int j = 0; j < n; j++) begin
            automatic int t = $urandom_range(0, 19);
            if (t < 12) q_rd(dc_addr(hot[$urandom_range(0, 7)] + 24'($urandom_range(0, 15))), 3'($urandom_range(0, 2)), {1'b1, 1'($urandom)});
            else if (t < 14) q_rd(dc_addr(24'($urandom)), 3'($urandom_range(0, 2)));
            else if (t == 14) q_wr(dc_addr(24'($urandom)));
            else if (t == 15) q_other(1);
            else if (t == 16) q_busy();
            else q_idle(1);
          end
          ahb_run();
        end else if (k < 65) begin
          // new XIP configuration
          automatic int c = $urandom_range(0, 5);
          case (c)
            0: set_cfg(0, 8'h03, 0, 0);
            1: set_cfg(0, 8'h0B, $urandom_range(1, 15), 0);
            2: set_cfg(1, 8'h3B, $urandom_range(0, 15), 0);
            3: set_cfg(2 + $urandom_range(0, 1), 8'h6B, $urandom_range(0, 15), 0);
            4: set_cfg(2 + $urandom_range(0, 1), 8'hEB, $urandom_range(2, 15), 1);
            default: wr(A_CTRL, ctrl_val(), 4'b1000);   // no field: no invalidation
          endcase
        end else if (k < 72) begin
          set_div($urandom_range(0, 3));
        end else if (k < 80) begin
          rd(A_STATUS);
        end else if (k < 86) begin
          // manual sequence (read ID or a short manual read), then back to XIP
          automatic bit [31:0] saved = ctrl_val();
          wr(A_CTRL, saved & 32'hFFFF_FFFE);
          if ($urandom_range(0, 1) == 0) begin
            man_byte(8'h9F, 1, 8'hFF);
            man_byte(8'($urandom), 0, ID0);
            pop_frec("rand_9F", 8'h9F, 16);
          end else begin
            automatic bit [23:0] fa = 24'($urandom);
            man_byte(8'h03, 1, 8'hFF);
            man_byte(fa[23:16], 1, 8'hFF);
            man_byte(fa[15:8], 1, 8'hFF);
            man_byte(fa[7:0], 1, 8'hFF);
            man_byte(8'h00, 0, fbyte(fa));
            pop_frec("rand_03", 8'h03, 40);
          end
          wr(A_IP, 1);
          wr(A_CTRL, saved);
        end else if (k < 92) begin
          // other registers
          automatic int r = $urandom_range(0, 3);
          if (r == 0) begin wr(A_IE, $urandom); rd(A_IE); end
          else if (r == 1) begin wr(A_MANUAL, $urandom & 32'hFFFF_FEFF); rd(A_MANUAL); end
          else if (r == 2) begin wr({$urandom_range(7, 1023), 2'b00}, $urandom); end
          else rd(A_CTRL);
        end else begin
          // hot line rotation (new working set)
          hot[$urandom_range(0, 7)] = {8'($urandom), 12'($urandom), 4'h0};
        end
      end
      other_max = 0;
    end
    end_test();

    cyc(5);
    $display("[test] %-34s %s (%0d csn-high intervals with non-idle pins, all tests)",
             "sr_qspi_idle_pins_test(monitor)", idle_errs == 0 ? "ok" : "BAD", idle_errs);
    if (idle_errs != 0) $display("  longest non-idle stretch while csn high: %0d clk cycles", idle_bad_max);
    $display("XIP accesses: %0d hits, %0d misses, %0d errors", n_hit, n_miss, n_err);
    if (errs == 0)
      $display("PASS sr_qspi_tb: 26 tests, %0d checks, 0 mismatches", checks);
    else
      $display("sr_qspi_tb: %0d mismatches in %0d checks", errs, checks);
    $finish;
  end
endmodule
