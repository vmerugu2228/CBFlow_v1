// =============================================================================
// sr_gpio_tb — independent self-checking testbench of sr_gpio (written from
// the specification only: sr_gpio.spec.yaml, sr_gpio_regs.rdl, decisions.md).
//
// Structure
//   - APB4 master BFM (setup + access phase, honours pready, pstrb, random pprot)
//   - cycle-accurate reference model, stepped once per clock from the values
//     sampled at the falling edge (all stimulus changes 1 ns after a rising edge)
//   - always-on scoreboard: every cycle irq / gpio_o / gpio_oe / gpio_pu /
//     gpio_pd / pslverr against the model, every APB read against the model
//   - one named test per spec feature test name, directed checks with expected
//     values derived by hand from the spec + a randomized section
//
// Convention used by the model: an APB write takes effect at the rising clock
// edge that ends the access cycle with pready = 1; a read returns the register
// state of that same cycle.
// =============================================================================
`timescale 1ns/1ps
module tb;
  localparam int unsigned TIMEOUT_CYCLES = 900000;

  localparam logic [11:0] A_IN = 12'h000, A_OUT = 12'h004, A_OE = 12'h008, A_PU = 12'h00C,
                          A_PD = 12'h010, A_IE = 12'h014, A_ITYPE = 12'h018, A_IPOL = 12'h01C,
                          A_IP = 12'h020, A_PINMUX = 12'h024;

  // ------------------------------------------------------------------ DUT pins
  logic        clk = 1'b0;
  logic        rst = 1'b1;
  logic        psel = 1'b0, penable = 1'b0, pwrite = 1'b0;
  logic [2:0]  pprot = '0;
  logic [11:0] paddr = '0;
  logic [31:0] pwdata = '0;
  logic [3:0]  pstrb = '0;
  logic        pready, pslverr;
  logic [31:0] prdata;
  logic [15:0] gpio_i = '0;
  logic [15:0] gpio_o, gpio_oe, gpio_pu, gpio_pd;
  logic [1:0]  pwm_i = '0;
  logic [7:0]  irq;

  sr_gpio dut (
    .clk(clk), .rst(rst),
    .s_apb_psel(psel), .s_apb_penable(penable), .s_apb_pwrite(pwrite), .s_apb_pprot(pprot),
    .s_apb_paddr(paddr), .s_apb_pwdata(pwdata), .s_apb_pstrb(pstrb),
    .s_apb_pready(pready), .s_apb_prdata(prdata), .s_apb_pslverr(pslverr),
    .gpio_i(gpio_i), .gpio_o(gpio_o), .gpio_oe(gpio_oe), .gpio_pu(gpio_pu), .gpio_pd(gpio_pd),
    .pwm_i(pwm_i), .irq(irq));

  always #10 clk = ~clk;

  // ------------------------------------------------------------- bookkeeping
  string       cur_test = "init";
  int unsigned errors = 0, checks = 0, n_tests = 0;
  int unsigned t_err0 = 0, t_chk0 = 0;
  int unsigned cycle = 0;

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

  // deterministic PRNG (xorshift32, fixed seeds); $urandom seeded once as well
  int unsigned sd_a = 32'h1BADF00D;   // test sequences
  int unsigned sd_p = 32'h0C0FFEE1;   // background pin activity
  function automatic int unsigned rnd();
    sd_a ^= sd_a << 13; sd_a ^= sd_a >> 17; sd_a ^= sd_a << 5; return sd_a;
  endfunction
  function automatic int unsigned rndp();
    sd_p ^= sd_p << 13; sd_p ^= sd_p >> 17; sd_p ^= sd_p << 5; return sd_p;
  endfunction

  // --------------------------------------------------------- reference model
  logic [15:0] m_out = 0, m_oe = 0, m_pu = 0, m_pd = 0;
  logic [7:0]  m_ie = 0, m_itype = 0, m_ipol = 0;
  logic [1:0]  m_mux = 0;
  logic [15:0] m_s1 = 0, m_s2 = 0;     // 2-flop synchroniser
  logic [7:0]  m_prev = 0;             // edge-detect flop
  logic [7:0]  m_sticky = 0;           // edge pending bits

  function automatic logic [7:0] m_ip();
    return (m_itype & m_sticky) | (~m_itype & ~(m_s2[7:0] ^ m_ipol));
  endfunction
  function automatic logic [15:0] m_gpio_o();
    logic [15:0] v = m_out;
    if (m_mux[0]) v[14] = pwm_i[0];
    if (m_mux[1]) v[15] = pwm_i[1];
    return v;
  endfunction
  function automatic logic [15:0] m_gpio_oe();
    return m_oe | {m_mux, 14'b0};
  endfunction
  function automatic logic [31:0] m_read(input logic [11:0] a);
    if (a[11:6] != 0) return 32'h0;
    case (a[5:2])
      4'h0: return {16'h0, m_s2};
      4'h1: return {16'h0, m_out};
      4'h2: return {16'h0, m_oe};
      4'h3: return {16'h0, m_pu};
      4'h4: return {16'h0, m_pd};
      4'h5: return {24'h0, m_ie};
      4'h6: return {24'h0, m_itype};
      4'h7: return {24'h0, m_ipol};
      4'h8: return {24'h0, m_ip()};
      4'h9: return {30'h0, m_mux};
      default: return 32'h0;
    endcase
  endfunction

  logic        mon_en = 1'b1;
  int unsigned acc_cyc = 0;

  always @(negedge clk) begin : scoreboard
    logic        wr_done;
    logic [7:0]  ev, clr;
    cycle++;
    if (mon_en) begin
      // ---- outputs of the current cycle
      chk("irq",           {24'h0, m_ie & m_ip()}, {24'h0, irq});
      chk("gpio_o",        {16'h0, m_gpio_o()},    {16'h0, gpio_o});
      chk("gpio_oe",       {16'h0, m_gpio_oe()},   {16'h0, gpio_oe});
      chk("gpio_pu",       {16'h0, m_pu},          {16'h0, gpio_pu});
      chk("gpio_pd",       {16'h0, m_pd},          {16'h0, gpio_pd});
      chk("s_apb_pslverr", 32'h0,                  {31'h0, pslverr});
      // ---- APB transfer in progress
      if (psel && penable) begin
        acc_cyc++;
        if (pready) begin
          if (!pwrite) chk($sformatf("s_apb_prdata@%03h", paddr), m_read({paddr[11:2], 2'b00}), prdata);
          if (paddr[11:6] != 0 || paddr[5:2] > 4'h9)
            chk("unmapped_pready_cycle", 32'd1, acc_cyc);
        end else if (acc_cyc > 8) chk("s_apb_pready(wait>8)", 32'd1, 32'd0);
      end
      if (!(psel && penable) || pready) acc_cyc = 0;
    end
    // ---- model state after the coming rising edge
    if (rst) begin
      m_out = 0; m_oe = 0; m_pu = 0; m_pd = 0; m_ie = 0; m_itype = 0; m_ipol = 0; m_mux = 0;
      m_s1 = 0; m_s2 = 0; m_prev = 0; m_sticky = 0;
    end else begin
      wr_done = psel && penable && pready && pwrite && (paddr[11:6] == 0);
      ev  = m_itype & ((m_ipol & m_s2[7:0] & ~m_prev) | (~m_ipol & ~m_s2[7:0] & m_prev));
      clr = (wr_done && paddr[5:2] == 4'h8 && pstrb[0]) ? pwdata[7:0] : 8'h0;
      m_sticky = m_itype & ((m_sticky & ~clr) | ev);
      m_prev   = m_s2[7:0];
      m_s2     = m_s1;
      m_s1     = gpio_i;
      if (wr_done) begin
        case (paddr[5:2])
          4'h1: begin if (pstrb[0]) m_out[7:0] = pwdata[7:0]; if (pstrb[1]) m_out[15:8] = pwdata[15:8]; end
          4'h2: begin if (pstrb[0]) m_oe[7:0]  = pwdata[7:0]; if (pstrb[1]) m_oe[15:8]  = pwdata[15:8]; end
          4'h3: begin if (pstrb[0]) m_pu[7:0]  = pwdata[7:0]; if (pstrb[1]) m_pu[15:8]  = pwdata[15:8]; end
          4'h4: begin if (pstrb[0]) m_pd[7:0]  = pwdata[7:0]; if (pstrb[1]) m_pd[15:8]  = pwdata[15:8]; end
          4'h5: if (pstrb[0]) m_ie    = pwdata[7:0];
          4'h6: if (pstrb[0]) m_itype = pwdata[7:0];
          4'h7: if (pstrb[0]) m_ipol  = pwdata[7:0];
          4'h9: if (pstrb[0]) m_mux   = pwdata[1:0];
          default: ;
        endcase
      end
    end
  end

  // ------------------------------------------------------------------- BFM
  // Every task starts and ends 1 ns after a rising clock edge.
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
    pwdata = wr ? wdata : rnd();          // junk on pwdata during reads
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
    @(posedge clk); #1;
    psel = 1'b0; penable = 1'b0; pwrite = 1'b0; pstrb = 4'b0;
  endtask

  task automatic wr(input logic [11:0] addr, input logic [31:0] data);
    logic [31:0] dummy;
    apb_xfer(1'b1, addr, data, 4'b1111, dummy);
  endtask
  task automatic wrs(input logic [11:0] addr, input logic [31:0] data, input logic [3:0] strb);
    logic [31:0] dummy;
    apb_xfer(1'b1, addr, data, strb, dummy);
  endtask
  task automatic rd(input logic [11:0] addr, output logic [31:0] data);
    apb_xfer(1'b0, addr, 32'h0, 4'b0, data);
  endtask
  task automatic rd_chk(input string name, input logic [11:0] addr, input logic [31:0] exp);
    logic [31:0] d;
    rd(addr, d);
    chk(name, exp, d);
  endtask

  task automatic do_reset(input int unsigned n = 3);
    rst = 1'b1; psel = 1'b0; penable = 1'b0;
    tick(n);
    rst = 1'b0;
  endtask

  // background pin / pwm activity for the randomized sections
  bit          bg_pins = 1'b0;
  int unsigned bg_rate = 3;      // toggle probability per pin and cycle = 2^-bg_rate
  always @(posedge clk) if (bg_pins) begin
    logic [15:0] m;
    #1;
    m = 16'hFFFF;
    for (int unsigned k = 0; k < bg_rate; k++) m &= rndp()[15:0];
    gpio_i = gpio_i ^ m;
    pwm_i  = rndp()[1:0];
  end

  // ------------------------------------------------------------------ tests
  logic [31:0] d;

  // F1 ----------------------------------------------------------------------
  task automatic sr_gpio_reg_reset_test();
    test_begin("sr_gpio_reg_reset_test");
    // pins at a fixed pattern through reset: IN follows them, IP = level low
    gpio_i = 16'hA5C3;
    do_reset(4);
    chk("irq_after_reset", 32'h0, {24'h0, irq});
    chk("gpio_o_after_reset", 32'h0, {16'h0, gpio_o});
    chk("gpio_oe_after_reset", 32'h0, {16'h0, gpio_oe});
    chk("gpio_pu_after_reset", 32'h0, {16'h0, gpio_pu});
    chk("gpio_pd_after_reset", 32'h0, {16'h0, gpio_pd});
    tick(3);
    rd_chk("IN_reset",     A_IN,     32'h0000A5C3);
    rd_chk("OUT_reset",    A_OUT,    32'h0);
    rd_chk("OE_reset",     A_OE,     32'h0);
    rd_chk("PU_reset",     A_PU,     32'h0);
    rd_chk("PD_reset",     A_PD,     32'h0);
    rd_chk("IE_reset",     A_IE,     32'h0);
    rd_chk("ITYPE_reset",  A_ITYPE,  32'h0);
    rd_chk("IPOL_reset",   A_IPOL,   32'h0);
    rd_chk("IP_reset",     A_IP,     32'h0000003C);   // ~0xC3: 1 where the pin is low
    rd_chk("PINMUX_reset", A_PINMUX, 32'h0);
    chk("irq_after_reset2", 32'h0, {24'h0, irq});
    // program everything, including a pending edge bit, then reset again
    wr(A_OUT, 32'hFFFF); wr(A_OE, 32'hFFFF); wr(A_PU, 32'hFFFF); wr(A_PD, 32'hFFFF);
    wr(A_IPOL, 32'hFF); wr(A_ITYPE, 32'hFF); wr(A_IE, 32'hFF); wr(A_PINMUX, 32'h3);
    gpio_i = 16'h0000; tick(4);
    gpio_i = 16'hFFFF; tick(4);
    rd_chk("IP_edges_before_reset", A_IP, 32'hFF);
    chk("irq_before_reset", 32'hFF, {24'h0, irq});
    do_reset(2);
    chk("irq_after_reset3", 32'h0, {24'h0, irq});
    chk("gpio_oe_after_reset3", 32'h0, {16'h0, gpio_oe});
    // pins are high at reset release: looks like a rising edge 2 cycles later,
    // not captured (ITYPE = 0); IP = level low = 0 once synchronised
    tick(4);
    rd_chk("IN_reset2",     A_IN,     32'h0000FFFF);
    rd_chk("OUT_reset2",    A_OUT,    32'h0);
    rd_chk("OE_reset2",     A_OE,     32'h0);
    rd_chk("PU_reset2",     A_PU,     32'h0);
    rd_chk("PD_reset2",     A_PD,     32'h0);
    rd_chk("IE_reset2",     A_IE,     32'h0);
    rd_chk("ITYPE_reset2",  A_ITYPE,  32'h0);
    rd_chk("IPOL_reset2",   A_IPOL,   32'h0);
    rd_chk("IP_reset2",     A_IP,     32'h0);
    rd_chk("PINMUX_reset2", A_PINMUX, 32'h0);
    // no stale edge when switching to edge type right after reset
    wr(A_IPOL, 32'hFF); wr(A_ITYPE, 32'hFF);
    tick(3);
    rd_chk("IP_no_stale_edge_after_reset", A_IP, 32'h0);
    do_reset(2);
    gpio_i = 16'h0; tick(3);
    test_end();
  endtask

  task automatic sr_gpio_reg_access_test();
    logic [11:0] ra [8];
    logic [31:0] mk [8];
    logic [31:0] pat, exp;
    test_begin("sr_gpio_reg_access_test");
    ra = '{A_OUT, A_OE, A_PU, A_PD, A_IE, A_ITYPE, A_IPOL, A_PINMUX};
    mk = '{32'hFFFF, 32'hFFFF, 32'hFFFF, 32'hFFFF, 32'hFF, 32'hFF, 32'hFF, 32'h3};
    do_reset(2);
    gpio_i = 16'h0; tick(3);
    // all-ones (reserved bits read 0), all-zeros, patterns
    for (int i = 0; i < 8; i++) begin
      wr(ra[i], 32'hFFFFFFFF); rd_chk($sformatf("reg%03h_ones", ra[i]), ra[i], mk[i]);
      // the other registers are untouched
      for (int j = i + 1; j < 8; j++) rd_chk($sformatf("reg%03h_untouched", ra[j]), ra[j], 32'h0);
      wr(ra[i], 32'h0);        rd_chk($sformatf("reg%03h_zeros", ra[i]), ra[i], 32'h0);
      wr(ra[i], 32'hA5A55A5A); rd_chk($sformatf("reg%03h_pat1", ra[i]), ra[i], 32'hA5A55A5A & mk[i]);
      wr(ra[i], 32'h5A5AA5A5); rd_chk($sformatf("reg%03h_pat2", ra[i]), ra[i], 32'h5A5AA5A5 & mk[i]);
      // walking one
      for (int b = 0; b < 32; b++) begin
        wr(ra[i], 32'h1 << b);
        rd_chk($sformatf("reg%03h_walk%0d", ra[i], b), ra[i], (32'h1 << b) & mk[i]);
      end
      // byte strobes: only strobed bytes change
      wr(ra[i], 32'h0);
      exp = 32'h0;
      for (int s = 0; s < 16; s++) begin
        pat = rnd();
        wrs(ra[i], pat, s[3:0]);
        for (int k = 0; k < 4; k++) if (s[k]) exp[8*k +: 8] = pat[8*k +: 8];
        rd_chk($sformatf("reg%03h_strb%0h", ra[i], s), ra[i], exp & mk[i]);
      end
      wr(ra[i], 32'h0);
    end
    // IN is read-only
    gpio_i = 16'h1234; tick(3);
    wr(A_IN, 32'hFFFFFFFF); rd_chk("IN_readonly", A_IN, 32'h1234);
    wr(A_IN, 32'h0);        rd_chk("IN_readonly2", A_IN, 32'h1234);
    gpio_i = 16'h0; tick(3);
    // IP level bits: writes have no effect (all pins low, IPOL = 0 -> IP = FF)
    rd_chk("IP_level_low", A_IP, 32'hFF);
    wr(A_IP, 32'hFFFFFFFF); rd_chk("IP_level_write_ones", A_IP, 32'hFF);
    wr(A_IP, 32'h0);        rd_chk("IP_level_write_zeros", A_IP, 32'hFF);
    // unmapped offsets: read 0, ignore writes, registers keep their values
    wr(A_OUT, 32'h1111); wr(A_OE, 32'h2222); wr(A_PU, 32'h3333); wr(A_PD, 32'h4444);
    wr(A_IE, 32'h00);    wr(A_ITYPE, 32'h66); wr(A_IPOL, 32'h77); wr(A_PINMUX, 32'h0);
    for (int a = 12'h028; a <= 12'hFFC; a += 4) begin
      // every word up to 0x0FC, then a sparse sweep (aliases of each register)
      if (a < 12'h100 || (a & 12'h03C) == ((a >> 6) & 12'h03C) || (a % 12'h0C4) == 0 || a >= 12'hFC0) begin
        wr(a[11:0], 32'hFFFFFFFF);
        rd_chk($sformatf("unmapped_%03h", a), a[11:0], 32'h0);
      end
    end
    for (int k = 6; k < 12; k++)                      // one address bit above the map at a time
      for (int r = 0; r < 10; r++) begin
        wr((12'h1 << k) | (r[11:0] << 2), 32'hFFFFFFFF);
        rd_chk($sformatf("alias_%03h", (12'h1 << k) | (r << 2)), (12'h1 << k) | (r[11:0] << 2), 32'h0);
      end
    rd_chk("OUT_after_unmapped",    A_OUT,    32'h1111);
    rd_chk("OE_after_unmapped",     A_OE,     32'h2222);
    rd_chk("PU_after_unmapped",     A_PU,     32'h3333);
    rd_chk("PD_after_unmapped",     A_PD,     32'h4444);
    rd_chk("IE_after_unmapped",     A_IE,     32'h00);
    rd_chk("ITYPE_after_unmapped",  A_ITYPE,  32'h66);
    rd_chk("IPOL_after_unmapped",   A_IPOL,   32'h77);
    rd_chk("PINMUX_after_unmapped", A_PINMUX, 32'h0);
    // randomized register traffic (pins quiet), every read checked by the model
    for (int n = 0; n < 1500; n++) begin
      int unsigned r = rnd();
      logic [11:0] a;
      a = (r[7:4] < 12) ? {6'h0, (r[11:8] % 4'd10), 2'b00} : {r[23:14], 2'b00};
      if (r[0]) wrs(a, rnd(), (r[3:1] == 0) ? rnd()[3:0] : 4'hF);
      else      rd(a, d);
      if (r[31:29] == 0) tick(r[28:27]);
    end
    do_reset(2); tick(3);
    test_end();
  endtask

  // F2 ----------------------------------------------------------------------
  task automatic sr_gpio_output_test();
    test_begin("sr_gpio_output_test");
    do_reset(2); tick(2);
    for (int p = 0; p < 16; p++) begin
      wr(A_OUT, 32'h1 << p);
      chk($sformatf("gpio_o_walk1_%0d", p), 32'h1 << p, {16'h0, gpio_o});
      chk("gpio_oe_unchanged", 32'h0, {16'h0, gpio_oe});
      wr(A_OUT, ~(32'h1 << p));
      chk($sformatf("gpio_o_walk0_%0d", p), 32'hFFFF & ~(32'h1 << p), {16'h0, gpio_o});
    end
    wr(A_OUT, 32'h0);
    for (int p = 0; p < 16; p++) begin
      wr(A_OE, 32'h1 << p);
      chk($sformatf("gpio_oe_walk1_%0d", p), 32'h1 << p, {16'h0, gpio_oe});
      chk("gpio_o_unchanged", 32'h0, {16'h0, gpio_o});
      wr(A_OE, ~(32'h1 << p));
      chk($sformatf("gpio_oe_walk0_%0d", p), 32'hFFFF & ~(32'h1 << p), {16'h0, gpio_oe});
    end
    // the pad inputs have no influence on the outputs
    wr(A_OUT, 32'h3C5A); wr(A_OE, 32'hF00F);
    gpio_i = 16'hFFFF; tick(4);
    chk("gpio_o_vs_pins", 32'h3C5A, {16'h0, gpio_o});
    chk("gpio_oe_vs_pins", 32'hF00F, {16'h0, gpio_oe});
    gpio_i = 16'h0; tick(4);
    // byte strobes reach the pins per byte
    wrs(A_OUT, 32'hFFFFFFFF, 4'b0010);
    chk("gpio_o_strb1", 32'hFF5A, {16'h0, gpio_o});
    wrs(A_OE, 32'h00000000, 4'b0001);
    chk("gpio_oe_strb0", 32'hF000, {16'h0, gpio_oe});
    // random
    for (int n = 0; n < 400; n++) begin
      logic [31:0] vo, ve;
      vo = rnd(); ve = rnd();
      wr(A_OUT, vo); wr(A_OE, ve);
      chk("gpio_o_rand", {16'h0, vo[15:0]}, {16'h0, gpio_o});
      chk("gpio_oe_rand", {16'h0, ve[15:0]}, {16'h0, gpio_oe});
    end
    do_reset(2); tick(2);
    test_end();
  endtask

  task automatic sr_gpio_pull_test();
    test_begin("sr_gpio_pull_test");
    do_reset(2); tick(2);
    for (int p = 0; p < 16; p++) begin
      wr(A_PU, 32'h1 << p);
      chk($sformatf("gpio_pu_walk1_%0d", p), 32'h1 << p, {16'h0, gpio_pu});
      chk("gpio_pd_unchanged", 32'h0, {16'h0, gpio_pd});
      chk("gpio_o_unchanged", 32'h0, {16'h0, gpio_o});
      chk("gpio_oe_unchanged", 32'h0, {16'h0, gpio_oe});
    end
    wr(A_PU, 32'h0);
    for (int p = 0; p < 16; p++) begin
      wr(A_PD, 32'h1 << p);
      chk($sformatf("gpio_pd_walk1_%0d", p), 32'h1 << p, {16'h0, gpio_pd});
      chk("gpio_pu_unchanged", 32'h0, {16'h0, gpio_pu});
    end
    // both pulls on the same pin are allowed (plain register outputs)
    wr(A_PU, 32'hFFFF); wr(A_PD, 32'hFFFF);
    chk("gpio_pu_all", 32'hFFFF, {16'h0, gpio_pu});
    chk("gpio_pd_all", 32'hFFFF, {16'h0, gpio_pd});
    // not affected by OE / PINMUX
    wr(A_OE, 32'hFFFF); wr(A_PINMUX, 32'h3); wr(A_PU, 32'h8001); wr(A_PD, 32'h4002);
    chk("gpio_pu_mux", 32'h8001, {16'h0, gpio_pu});
    chk("gpio_pd_mux", 32'h4002, {16'h0, gpio_pd});
    wr(A_PINMUX, 32'h0); wr(A_OE, 32'h0);
    for (int n = 0; n < 400; n++) begin
      logic [31:0] vu, vd;
      vu = rnd(); vd = rnd();
      wr(A_PU, vu); wr(A_PD, vd);
      chk("gpio_pu_rand", {16'h0, vu[15:0]}, {16'h0, gpio_pu});
      chk("gpio_pd_rand", {16'h0, vd[15:0]}, {16'h0, gpio_pd});
    end
    do_reset(2); tick(2);
    test_end();
  endtask

  // F3 ----------------------------------------------------------------------
  // A read started at t (1 ns after a rising edge) samples IN in the cycle
  // after the next rising edge. A pin changed at t has passed 1 rising edge
  // then (not visible); a pin changed one cycle earlier has passed 2 (visible).
  task automatic sr_gpio_input_test();
    logic [15:0] base;
    test_begin("sr_gpio_input_test");
    do_reset(2); tick(3);
    for (int pass = 0; pass < 4; pass++) begin
      // direction must not matter: OE = 0, OE = all, random, plus PINMUX
      case (pass)
        0: begin wr(A_OE, 32'h0); end
        1: begin wr(A_OE, 32'hFFFF); wr(A_OUT, 32'h5555); end
        2: begin wr(A_OE, 32'h0F0F); wr(A_OUT, 32'hFFFF); end
        3: begin wr(A_OE, 32'h0); wr(A_PINMUX, 32'h3); end
      endcase
      base = (pass[0]) ? 16'hFFFF : 16'h0000;
      gpio_i = base; tick(4);
      rd_chk("IN_base", A_IN, {16'h0, base});
      for (int p = 0; p < 16; p++) begin
        // change at the start of the read: 1 edge -> old value
        gpio_i[p] = ~base[p];
        rd(A_IN, d);
        chk($sformatf("IN_pin%0d_after_1_edge", p), {16'h0, base}, d);
        // now 3 edges have passed -> new value
        rd(A_IN, d);
        chk($sformatf("IN_pin%0d_after_3_edges", p), {16'h0, base ^ (16'h1 << p)}, d);
        // change back one cycle before the read: 2 edges -> new value
        gpio_i[p] = base[p];
        tick(1);
        rd(A_IN, d);
        chk($sformatf("IN_pin%0d_after_2_edges", p), {16'h0, base}, d);
      end
      // a one-cycle pulse passes the synchroniser (seen exactly once)
      gpio_i = base ^ 16'h8421; tick(1); gpio_i = base;
      rd(A_IN, d);  chk("IN_pulse_seen", {16'h0, base ^ 16'h8421}, d);
      rd(A_IN, d);  chk("IN_pulse_gone", {16'h0, base}, d);
    end
    wr(A_PINMUX, 32'h0);
    // random pins, IN read continuously (model-checked)
    bg_rate = 2; bg_pins = 1'b1;
    for (int n = 0; n < 1500; n++) begin
      rd(A_IN, d);
      if (rnd()[2:0] == 0) tick(rnd()[1:0]);
    end
    bg_pins = 1'b0; tick(1);
    gpio_i = 16'h0; pwm_i = 2'b0;
    do_reset(2); tick(3);
    test_end();
  endtask

  // F4 ----------------------------------------------------------------------
  task automatic sr_gpio_irq_level_test();
    test_begin("sr_gpio_irq_level_test");
    do_reset(2);
    gpio_i = 16'h0; tick(3);
    // after reset: level low, all pins low -> IP = FF, irq masked
    rd_chk("IP_level_low_all", A_IP, 32'hFF);
    chk("irq_masked", 32'h0, {24'h0, irq});
    for (int p = 0; p < 8; p++) begin
      wr(A_IE, 32'h1 << p);
      chk($sformatf("irq_ie_walk_%0d", p), 32'h1 << p, {24'h0, irq});
    end
    wr(A_IE, 32'hFF);
    chk("irq_low_all", 32'hFF, {24'h0, irq});
    // active low: pin high removes the interrupt exactly 2 rising edges later
    for (int p = 0; p < 8; p++) begin
      gpio_i[p] = 1'b1;
      tick(1); chk($sformatf("irq_low_pin%0d_1edge", p), 32'hFF, {24'h0, irq});
      tick(1); chk($sformatf("irq_low_pin%0d_2edge", p), 32'hFF & ~(32'h1 << p), {24'h0, irq});
      rd_chk("IP_low_pin", A_IP, 32'hFF & ~(32'h1 << p));
      gpio_i[p] = 1'b0;
      tick(1); chk($sformatf("irq_low_pin%0d_back_1edge", p), 32'hFF & ~(32'h1 << p), {24'h0, irq});
      tick(1); chk($sformatf("irq_low_pin%0d_back_2edge", p), 32'hFF, {24'h0, irq});
    end
    // active high
    wr(A_IPOL, 32'hFF);
    chk("irq_high_none", 32'h0, {24'h0, irq});
    for (int p = 0; p < 8; p++) begin
      gpio_i[p] = 1'b1;
      tick(1); chk($sformatf("irq_high_pin%0d_1edge", p), 32'h0, {24'h0, irq});
      tick(1); chk($sformatf("irq_high_pin%0d_2edge", p), 32'h1 << p, {24'h0, irq});
      // level bits are read-only: writing 1 (or 0) does nothing
      wr(A_IP, 32'hFFFFFFFF);
      chk($sformatf("irq_high_pin%0d_after_w1", p), 32'h1 << p, {24'h0, irq});
      rd_chk("IP_level_after_w1", A_IP, 32'h1 << p);
      wr(A_IP, 32'h0);
      rd_chk("IP_level_after_w0", A_IP, 32'h1 << p);
      // IE masks irq, not IP
      wr(A_IE, 32'hFF & ~(32'h1 << p));
      chk($sformatf("irq_high_pin%0d_masked", p), 32'h0, {24'h0, irq});
      rd_chk("IP_level_masked_raw", A_IP, 32'h1 << p);
      wr(A_IE, 32'hFF);
      chk($sformatf("irq_high_pin%0d_unmasked", p), 32'h1 << p, {24'h0, irq});
      gpio_i[p] = 1'b0;
      tick(1); chk($sformatf("irq_high_pin%0d_back_1edge", p), 32'h1 << p, {24'h0, irq});
      tick(1); chk($sformatf("irq_high_pin%0d_back_2edge", p), 32'h0, {24'h0, irq});
    end
    // mixed polarity; IPOL change acts at once on a level bit
    gpio_i = 16'h00F0; tick(3);
    wr(A_IPOL, 32'hCC);                     // pins 7:4 high, 3:0 low
    chk("irq_mixed_pol", 32'hC3, {24'h0, irq});   // 7,6: high&pol1; 5,4: high&pol0 -> 0; 3,2: low&pol1 -> 0; 1,0: low&pol0
    rd_chk("IP_mixed_pol", A_IP, 32'hC3);
    wr(A_IPOL, 32'h33);
    chk("irq_mixed_pol_inv", 32'h3C, {24'h0, irq});
    // pins 8-15 never interrupt (write the upper bits of the control registers too)
    wr(A_IE, 32'hFFFFFFFF); wr(A_IPOL, 32'hFFFFFFFF);
    gpio_i = 16'h0000; tick(3);
    chk("irq_none", 32'h0, {24'h0, irq});
    for (int p = 8; p < 16; p++) begin
      gpio_i[p] = 1'b1; tick(4);
      chk($sformatf("irq_pin%0d_high", p), 32'h0, {24'h0, irq});
      rd_chk("IP_upper_pins", A_IP, 32'h0);
      gpio_i[p] = 1'b0; tick(4);
      chk($sformatf("irq_pin%0d_low", p), 32'h0, {24'h0, irq});
    end
    wr(A_IPOL, 32'h0);
    gpio_i = 16'hFF00; tick(3);
    chk("irq_low_pins_only_0_7", 32'hFF, {24'h0, irq});
    gpio_i = 16'h00FF; tick(3);
    chk("irq_low_pins_8_15_low", 32'h00, {24'h0, irq});
    rd_chk("IP_pins_8_15_low", A_IP, 32'h0);
    // random: pins toggling, IE / IPOL rewritten, IP read (level type only)
    bg_rate = 3; bg_pins = 1'b1;
    for (int n = 0; n < 2000; n++) begin
      int unsigned r = rnd();
      case (r[2:0])
        0: wr(A_IE, rnd());
        1: wr(A_IPOL, rnd());
        2: wr(A_IP, rnd());
        3, 4: rd(A_IP, d);
        5: rd(A_IN, d);
        default: tick(1 + r[5:4]);
      endcase
    end
    bg_pins = 1'b0; tick(1);
    gpio_i = 16'h0; pwm_i = 2'b0;
    do_reset(2); tick(3);
    test_end();
  endtask

  // F5 ----------------------------------------------------------------------
  // helper: all pins low and synchronised, edge type with polarity pol, IP clear
  task automatic edge_setup(input logic [7:0] pol, input logic [15:0] pins);
    wr(A_ITYPE, 32'h0);
    gpio_i = pins; tick(4);
    wr(A_IPOL, {24'h0, pol});
    wr(A_ITYPE, 32'hFF);
    wr(A_IE, 32'hFF);
    tick(2);
  endtask

  task automatic sr_gpio_irq_edge_test();
    test_begin("sr_gpio_irq_edge_test");
    do_reset(2);
    gpio_i = 16'h0; tick(3);

    // ---- rising edge: set exactly 3 rising clock edges after the pad change
    edge_setup(8'hFF, 16'h0000);
    rd_chk("IP_edge_idle", A_IP, 32'h0);
    chk("irq_edge_idle", 32'h0, {24'h0, irq});
    for (int p = 0; p < 8; p++) begin
      gpio_i[p] = 1'b1;
      tick(2); chk($sformatf("irq_rise_pin%0d_2edges", p), 32'h0, {24'h0, irq});
      tick(1); chk($sformatf("irq_rise_pin%0d_3edges", p), 32'h1 << p, {24'h0, irq});
      // sticky while the pin stays high and after it falls (falling edge is not an event)
      tick(3); chk($sformatf("irq_rise_pin%0d_sticky", p), 32'h1 << p, {24'h0, irq});
      gpio_i[p] = 1'b0;
      tick(5); chk($sformatf("irq_rise_pin%0d_sticky_after_fall", p), 32'h1 << p, {24'h0, irq});
      rd_chk("IP_rise_sticky", A_IP, 32'h1 << p);
      // W1C: writing 0 keeps, other bits keep, no strobe on byte 0 keeps, 1 clears
      wr(A_IP, 32'h0);
      chk($sformatf("irq_rise_pin%0d_w0", p), 32'h1 << p, {24'h0, irq});
      wr(A_IP, 32'hFFFFFF00 | (32'hFF & ~(32'h1 << p)));
      chk($sformatf("irq_rise_pin%0d_w1_others", p), 32'h1 << p, {24'h0, irq});
      wrs(A_IP, 32'hFFFFFFFF, 4'b1110);
      chk($sformatf("irq_rise_pin%0d_w1_nostrobe", p), 32'h1 << p, {24'h0, irq});
      wrs(A_IP, 32'h1 << p, 4'b0001);
      chk($sformatf("irq_rise_pin%0d_w1c", p), 32'h0, {24'h0, irq});
      rd_chk("IP_rise_cleared", A_IP, 32'h0);
    end

    // ---- falling edge
    edge_setup(8'h00, 16'h00FF);
    rd_chk("IP_fall_idle", A_IP, 32'h0);
    for (int p = 0; p < 8; p++) begin
      gpio_i[p] = 1'b0;
      tick(2); chk($sformatf("irq_fall_pin%0d_2edges", p), 32'h0, {24'h0, irq});
      tick(1); chk($sformatf("irq_fall_pin%0d_3edges", p), 32'h1 << p, {24'h0, irq});
      gpio_i[p] = 1'b1;                     // rising edge: not an event for polarity 0
      tick(5); chk($sformatf("irq_fall_pin%0d_sticky", p), 32'h1 << p, {24'h0, irq});
      wr(A_IP, 32'h1 << p);
      chk($sformatf("irq_fall_pin%0d_w1c", p), 32'h0, {24'h0, irq});
      tick(4); chk($sformatf("irq_fall_pin%0d_stays_clear", p), 32'h0, {24'h0, irq});
    end

    // ---- wrong-polarity edges never set; a 1-cycle pulse is caught
    edge_setup(8'hF0, 16'h000F);            // pins 7:4 rising, pins 3:0 falling
    gpio_i = 16'h00F0; tick(1);             // 7:4 rise (event), 3:0 fall (event)
    gpio_i = 16'h000F; tick(6);             // back after one cycle
    rd_chk("IP_pulse_caught", A_IP, 32'hFF);
    wr(A_IP, 32'hFF);
    rd_chk("IP_pulse_cleared", A_IP, 32'h0);
    edge_setup(8'h0F, 16'h000F);            // pins 7:4 falling (low now), 3:0 rising (high now)
    gpio_i = 16'h00F0; tick(6);             // 7:4 rise, 3:0 fall: both the wrong direction
    rd_chk("IP_wrong_direction", A_IP, 32'h0);
    chk("irq_wrong_direction", 32'h0, {24'h0, irq});
    gpio_i = 16'h000F; tick(6);             // now the right direction
    rd_chk("IP_right_direction", A_IP, 32'hFF);

    // ---- IE masks irq but the edge is still captured
    edge_setup(8'hFF, 16'h0000);
    wr(A_IP, 32'hFF);
    wr(A_IE, 32'h00);
    gpio_i = 16'h00FF; tick(5);
    chk("irq_edge_masked", 32'h0, {24'h0, irq});
    rd_chk("IP_edge_masked_raw", A_IP, 32'hFF);
    wr(A_IE, 32'hA5);
    chk("irq_edge_partially_unmasked", 32'hA5, {24'h0, irq});
    wr(A_IE, 32'hFF);
    chk("irq_edge_unmasked", 32'hFF, {24'h0, irq});
    wr(A_IP, 32'h0F);
    chk("irq_edge_partial_clear", 32'hF0, {24'h0, irq});
    wr(A_IP, 32'hF0);
    chk("irq_edge_all_clear", 32'h00, {24'h0, irq});

    // ---- set wins over clear: sweep the pad edge against the clearing write.
    // The write starts at tw and takes effect at the 2nd rising edge after tw;
    // an edge on a pad changed at tp is captured at the 3rd rising edge after tp.
    //   tp <  tw - 1 cycle : captured before the clear   -> cleared (0)
    //   tp == tw - 1 cycle : captured in the clear cycle -> set wins (1)
    //   tp >  tw - 1 cycle : captured after the clear    -> set (1)
    for (int pol = 0; pol < 2; pol++) begin
      for (int dly = 0; dly < 8; dly++) begin    // pad edge at t0 + dly, write at t0 + 4
        for (int p = 0; p < 8; p += 3) begin
          logic [15:0] idle;
          idle = pol ? 16'h0000 : 16'h00FF;
          edge_setup(pol ? 8'hFF : 8'h00, idle);
          // make the bit pending first, return the pin to idle
          gpio_i[p] = ~idle[p]; tick(1); gpio_i[p] = idle[p]; tick(6);
          chk("irq_setwins_pre", 32'h1 << p, {24'h0, irq});
          fork
            begin tick(dly); gpio_i[p] = ~idle[p]; end
            begin tick(4); wr(A_IP, 32'h1 << p); end
          join
          tick(6);
          chk($sformatf("irq_setwins_pol%0d_dly%0d_pin%0d", pol, dly, p),
              (dly >= 3) ? (32'h1 << p) : 32'h0, {24'h0, irq});
          rd_chk($sformatf("IP_setwins_pol%0d_dly%0d_pin%0d", pol, dly, p), A_IP,
                 (dly >= 3) ? (32'h1 << p) : 32'h0);
        end
      end
    end

    // ---- ITYPE changes
    // level -> edge with the pin at its active level: no stale edge
    edge_setup(8'hFF, 16'h0000);
    wr(A_ITYPE, 32'h00);
    gpio_i = 16'h00FF; tick(4);
    rd_chk("IP_level_high_before_switch", A_IP, 32'hFF);
    wr(A_ITYPE, 32'hFF);
    chk("irq_no_stale_edge", 32'h0, {24'h0, irq});
    tick(4);
    rd_chk("IP_no_stale_edge", A_IP, 32'h0);
    // edges that happened while level type are not remembered
    wr(A_ITYPE, 32'h00);
    gpio_i = 16'h0000; tick(4); gpio_i = 16'h00FF; tick(4);
    wr(A_ITYPE, 32'hFF); tick(2);
    rd_chk("IP_edge_during_level_not_kept", A_IP, 32'h0);
    // pending edge bit is dropped by a pass through level type
    gpio_i = 16'h0000; tick(4); gpio_i = 16'h00FF; tick(4);
    rd_chk("IP_edge_pending", A_IP, 32'hFF);
    wr(A_ITYPE, 32'hF0);                    // pins 3:0 level (high, pol 1 -> 1), 7:4 keep the edge bit
    rd_chk("IP_mixed_type", A_IP, 32'hFF);
    gpio_i = 16'h0000; tick(4);
    rd_chk("IP_mixed_type_pins_low", A_IP, 32'hF0);
    wr(A_ITYPE, 32'hFF); tick(2);
    rd_chk("IP_sticky_dropped_by_level", A_IP, 32'hF0);
    wr(A_IP, 32'hFF);
    rd_chk("IP_cleared", A_IP, 32'h0);
    // ---- IPOL changes in edge type: no event by itself, the pending bit stays,
    //      later edges follow the new polarity
    gpio_i = 16'h00FF; tick(4);             // rising: all pending
    wr(A_IP, 32'h0F);                       // keep 7:4 pending
    wr(A_IPOL, 32'h00);                     // now falling
    tick(4);
    rd_chk("IP_after_ipol_change", A_IP, 32'hF0);
    wr(A_IP, 32'hF0);
    gpio_i = 16'h0000; tick(4);             // falling edge on all
    rd_chk("IP_fall_after_ipol_change", A_IP, 32'hFF);
    wr(A_IP, 32'hFF);
    gpio_i = 16'h00FF; tick(4);             // rising: no event for polarity 0
    rd_chk("IP_rise_ignored_after_ipol_change", A_IP, 32'h0);

    // ---- pins 8-15 never interrupt
    wr(A_ITYPE, 32'hFFFFFFFF); wr(A_IE, 32'hFFFFFFFF);
    wr(A_IPOL, 32'hFFFFFFFF);
    gpio_i = 16'h00FF; tick(4); wr(A_IP, 32'hFF);
    gpio_i = 16'hFFFF; tick(5); gpio_i = 16'h00FF; tick(5); gpio_i = 16'hFFFF; tick(5);
    chk("irq_pins_8_15_edges", 32'h0, {24'h0, irq});
    rd_chk("IP_pins_8_15_edges", A_IP, 32'h0);

    // ---- random: pins toggling, mixed level / edge, W1C traffic
    bg_rate = 3; bg_pins = 1'b1;
    for (int n = 0; n < 3000; n++) begin
      int unsigned r = rnd();
      case (r[3:0])
        0: wr(A_IE, rnd());
        1: wr(A_IPOL, rnd());
        2: wr(A_ITYPE, (r[8]) ? 32'hFF : rnd());
        3, 4, 5, 6: wrs(A_IP, rnd() | ((r[9]) ? 32'hFF : 32'h0), (r[12:10] == 0) ? rnd()[3:0] : 4'hF);
        7, 8, 9: rd(A_IP, d);
        10: rd(A_IN, d);
        default: tick(1 + r[5:4]);
      endcase
      if (n == 1500) bg_rate = 5;           // slower pins: more clears that stick
    end
    bg_pins = 1'b0; tick(1);
    gpio_i = 16'h0; pwm_i = 2'b0;
    do_reset(2); tick(3);
    test_end();
  endtask

  // F6 ----------------------------------------------------------------------
  task automatic sr_gpio_pinmux_test();
    test_begin("sr_gpio_pinmux_test");
    do_reset(2);
    gpio_i = 16'h0; pwm_i = 2'b00; tick(3);
    // PINMUX = 0: pwm_i has no effect
    for (int v = 0; v < 4; v++) begin
      pwm_i = v[1:0]; #2;
      chk("gpio_o_mux0", 32'h0, {16'h0, gpio_o});
      chk("gpio_oe_mux0", 32'h0, {16'h0, gpio_oe});
      tick(1);
    end
    for (int oc = 0; oc < 4; oc++) begin    // OUT / OE of the muxed pins: 00, 01, 10, 11
      logic [15:0] vout, voe;
      vout = oc[0] ? 16'hC000 : 16'h0000;
      voe  = oc[1] ? 16'hC000 : 16'h0000;
      wr(A_OUT, {16'h0, vout | 16'h1234}); wr(A_OE, {16'h0, voe | 16'h0A51});
      for (int mx = 0; mx < 4; mx++) begin
        wr(A_PINMUX, mx);
        for (int v = 0; v < 8; v++) begin
          logic [15:0] eo, ee;
          pwm_i = v[1:0] ^ {v[2], v[2]};
          #2;                                // combinational path pwm_i -> gpio_o
          eo = vout | 16'h1234; ee = voe | 16'h0A51;
          if (mx[0]) begin eo[14] = pwm_i[0]; ee[14] = 1'b1; end
          if (mx[1]) begin eo[15] = pwm_i[1]; ee[15] = 1'b1; end
          chk($sformatf("gpio_o_mux%0d_pwm%0d", mx, pwm_i), {16'h0, eo}, {16'h0, gpio_o});
          chk($sformatf("gpio_oe_mux%0d_pwm%0d", mx, pwm_i), {16'h0, ee}, {16'h0, gpio_oe});
          tick(1);
          chk($sformatf("gpio_o_mux%0d_pwm%0d_next", mx, pwm_i), {16'h0, eo}, {16'h0, gpio_o});
        end
        // registers keep their values, pulls untouched
        rd_chk("OUT_kept_under_mux", A_OUT, {16'h0, vout | 16'h1234});
        rd_chk("OE_kept_under_mux",  A_OE,  {16'h0, voe | 16'h0A51});
        chk("gpio_pu_under_mux", 32'h0, {16'h0, gpio_pu});
        chk("gpio_pd_under_mux", 32'h0, {16'h0, gpio_pd});
      end
      wr(A_PINMUX, 32'h0);
      chk("gpio_o_mux_off", {16'h0, vout | 16'h1234}, {16'h0, gpio_o});
      chk("gpio_oe_mux_off", {16'h0, voe | 16'h0A51}, {16'h0, gpio_oe});
    end
    // IN of a muxed pin still shows the pad, not pwm_i
    wr(A_PINMUX, 32'h3);
    pwm_i = 2'b11; gpio_i = 16'h0000; tick(4);
    rd_chk("IN_muxed_pad_low", A_IN, 32'h0);
    pwm_i = 2'b00; gpio_i = 16'hC000; tick(4);
    rd_chk("IN_muxed_pad_high", A_IN, 32'hC000);
    // upper PINMUX bits do not exist, strobe on byte 0 only
    wr(A_PINMUX, 32'hFFFFFFFC);
    rd_chk("PINMUX_reserved", A_PINMUX, 32'h0);
    wrs(A_PINMUX, 32'hFFFFFFFF, 4'b1110);
    rd_chk("PINMUX_nostrobe", A_PINMUX, 32'h0);
    chk("gpio_oe_reserved_mux", 32'h0A51 | 32'hC000, {16'h0, gpio_oe});
    // random: pwm_i toggling every cycle, PINMUX / OUT / OE rewritten
    bg_rate = 3; bg_pins = 1'b1;
    for (int n = 0; n < 2000; n++) begin
      int unsigned r = rnd();
      case (r[2:0])
        0, 1: wr(A_PINMUX, rnd());
        2: wr(A_OUT, rnd());
        3: wr(A_OE, rnd());
        4: rd(A_PINMUX, d);
        default: tick(1 + r[5:4]);
      endcase
    end
    bg_pins = 1'b0; tick(1);
    gpio_i = 16'h0; pwm_i = 2'b0;
    do_reset(2); tick(3);
    test_end();
  endtask

  // all features together: random pins + pwm + full register traffic + resets
  task automatic sr_gpio_random_all();
    test_begin("sr_gpio_random_traffic");
    do_reset(2); tick(2);
    bg_rate = 3; bg_pins = 1'b1;
    for (int n = 0; n < 6000; n++) begin
      int unsigned r = rnd();
      logic [11:0] a;
      if (r[7:4] < 13) a = {6'h0, (r[11:8] % 4'd10), 2'b00};
      else             a = {r[23:14], 2'b00};
      if (r[3:0] < 3)       a = A_IP;
      if (r[0] || r[3:0] == 2) wrs(a, rnd(), (r[14:12] == 0) ? rnd()[3:0] : 4'hF);
      else                     rd(a, d);
      if (r[31:30] == 0) tick(r[29:27]);
      if (n % 1500 == 1499) begin do_reset(1 + r[20]); end
      if (n == 3000) bg_rate = 5;
    end
    bg_pins = 1'b0; tick(1);
    gpio_i = 16'h0; pwm_i = 2'b0;
    do_reset(2); tick(3);
    test_end();
  endtask

  // -------------------------------------------------------------------- main
  initial begin
    void'($urandom(32'd20261129));
    rst = 1'b1;
    tick(3);
    sr_gpio_reg_reset_test();
    sr_gpio_reg_access_test();
    sr_gpio_output_test();
    sr_gpio_pull_test();
    sr_gpio_input_test();
    sr_gpio_irq_level_test();
    sr_gpio_irq_edge_test();
    sr_gpio_pinmux_test();
    sr_gpio_random_all();
    tick(5);
    if (errors == 0)
      $display("PASS sr_gpio_tb: %0d tests, %0d checks, %0d cycles", n_tests, checks, cycle);
    else
      $display("FAIL summary %0t mismatches exp=00000000 got=%08h (%0d checks, %0d cycles)", $time, errors, checks, cycle);
    $finish;
  end

  initial begin
    repeat (TIMEOUT_CYCLES) @(posedge clk);
    $display("FAIL %s %0t timeout exp=00000000 got=00000001", cur_test, $time);
    $finish;
  end
endmodule
