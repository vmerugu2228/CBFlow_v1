`timescale 1ns/1ps
// =============================================================================
// Independent self-checking testbench for sr_i2c (SR-E1 I2C0 master).
// Written from the specification only (spec/sr_i2c.spec.yaml, spec/sr_i2c_regs.rdl,
// work/ctx.md, work/decisions.md, work/periph_conv.md incl. the paddr[1:0] rule,
// uarch.md section 9, design specification section 6, I2C-bus specification).
// The RTL was not read.
// Simulator: Verilator 5 --binary --timing --assert. One module, no includes.
// Output: "FAIL <test> <time> <signal> exp=<> got=<>" per mismatch; one line
// starting with PASS at the end when everything matched.
// Contents: APB4 master BFM; open-drain wired-AND bus; I2C slave model (7-bit
// address match, ack / nack, register-less read data queue, clock stretching);
// second-master model (contending address byte) and SDA override (arbitration);
// bus checker with quarter-period timing per decisions D7 / D8; status model.
// =============================================================================
module tb;
  localparam logic [11:0] A_CTRL = 12'h000, A_DIV = 12'h004, A_CMD = 12'h008, A_TX = 12'h00C,
                          A_RX = 12'h010, A_ST = 12'h014;
  localparam longint TIMEOUT_CYC = 3_000_000;
  localparam int K_START = 1, K_RSTART = 2, K_STOP = 3, K_ADDR = 4, K_WR = 5, K_RD = 6, K_IGN = 7;
  localparam int S_IDLE = 0, S_ADDR = 1, S_WR = 2, S_RD = 3, S_IGN = 4;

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
  wire         irq, scl_oe, sda_oe;
  logic        s_scl_low = 0, s_sda_low = 0;    // slave model drives (open drain)
  logic        m2_scl_low = 0, m2_sda_low = 0;  // second master / override drives
  wire         scl = !(scl_oe === 1'b1 || s_scl_low || m2_scl_low);   // wired-AND with pull-up
  wire         sda = !(sda_oe === 1'b1 || s_sda_low || m2_sda_low);

  sr_i2c dut (
    .clk(clk), .rst(rst),
    .s_apb_psel(psel), .s_apb_penable(penable), .s_apb_pwrite(pwrite), .s_apb_pprot(pprot),
    .s_apb_paddr(paddr), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
    .s_apb_pready(pready), .s_apb_prdata(prdata), .s_apb_pslverr(pslverr),
    .irq(irq), .scl_i(scl), .scl_oe(scl_oe), .sda_i(sda), .sda_oe(sda_oe));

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

  // ------------------------------------------------------------ model state
  int  m_div = 0;
  bit  m_en = 0, m_ien = 0;
  function automatic int hq();
    return m_div + 1;
  endfunction

  // ------------------------------------------------------------ bus agent: slave + checker + second master
  bit          mon_en = 0, tim_en = 1, no_ack_chk = 0;
  logic [6:0]  sl_addr = 7'h50;
  int          sl_nack_after = -1, sl_nwr = 0;
  logic [7:0]  sl_rd_q[$];
  int          st_mode = 0, st_cyc = 0, st_cnt = 0;
  bit          st_used = 0;
  logic [15:0] bus_log[$], exp_log[$];
  logic        p_scl = 1, p_sda = 1, p_sda_oe = 0, p_scl_oe = 0, rise_sda = 1;
  longint      oe_rel_t = 0, sda_rel_t = 0, t_scl_hi = 0;
  longint      t_scl_fall = 0, t_scl_rise = 0, t_prev_rise = -1, t_sda_fall = 0, t_sda_rise = 0, st_rel_t = -100;
  bit          bit_cand = 0, start_pending = 0, owned = 0, rise_stretched = 0, matched = 0, rw = 0;
  int          bp = 0, state = S_IDLE, n_start = 0, n_stop = 0;
  logic [7:0]  sh = 0, rbyte = 0;
  // second master: mode 1 = contending byte from the next START, mode 2 = SDA override at bit ovr_bp
  int          m2_mode = 0, ovr_bp = 0;
  bit          m2_armed = 0, m2_active = 0, m2_won = 0, m2_lost = 0, ovr_on = 0;
  logic [7:0]  m2_byte = 0;
  bit          chk_t;

  function automatic logic [15:0] ev(int kind, logic ack, logic [7:0] b);
    return {4'(kind), 3'b000, ack, b};
  endfunction
  function automatic logic [7:0] next_rd();
    if (sl_rd_q.size() == 0) return 8'hFF;
    return sl_rd_q.pop_front();
  endfunction
  function automatic void stretch_maybe();
    int k;
    if (st_mode != 0 && state != S_IDLE) begin
      k = (st_mode == 1) ? st_cyc : ($urandom % (st_cyc + 1));
      if (k > 0) begin s_scl_low = 1; st_cnt = k; st_used = 1; end
    end
  endfunction

  function automatic void commit_bit(logic b);
    bp++;
    case (state)
      S_ADDR: begin
        if (bp <= 8) sh = {sh[6:0], b};
        if (bp == 8) begin matched = (sh[7:1] == sl_addr); rw = sh[0]; if (matched) s_sda_low = 1; end
        if (bp == 9) begin
          bus_log.push_back(ev(K_ADDR, b, sh)); s_sda_low = 0;
          if (!matched) state = S_IGN;
          else if (rw) begin state = S_RD; rbyte = next_rd(); s_sda_low = !rbyte[7]; end
          else begin state = S_WR; sl_nwr = 0; end
        end
      end
      S_WR: begin
        if (bp <= 8) sh = {sh[6:0], b};
        if (bp == 8 && (sl_nack_after < 0 || sl_nwr < sl_nack_after)) s_sda_low = 1;
        if (bp == 9) begin bus_log.push_back(ev(K_WR, b, sh)); sl_nwr++; s_sda_low = 0; end
      end
      S_RD: begin
        if (bp <= 7) s_sda_low = !rbyte[7 - bp];
        if (bp == 8) s_sda_low = 0;
        if (bp == 9) begin
          bus_log.push_back(ev(K_RD, b, rbyte));
          if (b == 1'b0) begin rbyte = next_rd(); s_sda_low = !rbyte[7]; end
          else begin state = S_IGN; s_sda_low = 0; end
        end
      end
      S_IGN: begin
        if (bp <= 8) sh = {sh[6:0], b};
        if (bp == 9) bus_log.push_back(ev(K_IGN, b, sh));
      end
      default: ;
    endcase
    if (bp == 9) bp = 0;
  endfunction

  always @(negedge clk) begin
    if (!mon_en || rst) begin
      p_scl = scl; p_sda = sda; p_sda_oe = sda_oe; bit_cand = 0; start_pending = 0; owned = 0; bp = 0;
      state = S_IDLE; s_sda_low = 0; s_scl_low = 0; st_cnt = 0;
    end else begin
      chk_t = tim_en && (m_div >= 2) && (st_mode == 0) && (m2_mode == 0);
      if (st_cnt > 0) begin st_cnt--; if (st_cnt == 0) begin s_scl_low = 0; st_rel_t = cyc; end end
      if (sda !== p_sda) begin if (sda) t_sda_rise = cyc; else t_sda_fall = cyc; end
      if (scl_oe !== 1'b1 && p_scl_oe === 1'b1) oe_rel_t = cyc;
      if (sda_oe !== 1'b1 && p_sda_oe === 1'b1) sda_rel_t = cyc;
      p_scl_oe = scl_oe;
      // START / repeated START: SDA falls while SCL stays high
      if (p_scl && scl && p_sda && !sda) begin
        bus_log.push_back(ev(owned ? K_RSTART : K_START, 0, 8'h0)); n_start++;
        if (chk_t && owned) begin
          if (sda_rel_t > t_scl_fall) chk("rstart_sda_release_to_scl_rise_cycles", hq(), t_scl_rise - sda_rel_t);
          chk("rstart_scl_rise_to_sda_fall_cycles", hq(), cyc - t_scl_rise);
        end
        owned = 1; state = S_ADDR; bp = 0; sh = 0; s_sda_low = 0; bit_cand = 0; start_pending = 1;
        t_scl_hi = cyc;
        if (m2_mode == 1 && m2_armed) begin m2_active = 1; m2_armed = 0; end
      end
      // STOP: SDA rises while SCL stays high
      else if (p_scl && scl && !p_sda && sda) begin
        bus_log.push_back(ev(K_STOP, 0, 8'h0)); n_stop++;
        if (chk_t && !m2_active && !ovr_on) begin
          chk("stop_scl_rise_to_sda_rise_cycles", hq(), cyc - t_scl_rise);
          if (t_sda_fall > t_scl_fall) chk("stop_sda_low_to_scl_rise_cycles", hq(), t_scl_rise - t_sda_fall);
        end
        owned = 0; state = S_IDLE; bp = 0; s_sda_low = 0; bit_cand = 0; start_pending = 0;
      end
      // SCL rising edge
      if (!p_scl && scl) begin
        if (bp >= 1 && bp <= 8) begin
          if (chk_t) begin
            chk("scl_low_time_cycles", 2 * hq(), cyc - t_scl_fall);
            chk("scl_period_cycles", 4 * hq(), cyc - t_scl_rise);
          end else if (tim_en && m_div < 2 && st_mode == 0 && m2_mode == 0)
            chk_range("scl_period_cycles(div<2)", 4 * hq(), 4 * hq() + 4, cyc - t_scl_rise);
        end
        // stretched rise: the slave released after the master's first high quarter elapsed
        rise_stretched = st_used && (cyc - st_rel_t <= 1) && (cyc - oe_rel_t >= hq() + 1);
        st_used = 0;
        t_prev_rise = t_scl_rise; t_scl_rise = cyc; t_scl_hi = cyc; rise_sda = sda; bit_cand = 1;
        if (state == S_RD && bp < 8) chk("master_releases_sda_in_read_bit", 0, sda_oe);
        if ((state == S_ADDR || state == S_WR) && bp == 8 && !no_ack_chk) chk("master_releases_sda_in_ack_bit", 0, sda_oe);
        if (m2_mode == 1 && m2_active && bp < 8 && !m2_sda_low && !sda) begin
          m2_active = 0; m2_lost = 1;                     // the second master lost and withdraws
        end
      end
      // SCL falling edge: commit the bit sampled at the rise (SDA stayed stable)
      if (p_scl && !scl) begin
        if (start_pending) begin
          start_pending = 0;
          if (chk_t) chk("start_sda_fall_to_scl_fall_cycles", hq(), cyc - t_sda_fall);
          t_scl_fall = cyc;
          stretch_maybe();
        end else if (bit_cand) begin
          if (chk_t) chk("scl_high_time_cycles", 2 * hq(), cyc - t_scl_rise);
          if (rise_stretched && tim_en) chk_range("scl_high_after_stretch_cycles", hq() + 1, hq() + 4, cyc - t_scl_rise);
          t_scl_fall = cyc;
          commit_bit(rise_sda);
          stretch_maybe();
        end else t_scl_fall = cyc;
        bit_cand = 0;
      end
      // master SDA changes inside a byte: a quarter period after SCL fell
      if (sda_oe !== p_sda_oe && chk_t && !scl && bp >= 1 && bp <= 8)
        chk($sformatf("master_sda_change_after_scl_fall_cycles(bit %0d)", bp), hq(), cyc - t_scl_fall);
      // second master: contending address byte
      if (m2_mode == 1 && m2_active) begin
        if (bp >= 8) begin m2_active = 0; m2_sda_low = 0; end
        else if (!scl) m2_sda_low = !m2_byte[7 - bp];
        if (scl && cyc - t_scl_hi > 8 * hq() + 20) begin m2_sda_low = 0; m2_active = 0; m2_won = 1; end
      end
      if (m2_mode == 1 && !m2_active) m2_sda_low = 0;
      // SDA override: pull SDA low during bit ovr_bp of the current byte
      if (m2_mode == 2 && m2_armed) begin
        if (!ovr_on && !scl && bp == ovr_bp) begin ovr_on = 1; m2_sda_low = 1; end
        else if (ovr_on && bp != ovr_bp) begin ovr_on = 0; m2_sda_low = 0; m2_armed = 0; end
        else if (ovr_on && scl && cyc - t_scl_hi > 8 * hq() + 20) begin
          ovr_on = 0; m2_sda_low = 0; m2_armed = 0; m2_won = 1;
        end
      end
      p_scl = scl; p_sda = sda; p_sda_oe = sda_oe;
    end
  end

  // ------------------------------------------------------------ helpers
  task automatic do_reset();
    mon_en = 0;
    m2_scl_low = 0; m2_sda_low = 0; m2_mode = 0; m2_armed = 0; m2_active = 0; ovr_on = 0;
    @(posedge clk); #1; rst = 1'b1;
    repeat (4) @(posedge clk);
    #1; rst = 1'b0;
    m_div = 0; m_en = 0; m_ien = 0;
    sl_addr = 7'h50; sl_nack_after = -1; sl_rd_q.delete(); st_mode = 0; st_cyc = 0; tim_en = 1;
    bus_log.delete(); exp_log.delete(); n_start = 0; n_stop = 0; m2_won = 0; m2_lost = 0;
    repeat (2) @(posedge clk);
    mon_en = 1;
  endtask
  task automatic wait_bp(input int k);
    longint t;
    t = cyc + 100000;
    while (bp < k && cyc < t) @(posedge clk);
    chk("wait_bit_position_reached", 1, bp >= k);
  endtask
  task automatic bus_free();                    // after an abort: the bus is idle (no STOP was seen)
    owned = 0; state = S_IDLE; bp = 0; s_sda_low = 0; bit_cand = 0;
  endtask
  task automatic set_ctrl(input bit en, input bit ien);
    m_en = en; m_ien = ien;
    wr(A_CTRL, {30'h0, ien, en});
  endtask
  task automatic set_div(input int d);
    m_div = d; wr(A_DIV, d);
  endtask
  task automatic cmd(input bit s, input bit p, input bit r, input bit w, input bit nk);
    wr(A_CMD, {27'h0, nk, w, r, p, s});
  endtask
  task automatic wait_done(output logic [31:0] st, input longint lim = 300000);
    longint t;
    t = cyc + lim;
    do begin rd(A_ST, st); end while (!st[4] && cyc < t);
    chk("STATUS.done_reached", 1, st[4]);
    chk("STATUS.tip_after_done", 0, st[1]);
  endtask
  // one command, wait for done, clear done; returns STATUS read when done
  task automatic do_cmd(input bit s, input bit p, input bit r, input bit w, input bit nk, output logic [31:0] st);
    logic [31:0] v;
    cmd(s, p, r, w, nk);
    if ((r || w) && m_div >= 2) begin rd(A_ST, v); chk("STATUS.tip_running", 1, v[1]); end
    wait_done(st);
    if (p && !st[3]) chk("done_after_stop(last bus event)", K_STOP, bus_log.size() ? bus_log[bus_log.size()-1][15:12] : 0);
    wr(A_ST, 32'h10);
  endtask
  task automatic chk_log(input string sig);
    chk({sig, "_bus_events"}, exp_log.size(), bus_log.size());
    for (int i = 0; i < exp_log.size() && i < bus_log.size(); i++)
      chk($sformatf("%s_event[%0d](kind,ack,byte)", sig, i), exp_log[i], bus_log[i]);
    exp_log.delete(); bus_log.delete();
  endtask
  task automatic chk_lines_released(input string sig);
    chk({sig, "_scl_oe"}, 0, scl_oe); chk({sig, "_sda_oe"}, 0, sda_oe);
  endtask
  // write transaction: START, address byte, data bytes, optional STOP
  task automatic txn_write(input logic [6:0] a, input logic [7:0] data[$], input bit stop, input string sig);
    logic [31:0] st;
    bit          am;
    am = (a == sl_addr);
    wr(A_TX, {a, 1'b0});
    do_cmd(1, stop && data.size() == 0, 0, 1, 0, st);
    exp_log.push_back(ev(K_START, 0, 0)); exp_log.push_back(ev(K_ADDR, !am, {a, 1'b0}));
    chk({sig, "_rx_ack_addr"}, !am, st[2]);
    foreach (data[i]) begin
      wr(A_TX, ($urandom & 32'hFFFF_FF00) | {24'h0, data[i]});
      do_cmd(0, stop && i == data.size() - 1, 0, 1, 0, st);
      exp_log.push_back(ev(am ? K_WR : K_IGN, !am || !(sl_nack_after < 0 || i < sl_nack_after), data[i]));
      chk($sformatf("%s_rx_ack_data%0d", sig, i), !am || !(sl_nack_after < 0 || i < sl_nack_after), st[2]);
    end
    if (stop) exp_log.push_back(ev(K_STOP, 0, 0));
  endtask
  // read transaction (bus already owned or not): (repeated) START + address|1, n reads, last nack, STOP
  task automatic txn_read(input logic [6:0] a, input int n, input bit rstart, input bit stop, input string sig);
    logic [31:0] st, v;
    logic [7:0]  b[$];
    logic [7:0]  x;
    for (int i = 0; i < n; i++) begin x = $urandom; b.push_back(x); sl_rd_q.push_back(x); end
    wr(A_TX, {a, 1'b1});
    do_cmd(1, 0, 0, 1, 0, st);
    exp_log.push_back(ev(rstart ? K_RSTART : K_START, 0, 0)); exp_log.push_back(ev(K_ADDR, 0, {a, 1'b1}));
    chk({sig, "_rx_ack_addr_rd"}, 0, st[2]);
    for (int i = 0; i < n; i++) begin
      do_cmd(0, stop && i == n - 1, 1, 0, i == n - 1, st);
      exp_log.push_back(ev(K_RD, i == n - 1, b[i]));
      rd(A_RX, v); chk($sformatf("%s_RXDATA[%0d]", sig, i), {24'h0, b[i]}, v);
    end
    if (stop) exp_log.push_back(ev(K_STOP, 0, 0));
  endtask
  task automatic rand_bytes(output logic [7:0] q[$], input int n);
    logic [7:0] x;
    q.delete();
    for (int i = 0; i < n; i++) begin x = $urandom; q.push_back(x); end
  endtask
  // random transaction against the slave model
  task automatic rand_txn(input string sig);
    logic [7:0]  d[$];
    logic [6:0]  a;
    logic [31:0] st;
    bit          am, rdp;
    am = ($urandom % 5) != 0;
    a = am ? sl_addr : (sl_addr ^ 7'(1 + $urandom % 127));
    rdp = am && ($urandom % 2);
    rand_bytes(d, $urandom % 4);
    txn_write(a, d, !rdp && ($urandom % 2), sig);
    if (rdp) txn_read(a, 1 + $urandom % 3, 1, 1, sig);
    else if (exp_log[exp_log.size()-1][15:12] != K_STOP) begin
      do_cmd(0, 1, 0, 0, 0, st); exp_log.push_back(ev(K_STOP, 0, 0));
    end
    wait_cyc(4 * hq());
    chk_log(sig);
    rd(A_ST, st); chk({sig, "_STATUS_idle"}, 0, st & 32'h1B);
    chk_lines_released(sig);
  endtask

  // =========================================================== F1 register access
  task automatic t_reg_reset();
    begin_test("sr_i2c_reg_reset_test");
    do_reset();
    chk("scl_oe_reset", 0, scl_oe); chk("sda_oe_reset", 0, sda_oe); chk("irq_reset", 0, irq);
    rchk(A_CTRL, 0, "CTRL"); rchk(A_DIV, 0, "DIV"); rchk(A_CMD, 0, "CMD_reads0"); rchk(A_TX, 0, "TXDATA");
    rchk(A_RX, 0, "RXDATA"); rchk(A_ST, 0, "STATUS"); rchk(12'h018, 0, "off_0x18"); rchk(12'h01C, 0, "off_0x1C");
    repeat (3) begin
      wr(A_DIV, $urandom); wr(A_TX, $urandom); wr(A_CTRL, $urandom & 32'h2);
      do_reset();
      rchk(A_CTRL, 0, "CTRL"); rchk(A_DIV, 0, "DIV"); rchk(A_TX, 0, "TXDATA"); rchk(A_ST, 0, "STATUS");
      chk("scl_oe_reset", 0, scl_oe); chk("sda_oe_reset", 0, sda_oe);
    end
    end_test();
  endtask

  task automatic t_reg_access();
    logic [31:0] ctrl, dv, txd, v, val;
    logic [3:0]  st;
    int          op;
    begin_test("sr_i2c_reg_access_test");
    do_reset();
    wr(A_CTRL, 32'hFFFF_FFFE); rchk(A_CTRL, 32'h2, "CTRL_reserved_read0");
    wr(A_CTRL, 0);
    wr(A_DIV, 32'hFFFF_FFFF); rchk(A_DIV, 32'hFFFF, "DIV_reserved_read0");
    wr(A_DIV, 32'h0000_1234, 4'b0010); rchk(A_DIV, 32'h0000_12FF, "DIV_pstrb_byte1");
    wr(A_DIV, 32'h0000_0056, 4'b0001); rchk(A_DIV, 32'h0000_1256, "DIV_pstrb_byte0");
    wr(A_DIV, 32'h0000_ABCD, 4'b0000); rchk(A_DIV, 32'h0000_1256, "DIV_pstrb0_no_change");
    wr(A_TX, 32'hFFFF_FFA5); rchk(A_TX, 32'hA5, "TXDATA_reserved_read0");
    wr(A_TX, 32'h0000_005A, 4'b1110); rchk(A_TX, 32'hA5, "TXDATA_pstrb[0]=0_no_change");
    wr(A_RX, 32'hFF); rchk(A_RX, 0, "RXDATA_read_only");
    wr(A_ST, 32'hFFFF_FFFF); rchk(A_ST, 0, "STATUS_ro_and_w1c_nothing_pending");
    wr(A_CMD, 32'hFFFF_FFFF); rchk(A_CMD, 0, "CMD_reads0(disabled: ignored)");
    chk("no_bus_activity_cmd_disabled", 0, n_start);
    // paddr[1:0] ignored; pstrb = 0 write to CMD has no effect
    wr(A_DIV, 32'h31); rchk(12'h005, 32'h31, "DIV@0x005"); rchk(12'h007, 32'h31, "DIV@0x007");
    wr(12'h00E, 32'h3C); rchk(A_TX, 32'h3C, "TXDATA_written@0x00E");
    wr(12'h002, 32'h1); rchk(A_CTRL, 32'h1, "CTRL_written@0x002"); m_en = 1;
    wr(A_CMD, 32'h1, 4'h0); wait_cyc(300);
    chk("no_start_on_pstrb0_cmd", 0, n_start); rchk(A_ST, 0, "STATUS_after_pstrb0_cmd");
    wr(12'h009, 32'h1, 4'h0); wait_cyc(300); chk("no_start_on_pstrb0_cmd@0x009", 0, n_start);
    wr(A_CTRL, 0); m_en = 0; wr(A_DIV, 0);
    // randomized register traffic (enable kept 0: CMD writes are ignored)
    ctrl = 0; dv = 0; txd = 32'h3C;
    repeat (200) begin
      op = $urandom % 5; val = $urandom; st = 4'($urandom); if ($urandom % 2) st = 4'hF;
      case (op)
        0: begin val[0] = 0; wr(A_CTRL, val, st); if (st[0]) ctrl = val & 32'h2; end
        1: begin wr(A_DIV, val, st); for (int b = 0; b < 2; b++) if (st[b]) dv[8*b +: 8] = val[8*b +: 8]; end
        2: begin wr(A_TX, val, st); if (st[0]) txd = val & 32'hFF; end
        3: begin wr(A_CMD, val, st); rd(A_CMD, v); chk("CMD_reads0", 0, v); end
        default: begin rd(A_CTRL, v); chk("CTRL", ctrl, v); rd(A_DIV, v); chk("DIV", dv, v); rd(A_TX, v); chk("TXDATA", txd, v);
                       rd(A_ST, v); chk("STATUS", 0, v); chk("irq", 0, irq); end
      endcase
      chk("scl_oe_idle", 0, scl_oe); chk("sda_oe_idle", 0, sda_oe);
    end
    chk("no_bus_activity", 0, n_start);
    end_test();
  endtask

  task automatic t_unmapped();
    logic [11:0] a[$];
    logic [31:0] d[$], v;
    logic [3:0]  s[$];
    logic [11:0] off;
    begin_test("sr_i2c_unmapped_test");
    do_reset();
    set_ctrl(1, 0); set_div(9); wr(A_TX, 32'h96);
    rchk(12'h018, 0, "off_0x18"); rchk(12'h01C, 0, "off_0x1C");
    for (int o = 12'h020; o <= 12'hFFC; o += 4) begin
      rd(12'(o), v);
      if (v !== 0) chk($sformatf("unmapped_read@0x%03h", o), 0, v); else nchk++;
    end
    a.push_back(12'h018); a.push_back(12'h01C);
    for (int o = 12'h020; o <= 12'hFFC; o += 4) a.push_back(12'(o));
    foreach (a[i]) begin d.push_back($urandom); s.push_back(4'($urandom) | 4'h1); end
    apb_burst_wr(a, d, s);
    wait_cyc(300);
    rchk(A_CTRL, 1, "CTRL_unchanged"); rchk(A_DIV, 9, "DIV_unchanged"); rchk(A_TX, 32'h96, "TXDATA_unchanged");
    rchk(A_ST, 0, "STATUS_unchanged"); chk("no_bus_activity", 0, n_start);
    repeat (150) begin
      off = 12'h020 + 12'(($urandom % 1016) * 4);
      if ($urandom % 5 == 0) off = 12'h018 + 12'($urandom % 8);
      if ($urandom % 2) wr(off, $urandom, 4'($urandom));
      else begin rd(off, v); chk($sformatf("unmapped_read@0x%03h", off), 0, v); end
    end
    rchk(A_CTRL, 1, "CTRL_end"); rchk(A_ST, 0, "STATUS_end"); chk("no_bus_activity_end", 0, n_start);
    end_test();
  endtask

  // =========================================================== F2 start / stop / repeated start
  task automatic t_start_stop();
    logic [31:0] st;
    begin_test("sr_i2c_start_stop_test");
    do_reset();
    set_div(4); set_ctrl(1, 0);
    do_cmd(1, 0, 0, 0, 0, st);
    exp_log.push_back(ev(K_START, 0, 0));
    chk("STATUS.busy_after_start", 1, st[0]);
    wait_cyc(500);
    chk("scl_held_low_between_commands", 0, scl); chk("scl_oe_held", 1, scl_oe);
    rd(A_ST, st); chk("STATUS_owned_idle(busy,!tip)", 32'h1, st & 32'h3);
    do_cmd(0, 1, 0, 0, 0, st);
    exp_log.push_back(ev(K_STOP, 0, 0));
    chk("STATUS.busy_after_stop", 0, st[0]);
    chk_lines_released("after_stop");
    chk_log("start_then_stop");
    do_cmd(1, 1, 0, 0, 0, st);
    exp_log.push_back(ev(K_START, 0, 0)); exp_log.push_back(ev(K_STOP, 0, 0));
    chk_log("start_and_stop_one_cmd");
    rd(A_ST, st); chk("STATUS_idle", 0, st);
    // randomized: start/stop pairs at random divisors, with and without a byte between
    repeat (10) begin
      set_div(2 + $urandom % 10);
      if ($urandom % 2) begin do_cmd(1, 1, 0, 0, 0, st); exp_log.push_back(ev(K_START, 0, 0)); exp_log.push_back(ev(K_STOP, 0, 0)); end
      else begin
        do_cmd(1, 0, 0, 0, 0, st); exp_log.push_back(ev(K_START, 0, 0));
        wait_cyc($urandom % 200);
        do_cmd(0, 1, 0, 0, 0, st); exp_log.push_back(ev(K_STOP, 0, 0));
      end
      chk_log("ss_rand"); chk_lines_released("ss_rand");
    end
    end_test();
  endtask

  task automatic t_repeated_start();
    logic [7:0]  d[$];
    logic [31:0] st;
    begin_test("sr_i2c_repeated_start_test");
    do_reset();
    set_div(4); set_ctrl(1, 0);
    rand_bytes(d, 2);
    txn_write(7'h50, d, 0, "rs_wr");
    txn_read(7'h50, 2, 1, 1, "rs_rd");
    chk_log("repeated_start");
    // start-only command while owned = repeated START, then stop
    rand_bytes(d, 1);
    txn_write(7'h50, d, 0, "rs2");
    do_cmd(1, 0, 0, 0, 0, st); exp_log.push_back(ev(K_RSTART, 0, 0));
    do_cmd(0, 1, 0, 0, 0, st); exp_log.push_back(ev(K_STOP, 0, 0));
    chk_log("rstart_only");
    repeat (8) begin
      set_div(2 + $urandom % 8);
      rand_bytes(d, $urandom % 3);
      txn_write(7'h50, d, 0, "rs_rand");
      txn_read(7'h50, 1 + $urandom % 2, 1, 0, "rs_rand");
      txn_read(7'h50, 1, 1, 1, "rs_rand2");
      chk_log("rs_rand");
    end
    end_test();
  endtask

  task automatic t_cmd_ignored();
    logic [31:0] st;
    logic [7:0]  d[$];
    int          k, n0;
    begin_test("sr_i2c_cmd_ignored_test");
    do_reset();
    set_div(3); set_ctrl(1, 0);
    // not owned: read / write / stop-only ignored
    wr(A_TX, 32'hA0);
    cmd(0, 0, 0, 1, 0); wait_cyc(800); rd(A_ST, st); chk("write_without_start_ignored", 0, st & 32'h12);
    cmd(0, 0, 1, 0, 0); wait_cyc(800); rd(A_ST, st); chk("read_without_start_ignored", 0, st & 32'h12);
    cmd(0, 1, 0, 0, 0); wait_cyc(800); rd(A_ST, st); chk("stop_only_not_owned_ignored", 0, st & 32'h12);
    cmd(0, 1, 1, 1, 1); wait_cyc(800); rd(A_ST, st); chk("rw_stop_without_start_ignored", 0, st & 32'h12);
    chk("no_bus_activity_not_owned", 0, bus_log.size());
    chk_lines_released("not_owned");
    // owned: a command with none of start / stop / read / write is ignored
    do_cmd(1, 0, 0, 0, 0, st); exp_log.push_back(ev(K_START, 0, 0));
    cmd(0, 0, 0, 0, 1); wait_cyc(800); rd(A_ST, st); chk("nack_only_ignored", 0, st & 32'h12);
    cmd(0, 0, 0, 0, 0); wait_cyc(800); rd(A_ST, st); chk("empty_cmd_ignored", 0, st & 32'h12);
    // a command while one is running is dropped
    wr(A_TX, 32'hA0);
    cmd(0, 0, 0, 1, 0);
    cmd(0, 1, 0, 0, 0);                         // dropped (tip = 1)
    wait_done(st); wr(A_ST, 32'h10);
    exp_log.push_back(ev(K_ADDR, 0, 8'hA0));
    wait_cyc(800); rd(A_ST, st); chk("cmd_during_tip_dropped(no second done)", 0, st[4]);
    chk("scl_still_held(no stop)", 1, scl_oe);
    // write wins when read and write are both set
    wr(A_TX, 32'h3C);
    do_cmd(0, 0, 1, 1, 1, st); exp_log.push_back(ev(K_WR, 0, 8'h3C));
    do_cmd(0, 1, 0, 0, 0, st); exp_log.push_back(ev(K_STOP, 0, 0));
    chk_log("ignored_and_dropped");
    // disabled: commands ignored
    set_ctrl(0, 0);
    cmd(1, 1, 0, 1, 0); wait_cyc(800); rd(A_ST, st); chk("cmd_disabled_ignored", 0, st & 32'h12);
    chk("no_bus_activity_disabled", 0, bus_log.size());
    set_ctrl(1, 0);
    // randomized invalid commands interleaved with valid transactions
    repeat (12) begin
      k = $urandom % 4;
      n0 = bus_log.size();
      case (k)
        0: cmd(0, 0, 1'($urandom), 1, 1'($urandom));
        1: cmd(0, 0, 1, 0, 1'($urandom));
        2: cmd(0, 1, 0, 0, 1'($urandom));
        default: cmd(0, 0, 0, 0, 1);
      endcase
      wait_cyc(600); rd(A_ST, st); chk("rand_invalid_ignored", 0, st & 32'h12);
      chk("rand_invalid_no_bus", n0, bus_log.size());
      rand_txn("ci_rand");
    end
    end_test();
  endtask

  // =========================================================== F3 byte write
  task automatic t_write();
    logic [7:0] d[$];
    begin_test("sr_i2c_write_test");
    do_reset();
    set_div(4); set_ctrl(1, 0);
    d = '{8'h00, 8'hFF, 8'h55, 8'hAA, 8'h81};
    txn_write(7'h50, d, 1, "write");
    chk_log("write");
    chk_lines_released("write_end");
    sl_addr = 7'h2A;
    d = '{8'h7E};
    txn_write(7'h2A, d, 1, "write2");
    chk_log("write2");
    repeat (15) begin
      sl_addr = 7'($urandom); set_div(2 + $urandom % 12);
      rand_bytes(d, 1 + $urandom % 4);
      txn_write(sl_addr, d, 1, "write_rand");
      chk_log("write_rand");
    end
    end_test();
  endtask

  task automatic t_write_nack();
    logic [7:0]  d[$];
    logic [31:0] st;
    begin_test("sr_i2c_write_nack_test");
    do_reset();
    set_div(3); set_ctrl(1, 0);
    // address not acknowledged
    d.delete();
    txn_write(7'h51, d, 0, "addr_nack");
    rd(A_ST, st); chk("rx_ack_nack", 1, st[2]); chk("still_owned_scl_held", 1, scl_oe);
    do_cmd(0, 1, 0, 0, 0, st); exp_log.push_back(ev(K_STOP, 0, 0));
    chk_log("addr_nack");
    // data nacked after two bytes
    sl_nack_after = 2;
    d = '{8'h11, 8'h22, 8'h33};
    txn_write(7'h50, d, 1, "data_nack");
    chk_log("data_nack");
    rd(A_ST, st); chk("rx_ack_kept_after_stop", 1, st[2]);
    // rx_ack back to 0 on an acked byte
    sl_nack_after = -1; d = '{8'h44};
    txn_write(7'h50, d, 1, "ack_again"); chk_log("ack_again");
    rd(A_ST, st); chk("rx_ack_acked", 0, st[2]);
    repeat (12) begin
      sl_nack_after = ($urandom % 2) ? -1 : $urandom % 3;
      rand_bytes(d, $urandom % 4);
      txn_write(($urandom % 2) ? 7'h50 : 7'h33, d, 1, "nack_rand");
      chk_log("nack_rand");
    end
    end_test();
  endtask

  // =========================================================== F4 byte read
  task automatic t_read();
    logic [31:0] v;
    begin_test("sr_i2c_read_test");
    do_reset();
    set_div(4); set_ctrl(1, 0);
    sl_rd_q.delete();
    txn_read(7'h50, 4, 0, 1, "read4");
    chk_log("read4");
    rd(A_RX, v);
    rchk(A_RX, v, "RXDATA_kept");
    repeat (15) begin
      sl_addr = 7'($urandom); set_div(2 + $urandom % 12);
      txn_read(sl_addr, 1 + $urandom % 4, 0, 1, "read_rand");
      chk_log("read_rand");
    end
    end_test();
  endtask

  task automatic t_read_nack();
    logic [7:0]  d[$];
    logic [31:0] st, v, last;
    begin_test("sr_i2c_read_nack_test");
    do_reset();
    set_div(3); set_ctrl(1, 0);
    // a nacked write leaves rx_ack = 1; reads do not change it
    sl_nack_after = 0; d = '{8'h0F};
    txn_write(7'h50, d, 0, "nack_wr");
    rd(A_ST, st); chk("rx_ack_after_nacked_write", 1, st[2]);
    // the slave (write mode, nacking) does not drive SDA: two reads with ack see 0xFF
    no_ack_chk = 1;                            // here the master (receiver) drives the 9th bit
    do_cmd(0, 0, 1, 0, 0, st); exp_log.push_back(ev(K_WR, 0, 8'hFF)); rchk(A_RX, 32'hFF, "RXDATA_undriven");
    chk("rx_ack_unchanged_by_read", 1, st[2]);
    do_cmd(0, 0, 1, 0, 0, st); exp_log.push_back(ev(K_WR, 0, 8'hFF));
    rd(A_ST, st); chk("rx_ack_unchanged_by_reads", 1, st[2]);
    no_ack_chk = 0;
    sl_nack_after = -1;
    txn_read(7'h50, 3, 1, 0, "rd_after_nack");
    // read answered with ack then nack, stop separately
    sl_rd_q.push_back(8'hC3); sl_rd_q.push_back(8'h3C);
    wr(A_TX, {7'h50, 1'b1}); do_cmd(1, 0, 0, 1, 0, st);
    exp_log.push_back(ev(K_RSTART, 0, 0)); exp_log.push_back(ev(K_ADDR, 0, 8'hA1));
    do_cmd(0, 0, 1, 0, 0, st); exp_log.push_back(ev(K_RD, 0, 8'hC3)); rchk(A_RX, 32'hC3, "RXDATA_ack");
    do_cmd(0, 0, 1, 0, 1, st); exp_log.push_back(ev(K_RD, 1, 8'h3C)); rchk(A_RX, 32'h3C, "RXDATA_nack");
    do_cmd(0, 1, 0, 0, 0, st); exp_log.push_back(ev(K_STOP, 0, 0));
    chk_log("read_nack");
    rd(A_RX, last);
    d = '{8'h99}; txn_write(7'h50, d, 1, "wr_keep_rx"); chk_log("wr_keep_rx");
    rchk(A_RX, last, "RXDATA_unchanged_by_write");
    repeat (10) begin
      set_div(2 + $urandom % 8);
      txn_read(7'h50, 1 + $urandom % 3, 0, ($urandom % 2), "rn_rand");
      if (exp_log[exp_log.size()-1][15:12] != K_STOP) begin do_cmd(0, 1, 0, 0, 0, st); exp_log.push_back(ev(K_STOP, 0, 0)); end
      chk_log("rn_rand");
    end
    end_test();
  endtask

  // =========================================================== F5 clock rate and stretching
  task automatic t_scl_rate();
    int divs[7];
    logic [7:0] d[$];
    begin_test("sr_i2c_scl_rate_test");
    do_reset();
    set_ctrl(1, 0);
    divs = '{0, 1, 2, 3, 7, 30, 124};
    foreach (divs[i]) begin
      set_div(divs[i]);
      rand_bytes(d, 2);
      txn_write(7'h50, d, 0, $sformatf("rate_div%0d", divs[i]));
      txn_read(7'h50, 1, 1, 1, $sformatf("rate_div%0d", divs[i]));
      chk_log($sformatf("rate_div%0d", divs[i]));
    end
    repeat (8) begin
      set_div($urandom % 40);
      rand_txn("rate_rand");
    end
    end_test();
  endtask

  task automatic t_clock_stretch();
    logic [7:0] d[$];
    begin_test("sr_i2c_clock_stretch_test");
    do_reset();
    set_div(4); set_ctrl(1, 0);
    st_mode = 1; st_cyc = 300;                  // every SCL low stretched by 300 cycles
    rand_bytes(d, 2);
    txn_write(7'h50, d, 0, "stretch300");
    txn_read(7'h50, 2, 1, 1, "stretch300");
    chk_log("stretch300");
    st_mode = 2; st_cyc = 40;                   // random stretching
    for (int i = 0; i < 3; i++) begin
      set_div(i == 0 ? 0 : i == 1 ? 2 : 9);
      rand_bytes(d, 3);
      txn_write(7'h50, d, 0, "stretch_rand");
      txn_read(7'h50, 3, 1, 1, "stretch_rand");
      chk_log("stretch_rand");
    end
    repeat (8) begin
      st_mode = 1 + $urandom % 2; st_cyc = 1 + $urandom % 120;
      set_div($urandom % 10);
      rand_txn("stretch_rand_txn");
    end
    st_mode = 0;
    end_test();
  endtask

  // =========================================================== F6 arbitration and bus busy
  task automatic t_arb_lost();
    logic [31:0] st;
    logic [7:0]  d[$], tb_, cb;
    int          k;
    begin_test("sr_i2c_arb_lost_test");
    do_reset();
    set_div(4); set_ctrl(1, 0);
    // second master sends 0x90 while we send 0xA0: we lose at the third bit
    m2_mode = 1; m2_byte = 8'h90; m2_armed = 1; m2_won = 0; m2_lost = 0;
    wr(A_TX, 32'hA0);
    cmd(1, 0, 0, 1, 0);
    wait_done(st);
    chk("arb_lost_set", 1, st[3]); chk("done_with_arb_lost", 1, st[4]);
    chk_lines_released("after_arb_lost");
    wait_cyc(20 * hq() + 50);
    chk("second_master_won", 1, m2_won);
    exp_log.push_back(ev(K_START, 0, 0)); exp_log.push_back(ev(K_STOP, 0, 0));
    chk_log("arb_addr");
    rd(A_ST, st); chk("busy_cleared_by_other_stop", 0, st[0]);
    wr(A_ST, 32'h08); rd(A_ST, st); chk("arb_lost_w1c", 0, st[3]); chk("done_kept_after_arb_w1c", 1, st[4]);
    wr(A_ST, 32'h10); rd(A_ST, st); chk("done_w1c", 0, st[4]);
    // ownership dropped: write without start ignored
    cmd(0, 0, 0, 1, 0); wait_cyc(800); rd(A_ST, st); chk("write_after_arb_loss_ignored", 0, st & 32'h12);
    chk("no_bus_after_arb_loss", 0, bus_log.size());
    m2_mode = 0;
    // second master sends 0xA0 while we send 0x90: the other master withdraws, we continue
    sl_addr = 7'h48;
    m2_mode = 1; m2_byte = 8'hA0; m2_armed = 1; m2_won = 0; m2_lost = 0;
    wr(A_TX, 32'h90); do_cmd(1, 0, 0, 1, 0, st);
    chk("arb_not_lost", 0, st[3]); chk("second_master_lost", 1, m2_lost);
    m2_mode = 0;
    do_cmd(0, 1, 0, 0, 0, st);
    exp_log.push_back(ev(K_START, 0, 0)); exp_log.push_back(ev(K_ADDR, 0, 8'h90)); exp_log.push_back(ev(K_STOP, 0, 0));
    chk_log("arb_won");
    // data byte: SDA pulled low while we send a 1 (bit index 3 of 0xFF)
    sl_addr = 7'h50; d.delete(); txn_write(7'h50, d, 0, "arb_data_pre");
    m2_mode = 2; ovr_bp = 3; m2_armed = 1; m2_won = 0;
    wr(A_TX, 32'hFF); cmd(0, 0, 0, 1, 0);
    wait_done(st); chk("arb_lost_data", 1, st[3]); chk_lines_released("after_arb_data");
    wait_cyc(20 * hq() + 50); chk("override_saw_release", 1, m2_won);
    exp_log.push_back(ev(K_STOP, 0, 0)); chk_log("arb_data");
    wr(A_ST, 32'h18); m2_mode = 0;
    // SDA pulled low while we send a 0: no arbitration loss
    d.delete(); txn_write(7'h50, d, 0, "arb_zero_pre");
    m2_mode = 2; ovr_bp = 3; m2_armed = 1;
    wr(A_TX, 32'h00); do_cmd(0, 0, 0, 1, 0, st); chk("no_arb_on_zero_bit", 0, st[3]);
    exp_log.push_back(ev(K_WR, 0, 8'h00));
    m2_mode = 0;
    do_cmd(0, 1, 0, 0, 0, st); exp_log.push_back(ev(K_STOP, 0, 0));
    chk_log("arb_zero_bit");
    // nack after a read seen low: arbitration lost
    sl_rd_q.push_back(8'h5A);
    wr(A_TX, 32'hA1); do_cmd(1, 0, 0, 1, 0, st);
    exp_log.push_back(ev(K_START, 0, 0)); exp_log.push_back(ev(K_ADDR, 0, 8'hA1));
    m2_mode = 2; ovr_bp = 8; m2_armed = 1; m2_won = 0;
    cmd(0, 0, 1, 0, 1);
    wait_done(st); chk("arb_lost_on_nack", 1, st[3]); chk_lines_released("after_arb_nack");
    wait_cyc(20 * hq() + 50);
    exp_log.push_back(ev(K_STOP, 0, 0)); chk_log("arb_nack");
    wr(A_ST, 32'h18); m2_mode = 0;
    // ack after a read is driven low by us: a low SDA there is no loss
    sl_rd_q.push_back(8'hA5);
    wr(A_TX, 32'hA1); do_cmd(1, 0, 0, 1, 0, st);
    m2_mode = 2; ovr_bp = 8; m2_armed = 1;
    do_cmd(0, 0, 1, 0, 0, st); chk("no_arb_on_ack", 0, st[3]);
    m2_mode = 0;
    sl_rd_q.push_back(8'h00);
    do_cmd(0, 1, 1, 0, 1, st);
    bus_log.delete(); exp_log.delete();
    // randomized contender bytes on the address
    repeat (10) begin
      tb_ = {7'($urandom), 1'b0}; cb = $urandom;
      sl_addr = tb_[7:1];
      m2_mode = 1; m2_byte = cb; m2_armed = 1; m2_won = 0; m2_lost = 0;
      wr(A_TX, tb_); cmd(1, 0, 0, 1, 0); wait_done(st);
      k = -1;
      for (int i = 7; i >= 0; i--) if (k < 0 && tb_[i] != cb[i]) k = i;
      if (k >= 0 && tb_[k] == 1'b1) begin
        chk("rand_arb_lost", 1, st[3]);
        wait_cyc(20 * hq() + 50);
        wr(A_ST, 32'h18);
      end else begin
        chk("rand_arb_not_lost", 0, st[3]);
        wr(A_ST, 32'h10);
        m2_mode = 0;
        do_cmd(0, 1, 0, 0, 0, st);
      end
      m2_mode = 0;
      wait_cyc(4 * hq());
      rd(A_ST, st); chk("rand_arb_bus_free", 0, st & 32'h1B);
      chk_lines_released("rand_arb_end");
      bus_log.delete(); exp_log.delete();
    end
    end_test();
  endtask

  task automatic m2_start();                    // other master's START (its own timing: not checked)
    tim_en = 0; m2_sda_low = 1; wait_cyc(10); m2_scl_low = 1; wait_cyc(10); tim_en = 1;
  endtask
  task automatic m2_stop();
    tim_en = 0; m2_sda_low = 1; wait_cyc(10); m2_scl_low = 0; wait_cyc(10); m2_sda_low = 0; wait_cyc(10); tim_en = 1;
  endtask

  task automatic t_bus_busy();
    logic [31:0] st;
    bit          b;
    begin_test("sr_i2c_bus_busy_test");
    do_reset();
    set_div(3); set_ctrl(1, 0);
    rd(A_ST, st); chk("busy_idle", 0, st[0]);
    m2_start(); rd(A_ST, st); chk("busy_other_master_start", 1, st[0]); chk("tip_other_master", 0, st[1]);
    m2_stop();  rd(A_ST, st); chk("busy_other_master_stop", 0, st[0]);
    do_cmd(1, 0, 0, 0, 0, st); chk("busy_own_start", 1, st[0]);
    do_cmd(0, 1, 0, 0, 0, st); chk("busy_own_stop", 0, st[0]);
    m2_start(); rd(A_ST, st); chk("busy_before_disable", 1, st[0]);
    set_ctrl(0, 0); rd(A_ST, st); chk("busy_cleared_by_disable", 0, st[0]);
    m2_stop(); set_ctrl(1, 0);
    rd(A_ST, st); chk("busy_after_reenable", 0, st[0]);
    // randomized START / STOP sequences from the other master
    b = 0;
    repeat (16) begin
      if ($urandom % 2) begin if (!b) begin m2_start(); b = 1; end end
      else begin if (b) begin m2_stop(); b = 0; end end
      rd(A_ST, st); chk("busy_rand", b, st[0]);
    end
    if (b) m2_stop();
    bus_log.delete();
    end_test();
  endtask

  // =========================================================== F7 enable and interrupt
  task automatic t_irq();
    logic [31:0] st;
    logic [7:0]  d[$];
    begin_test("sr_i2c_irq_test");
    do_reset();
    set_div(3); set_ctrl(1, 1);
    chk("irq_idle", 0, irq);
    wr(A_TX, 32'hA0); cmd(1, 0, 0, 1, 0); wait_done(st);
    chk("irq_on_done", 1, irq);
    set_ctrl(1, 0); chk("irq_masked_by_ien", 0, irq);
    set_ctrl(1, 1); chk("irq_unmasked", 1, irq);
    wr(A_ST, 32'h10); chk("irq_cleared_by_w1c", 0, irq);
    cmd(0, 1, 0, 0, 0); wait_done(st); chk("irq_on_stop_done", 1, irq); wr(A_ST, 32'h10); chk("irq_clear2", 0, irq);
    // arbitration loss raises done and irq
    m2_mode = 1; m2_byte = 8'h00; m2_armed = 1;
    wr(A_TX, 32'hFE); cmd(1, 0, 0, 1, 0); wait_done(st);
    chk("arb_irq_status", 1, st[3]); chk("irq_on_arb_lost", 1, irq);
    wait_cyc(20 * hq() + 50); m2_mode = 0;
    wr(A_ST, 32'h18); chk("irq_cleared_after_arb", 0, irq);
    bus_log.delete(); exp_log.delete();
    repeat (10) begin
      set_ctrl(1, 1'($urandom));
      rand_bytes(d, $urandom % 3);
      wr(A_TX, 32'hA0); cmd(1, 0, 0, 1, 0); wait_done(st);
      chk("irq_rand_done", m_ien, irq);
      wr(A_ST, 32'h10); chk("irq_rand_clear", 0, irq);
      cmd(0, 1, 0, 0, 0); wait_done(st); chk("irq_rand_stop", m_ien, irq); wr(A_ST, 32'h10);
      bus_log.delete();
    end
    end_test();
  endtask

  task automatic t_disable();
    logic [31:0] st, v, rxv;
    int          k;
    begin_test("sr_i2c_disable_test");
    do_reset();
    set_div(9); set_ctrl(1, 0);
    // leave done = 1 and RXDATA set (D12: kept by a disable)
    sl_rd_q.push_back(8'h6B);
    wr(A_TX, 32'hA1); do_cmd(1, 0, 0, 1, 0, st);
    cmd(0, 0, 1, 0, 1); wait_done(st);                          // done left set
    rd(A_RX, rxv); chk("RXDATA_before_disable", 32'h6B, rxv);
    // abort a write in the middle of the byte
    tim_en = 0;
    wr(A_TX, 32'h55); cmd(1, 0, 0, 1, 0);                        // dropped? no: tip = 0, accepted
    wait_bp(3);
    wr(A_CTRL, 32'h0); m_en = 0;
    wait_cyc(2);
    chk_lines_released("immediately_after_disable");
    wait_cyc(2000);
    rd(A_ST, st); chk("STATUS_after_abort(tip=0,busy=0)", 0, st & 32'h3);
    chk("done_kept_by_disable", 1, st[4]);
    rchk(A_RX, rxv, "RXDATA_kept_by_disable");
    wr(A_ST, 32'h18);
    // commands ignored while disabled
    cmd(1, 1, 0, 1, 0); wait_cyc(1000); rd(A_ST, st); chk("cmd_ignored_disabled", 0, st & 32'h12);
    chk_lines_released("disabled");
    // re-enabled: ownership dropped -> write without start ignored
    set_ctrl(1, 0);
    cmd(0, 0, 0, 1, 0); wait_cyc(1000); rd(A_ST, st); chk("write_without_start_after_abort_ignored", 0, st & 32'h12);
    tim_en = 1; bus_free();
    bus_log.delete(); exp_log.delete();
    // abort while holding SCL low between commands
    wr(A_TX, 32'hA0); do_cmd(1, 0, 0, 1, 0, st);
    chk("scl_held_before_disable", 1, scl_oe);
    tim_en = 0;
    set_ctrl(0, 0); wait_cyc(2);
    chk_lines_released("disable_while_held");
    rd(A_ST, st); chk("busy_cleared_disable_held", 0, st[0]);
    set_ctrl(1, 0);
    cmd(0, 1, 0, 0, 0); wait_cyc(1000); rd(A_ST, st); chk("stop_after_abort_ignored", 0, st & 32'h12);
    tim_en = 1; bus_free();
    bus_log.delete();
    // after an abort a new transaction works
    rand_txn("after_abort");
    // randomized abort points (writes and reads)
    repeat (8) begin
      set_div(2 + $urandom % 10);
      tim_en = 0;
      k = 1 + $urandom % 8;
      if ($urandom % 2) begin wr(A_TX, $urandom); cmd(1, 0, 0, 1, 0); end
      else begin wr(A_TX, 32'hA1); do_cmd(1, 0, 0, 1, 0, st); sl_rd_q.push_back($urandom); cmd(0, 0, 1, 0, 0); end
      wait_bp(k);
      set_ctrl(0, 0); wait_cyc(2);
      chk_lines_released("rand_abort");
      wait_cyc(30 * hq());
      rd(A_ST, st); chk("rand_abort_no_done_no_tip", 0, st & 32'h12);
      set_ctrl(1, 0);
      tim_en = 1; bus_free();
      sl_rd_q.delete(); bus_log.delete(); exp_log.delete();
      rand_txn("rand_after_abort");
    end
    end_test();
  endtask

  // =========================================================== main
  initial begin
    void'($urandom(32'h5EED_012C));
    wait_cyc(3);
    t_reg_reset();
    t_reg_access();
    t_unmapped();
    t_start_stop();
    t_repeated_start();
    t_cmd_ignored();
    t_write();
    t_write_nack();
    t_read();
    t_read_nack();
    t_scl_rate();
    t_clock_stretch();
    t_arb_lost();
    t_bus_busy();
    t_irq();
    t_disable();
    $display("INFO: ---- sr_i2c test summary (%0d cycles) ----", cyc);
    foreach (results[i]) $display("INFO: %s", results[i]);
    if (nerr == 0) $display("PASS sr_i2c_tb: %0d tests, %0d checks, 0 mismatches", results.size(), nchk);
    else $display("INFO: %0d mismatches in %0d checks", nerr, nchk);
    $finish;
  end
endmodule
