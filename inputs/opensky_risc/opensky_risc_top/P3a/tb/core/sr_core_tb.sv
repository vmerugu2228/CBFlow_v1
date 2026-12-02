// =============================================================================
// sr_core_tb — testbench for sr_core (RV32IMAC, M/U, PMP) with a behavioural
// memory, a CLINT-compatible timer / software interrupt block and a test device.
// Simulator: Verilator 5 (--binary --timing). Written from work/core_if.md only.
//
// Address map
//   0x8000_0000 + MEM_BYTES   RAM (hex image, +hex=<file>, one 32-bit word per line)
//   0x0200_0000 + 64 KB       CLINT subset: msip 0x0000, mtimecmp 0x4000/0x4004,
//                             mtime 0xBFF8/0xBFFC (other offsets read 0)
//   0x9000_0000 + 256 B       test device (register map below / README.md)
//   anything else             bus error (if_err / dm_err), dr_tcm = dm_tcm = 0
//
// Test device registers (32-bit, byte enables honoured)
//   0x00 IRQ_LEVEL   rw [0] msi [1] mti [2] mei   level driven on the irq pins (OR-ed with CLINT)
//   0x04 IRQ_ARM     rw [2:0] lines raised when the delay counter expires
//   0x08 IRQ_DELAY   rw N > 0: IRQ_LEVEL |= IRQ_ARM  N clock cycles after the write is granted
//                       (read: cycles left; 0 = idle; writing 0 cancels)
//   0x0C IRQ_CLR_DLY rw N > 0: IRQ_LEVEL &= ~IRQ_ARM N clock cycles after the write is granted
//   0x10 MTIME_LO    rw   0x14 MTIME_HI  rw   (same counter as CLINT mtime; +1 per clk)
//   0x18 MTIMECMP_LO rw   0x1C MTIMECMP_HI rw (same register as CLINT mtimecmp; reset 0)
//   0x20 PUTCHAR     w  [7:0] console character (printed per line as "[console] ...")
//   0x28 CYCLE_LO    r    0x2C CYCLE_HI r      clock cycles since reset release
//   0x30..0x3C SCRATCH0..3 rw  plain storage behind the slow data port (never TCM)
//   0x40 ID          r  0x5352_4531
//
// Plusargs
//   +hex=<file> +tohost=<hex> [+name=<str>] [+max_cycles=<n>]
//   +sig_begin=<hex> +sig_end=<hex> +sig=<file>
//   +slow=<seed>       slow memory: dr_tcm = dm_tcm = 0, 0-3 random cycles before if_gnt /
//                      dm_gnt and before if_rvalid / dm_rvalid
//   +slow_keep_tcm     with +slow: RAM keeps dr_tcm = dm_tcm = 1 (random fetch delays and slow
//                      device accesses only) — needed for LR / SC / AMO
//   +dr_hold           dr_rdata keeps its last value (SRAM-like) instead of being poisoned
//                      outside the one cycle in which the contract says it is valid
//   +no_proto_check    do not check request stability / alignment rules of core_if.md
//   +trace=<file>      (only when compiled with -DRVFI) one line per retired instruction
//
// Result: exactly one line starting with PASS, or lines starting with FAIL.
// =============================================================================
`timescale 1ns/1ps

module sr_core_tb;
  parameter int unsigned MEM_BYTES  = 4 * 1024 * 1024;
  parameter logic [31:0] MEM_BASE   = 32'h8000_0000;
  parameter logic [31:0] CLINT_BASE = 32'h0200_0000;
  parameter logic [31:0] DEV_BASE   = 32'h9000_0000;
  localparam int unsigned MEM_WORDS = MEM_BYTES / 4;
  localparam logic [31:0] POISON    = 32'hBAD0_BAD0;

  // ---------------------------------------------------------------- clock / reset
  logic clk = 1'b0;
  logic rst = 1'b1;
  always #5 clk = ~clk;

  // ---------------------------------------------------------------- DUT ports
  logic        if_req, if_gnt, if_rvalid, if_err;
  logic [31:0] if_addr, if_rdata;
  logic        dr_req, dr_tcm;
  logic [31:0] dr_addr, dr_rdata;
  logic        dm_req, dm_we, dm_tcm, dm_gnt, dm_rvalid, dm_err;
  logic [31:0] dm_addr, dm_wdata, dm_rdata;
  logic  [3:0] dm_be;
  logic        irq_msi, irq_mti, irq_mei;
  logic [63:0] mtime;
  logic        dbg_halted, dbg_reg_ack, dbg_reg_err, dbg_exec_done, dbg_exec_err;
  logic [31:0] dbg_reg_rdata;
  logic        core_wfi, debug_mode;
  logic  [1:0] priv;

  sr_core #(.RESET_PC(32'h8000_0000)) dut (
    .clk            (clk),
    .rst            (rst),
    .if_req         (if_req),
    .if_addr        (if_addr),
    .if_gnt         (if_gnt),
    .if_rvalid      (if_rvalid),
    .if_rdata       (if_rdata),
    .if_err         (if_err),
    .dr_req         (dr_req),
    .dr_addr        (dr_addr),
    .dr_tcm         (dr_tcm),
    .dr_rdata       (dr_rdata),
    .dm_req         (dm_req),
    .dm_addr        (dm_addr),
    .dm_we          (dm_we),
    .dm_be          (dm_be),
    .dm_wdata       (dm_wdata),
    .dm_tcm         (dm_tcm),
    .dm_gnt         (dm_gnt),
    .dm_rvalid      (dm_rvalid),
    .dm_rdata       (dm_rdata),
    .dm_err         (dm_err),
    .irq_msi        (irq_msi),
    .irq_mti        (irq_mti),
    .irq_mei        (irq_mei),
    .mtime          (mtime),
    .dbg_haltreq    (1'b0),
    .dbg_resumereq  (1'b0),
    .dbg_reset_halt (1'b0),
    .dbg_halted     (dbg_halted),
    .dbg_reg_req    (1'b0),
    .dbg_reg_we     (1'b0),
    .dbg_reg_addr   (16'h0),
    .dbg_reg_wdata  (32'h0),
    .dbg_reg_ack    (dbg_reg_ack),
    .dbg_reg_rdata  (dbg_reg_rdata),
    .dbg_reg_err    (dbg_reg_err),
    .dbg_exec_req   (1'b0),
    .dbg_exec_done  (dbg_exec_done),
    .dbg_exec_err   (dbg_exec_err),
    .core_wfi       (core_wfi),
    .debug_mode     (debug_mode),
    .priv           (priv)
  );

  // ---------------------------------------------------------------- options
  string       hexfile, sigfile, tname, tracefile;
  logic [31:0] tohost_addr = 32'hFFFF_FFFF;
  logic [31:0] sig_begin = '0, sig_end = '0;
  longint unsigned max_cycles = 2_000_000;
  int unsigned slow_seed = 0;
  bit          slow = 0, keep_tcm = 0, dr_hold = 0, proto_check = 1, have_sig = 0;
  bit          tcm_en = 1;

  // ---------------------------------------------------------------- memory
  logic [31:0] mem [0:MEM_WORDS-1];

  function automatic bit in_ram(input logic [31:0] a);
    return (a - MEM_BASE) < MEM_BYTES;
  endfunction
  function automatic bit in_clint(input logic [31:0] a);
    return (a - CLINT_BASE) < 32'h0001_0000;
  endfunction
  function automatic bit in_dev(input logic [31:0] a);
    return (a - DEV_BASE) < 32'h0000_0100;
  endfunction
  function automatic logic [31:0] ram_word(input logic [31:0] a);
    return mem[(a - MEM_BASE) >> 2];
  endfunction
  function automatic logic [31:0] merge(input logic [31:0] old, input logic [31:0] wd, input logic [3:0] be);
    return {be[3] ? wd[31:24] : old[31:24], be[2] ? wd[23:16] : old[23:16],
            be[1] ? wd[15:8]  : old[15:8],  be[0] ? wd[7:0]   : old[7:0]};
  endfunction
  function automatic logic [31:0] xorshift(input logic [31:0] s);
    logic [31:0] x;
    x = s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return x;
  endfunction

  // ---------------------------------------------------------------- test device state
  logic  [2:0] irq_level, irq_arm;
  logic [31:0] irq_delay, irq_clr_delay;
  logic        msip;
  logic [63:0] mtime_q, mtimecmp, cycle;
  logic [31:0] scratch [0:3];
  string       console_line = "";

  assign mtime   = mtime_q;
  assign irq_msi = irq_level[0] | msip;
  assign irq_mti = irq_level[1] | (mtime_q >= mtimecmp);
  assign irq_mei = irq_level[2];

  // registered-state read of a device / CLINT word; err = 1 when nothing is mapped
  function automatic logic [32:0] io_read(input logic [31:0] a);
    logic [31:0] d;
    logic        e;
    d = '0;
    e = 1'b0;
    if (in_clint(a)) begin
      case (a[15:2])
        14'h0000: d = {31'h0, msip};
        14'h1000: d = mtimecmp[31:0];
        14'h1001: d = mtimecmp[63:32];
        14'h2FFE: d = mtime_q[31:0];
        14'h2FFF: d = mtime_q[63:32];
        default:  d = '0;
      endcase
    end else if (in_dev(a)) begin
      case (a[7:2])
        6'h00: d = {29'h0, irq_level};
        6'h01: d = {29'h0, irq_arm};
        6'h02: d = irq_delay;
        6'h03: d = irq_clr_delay;
        6'h04: d = mtime_q[31:0];
        6'h05: d = mtime_q[63:32];
        6'h06: d = mtimecmp[31:0];
        6'h07: d = mtimecmp[63:32];
        6'h0A: d = cycle[31:0];
        6'h0B: d = cycle[63:32];
        6'h0C, 6'h0D, 6'h0E, 6'h0F: d = scratch[a[3:2]];
        6'h10: d = 32'h5352_4531;
        default: d = '0;
      endcase
    end else begin
      e = 1'b1;
    end
    return {e, d};
  endfunction

  // ---------------------------------------------------------------- fetch channel
  localparam int IFQ = 8;
  logic [31:0] ifq_addr [0:IFQ-1];
  int          ifq_dly  [0:IFQ-1];
  int          ifq_wp = 0, ifq_rp = 0;
  int          ifq_cnt = 0;
  logic  [1:0] if_gnt_wait = '0;
  logic [31:0] rng_if = 32'h1, rng_dm = 32'h2;

  assign if_gnt = !slow || (if_gnt_wait == 2'd0 && ifq_cnt < IFQ);

  always @(posedge clk) begin
    if (rst) begin
      ifq_wp = 0; ifq_rp = 0;
      ifq_cnt     <= 0;
      if_rvalid   <= 1'b0;
      if_rdata    <= POISON;
      if_err      <= 1'b0;
      if_gnt_wait <= '0;
    end else begin
      int cnt;
      cnt = ifq_cnt;
      // accept
      if (if_req && if_gnt) begin
        ifq_addr[ifq_wp] = if_addr;
        if (slow) begin
          rng_if = xorshift(rng_if);
          ifq_dly[ifq_wp] = int'(rng_if[9:8]);
          rng_if = xorshift(rng_if);
          if_gnt_wait <= rng_if[17:16];
        end else begin
          ifq_dly[ifq_wp] = 1;                 // P3: the ITCM answers two cycles after the request
        end
        ifq_wp = (ifq_wp + 1) % IFQ;
        cnt++;
      end else if (if_req && if_gnt_wait != 2'd0) begin
        if_gnt_wait <= if_gnt_wait - 2'd1;
      end
      // respond (the oldest request; a request granted in this cycle may answer in the next)
      if (cnt > 0 && ifq_dly[ifq_rp] == 0) begin
        if_rvalid <= 1'b1;
        if (in_ram(ifq_addr[ifq_rp])) begin
          if_rdata <= ram_word(ifq_addr[ifq_rp]);
          if_err   <= 1'b0;
        end else begin
          if_rdata <= 32'h0;
          if_err   <= 1'b1;
        end
        ifq_rp = (ifq_rp + 1) % IFQ;
        cnt--;
      end else begin
        if_rvalid <= 1'b0;
        if_rdata  <= POISON;
        if_err    <= 1'b0;
        if (cnt > 0) ifq_dly[ifq_rp] = ifq_dly[ifq_rp] - 1;
      end
      ifq_cnt <= cnt;
    end
  end

  // ---------------------------------------------------------------- fast read channel
  // P3 (core_if.md): the data of a fast read is valid two cycles after the request (the
  // TCM read data is registered next to the macros); dr_rdata_p is the macro output
  assign dr_tcm = tcm_en && in_ram(dr_addr);
  int unsigned n_rw_collision = 0;
  logic [31:0] dr_rdata_p;

  always @(posedge clk) dr_rdata <= dr_rdata_p;

  always @(posedge clk) begin
    if (dr_req && dr_tcm && !rst) begin
      dr_rdata_p <= ram_word(dr_addr);        // read-before-write
      if (dm_req && dm_gnt && dm_we && dm_tcm && dm_addr[31:2] == dr_addr[31:2]) begin
        if (n_rw_collision == 0)
          $display("WARN %s cycle=%0d fast read and TCM store to the same word 0x%08x in one cycle (core_if.md: never happens); old data returned",
                   tname, cycle, {dr_addr[31:2], 2'b00});
        n_rw_collision++;
      end
    end else if (!dr_hold) begin
      dr_rdata_p <= POISON;
    end
  end

  // ---------------------------------------------------------------- data port
  localparam int DMQ = 4;
  logic [31:0] dmq_data [0:DMQ-1];
  logic        dmq_err  [0:DMQ-1];
  int          dmq_dly  [0:DMQ-1];
  int          dmq_wp = 0, dmq_rp = 0;
  int          dmq_cnt = 0;
  logic  [1:0] dm_gnt_wait = '0;

  assign dm_tcm = tcm_en && in_ram(dm_addr);
  assign dm_gnt = dm_tcm || !slow || (dm_gnt_wait == 2'd0 && dmq_cnt == 0);

  // end of test
  bit          done = 0;
  logic [31:0] tohost_val = '0;
  int unsigned n_fail = 0;

  always @(posedge clk) begin
    if (rst) begin
      dmq_wp = 0; dmq_rp = 0;
      dmq_cnt       <= 0;
      dm_rvalid     <= 1'b0;
      dm_rdata      <= POISON;
      dm_err        <= 1'b0;
      dm_gnt_wait   <= '0;
      irq_level     <= '0;
      irq_arm       <= '0;
      irq_delay     <= '0;
      irq_clr_delay <= '0;
      msip          <= 1'b0;
      mtime_q       <= '0;
      mtimecmp      <= '0;          // as Spike's CLINT: MTIP is pending out of reset
      cycle         <= '0;
      for (int i = 0; i < 4; i++) scratch[i] <= '0;
    end else begin
      int          cnt;
      logic [2:0]  lvl;
      logic [63:0] mt;
      logic [32:0] rd;
      logic        respond;
      cnt = dmq_cnt;
      lvl = irq_level;
      mt  = mtime_q + 64'd1;
      cycle <= cycle + 64'd1;
      // delayed interrupt edges
      if (irq_delay != 0) begin
        irq_delay <= irq_delay - 1;
        if (irq_delay == 1) lvl |= irq_arm;
      end
      if (irq_clr_delay != 0) begin
        irq_clr_delay <= irq_clr_delay - 1;
        if (irq_clr_delay == 1) lvl &= ~irq_arm;
      end
      // ---- accept one request
      if (dm_req && dm_gnt) begin
        respond = 1'b1;
        rd      = 33'h0;
        if (in_ram(dm_addr)) begin
          if (dm_we) begin
            mem[(dm_addr - MEM_BASE) >> 2] <= merge(ram_word(dm_addr), dm_wdata, dm_be);
            respond = !dm_tcm;                 // a TCM store is complete on the grant
            if (dm_addr[31:2] == tohost_addr[31:2] && !done) begin
              tohost_val <= merge(ram_word(dm_addr), dm_wdata, dm_be);
              if (merge(ram_word(dm_addr), dm_wdata, dm_be) != 0) done <= 1'b1;
            end
          end else begin
            rd = {1'b0, ram_word(dm_addr)};
          end
        end else if (!dm_we) begin
          rd = io_read(dm_addr);
        end else if (in_clint(dm_addr)) begin
          case (dm_addr[15:2])
            14'h0000: if (dm_be[0]) msip <= dm_wdata[0];
            14'h1000: mtimecmp[31:0]  <= merge(mtimecmp[31:0],  dm_wdata, dm_be);
            14'h1001: mtimecmp[63:32] <= merge(mtimecmp[63:32], dm_wdata, dm_be);
            14'h2FFE: mt[31:0]  = merge(mtime_q[31:0],  dm_wdata, dm_be);
            14'h2FFF: mt[63:32] = merge(mtime_q[63:32], dm_wdata, dm_be);
            default: ;
          endcase
        end else if (in_dev(dm_addr)) begin
          case (dm_addr[7:2])
            6'h00: if (dm_be[0]) lvl = dm_wdata[2:0];
            6'h01: if (dm_be[0]) irq_arm <= dm_wdata[2:0];
            6'h02: irq_delay     <= merge(irq_delay, dm_wdata, dm_be);
            6'h03: irq_clr_delay <= merge(irq_clr_delay, dm_wdata, dm_be);
            6'h04: mt[31:0]  = merge(mtime_q[31:0],  dm_wdata, dm_be);
            6'h05: mt[63:32] = merge(mtime_q[63:32], dm_wdata, dm_be);
            6'h06: mtimecmp[31:0]  <= merge(mtimecmp[31:0],  dm_wdata, dm_be);
            6'h07: mtimecmp[63:32] <= merge(mtimecmp[63:32], dm_wdata, dm_be);
            6'h08: if (dm_be[0]) begin
                     if (dm_wdata[7:0] == 8'h0A) begin
                       $display("[console] %s", console_line);
                       console_line = "";
                     end else begin
                       console_line = {console_line, string'(dm_wdata[7:0])};
                     end
                   end
            6'h0C, 6'h0D, 6'h0E, 6'h0F:
                   scratch[dm_addr[3:2]] <= merge(scratch[dm_addr[3:2]], dm_wdata, dm_be);
            default: ;
          endcase
        end else begin
          rd = {1'b1, 32'h0};                  // write to nothing: bus error
        end
        if (respond) begin
          dmq_data[dmq_wp] = rd[31:0];
          dmq_err[dmq_wp]  = rd[32];
          if (slow) begin
            rng_dm = xorshift(rng_dm);
            dmq_dly[dmq_wp] = int'(rng_dm[9:8]);
          end else begin
            dmq_dly[dmq_wp] = (dm_tcm && !dm_we) ? 1 : 0;   // P3: TCM read data two cycles out
          end
          dmq_wp = (dmq_wp + 1) % DMQ;
          cnt++;
        end
        if (slow) begin
          rng_dm = xorshift(rng_dm);
          dm_gnt_wait <= rng_dm[17:16];
        end
      end else if (dm_req && dm_gnt_wait != 2'd0) begin
        dm_gnt_wait <= dm_gnt_wait - 2'd1;
      end
      // ---- respond
      if (cnt > 0 && dmq_dly[dmq_rp] == 0) begin
        dm_rvalid <= 1'b1;
        dm_rdata  <= dmq_data[dmq_rp];
        dm_err    <= dmq_err[dmq_rp];
        dmq_rp = (dmq_rp + 1) % DMQ;
        cnt--;
      end else begin
        dm_rvalid <= 1'b0;
        dm_rdata  <= POISON;
        dm_err    <= 1'b0;
        if (cnt > 0) dmq_dly[dmq_rp] = dmq_dly[dmq_rp] - 1;
      end
      dmq_cnt   <= cnt;
      irq_level <= lvl;
      mtime_q   <= mt;
    end
  end

  // ---------------------------------------------------------------- protocol checks (core_if.md)
  logic        p_if_wait, p_dm_wait, p_dm_we;
  logic [31:0] p_if_addr, p_dm_addr, p_dm_wdata;
  logic  [3:0] p_dm_be;
  int unsigned n_proto = 0;

  task automatic proto_fail(input string msg);
    if (n_proto < 10) $display("FAIL %s cycle=%0d protocol: %s", tname, cycle, msg);
    n_proto++;
  endtask

  always @(posedge clk) begin
    if (rst) begin
      p_if_wait <= 1'b0;
      p_dm_wait <= 1'b0;
    end else if (proto_check) begin
      p_if_wait  <= if_req && !if_gnt;
      p_if_addr  <= if_addr;
      p_dm_wait  <= dm_req && !dm_gnt;
      p_dm_addr  <= dm_addr;
      p_dm_we    <= dm_we;
      p_dm_be    <= dm_be;
      p_dm_wdata <= dm_wdata;
      if (if_req && if_addr[1:0] != 2'b00)
        proto_fail($sformatf("if_addr 0x%08x is not word aligned", if_addr));
      if (p_if_wait && (!if_req || if_addr != p_if_addr))
        proto_fail($sformatf("if_req / if_addr changed while waiting for if_gnt (0x%08x -> req=%0d 0x%08x)",
                             p_if_addr, if_req, if_addr));
      if (p_dm_wait && (!dm_req || dm_addr != p_dm_addr || dm_we != p_dm_we || dm_be != p_dm_be ||
                        (dm_we && dm_wdata != p_dm_wdata)))
        proto_fail($sformatf("dm request changed while waiting for dm_gnt (addr 0x%08x -> req=%0d 0x%08x)",
                             p_dm_addr, dm_req, dm_addr));
      if (dm_req && dm_be == 4'b0000)
        proto_fail($sformatf("dm_req with dm_be = 0 at 0x%08x", dm_addr));
    end
  end

  // ---------------------------------------------------------------- optional RVFI trace
`ifdef RVFI
  integer trace_fd = 0;
  always @(posedge clk) begin
    if (!rst && trace_fd != 0 && dut.rvfi_valid)
      $fdisplay(trace_fd, "%0d pc=%08x insn=%08x mode=%0d%s%s x%0d=%08x mem=%08x r=%b w=%b rdata=%08x wdata=%08x",
                dut.rvfi_order, dut.rvfi_pc_rdata, dut.rvfi_insn, dut.rvfi_mode,
                dut.rvfi_trap ? " TRAP" : "", dut.rvfi_intr ? " INTR" : "",
                dut.rvfi_rd_addr, dut.rvfi_rd_wdata, dut.rvfi_mem_addr, dut.rvfi_mem_rmask,
                dut.rvfi_mem_wmask, dut.rvfi_mem_rdata, dut.rvfi_mem_wdata);
  end
`endif

  // ---------------------------------------------------------------- run control
  task automatic dump_signature();
    integer fd;
    if (!have_sig) return;
    fd = $fopen(sigfile, "w");
    if (fd == 0) begin
      $display("FAIL %s cannot write signature file %s", tname, sigfile);
      n_fail++;
      return;
    end
    for (logic [31:0] a = sig_begin; a < sig_end; a += 4)
      $fdisplay(fd, "%08x", ram_word(a));
    $fclose(fd);
  endtask

  logic [31:0] last_if_addr = '0;
  always @(posedge clk) if (if_req && if_gnt) last_if_addr <= if_addr;

  initial begin
    if (!$value$plusargs("hex=%s", hexfile)) begin
      $display("FAIL no +hex=<file>");
      $finish;
    end
    if (!$value$plusargs("name=%s", tname)) tname = hexfile;
    void'($value$plusargs("tohost=%h", tohost_addr));
    void'($value$plusargs("max_cycles=%d", max_cycles));
    if ($value$plusargs("slow=%d", slow_seed)) slow = 1;
    if ($test$plusargs("slow_keep_tcm")) keep_tcm = 1;
    if ($test$plusargs("dr_hold")) dr_hold = 1;
    if ($test$plusargs("no_proto_check")) proto_check = 0;
    if ($value$plusargs("sig=%s", sigfile)) begin
      have_sig = 1;
      if (!$value$plusargs("sig_begin=%h", sig_begin) || !$value$plusargs("sig_end=%h", sig_end) ||
          !in_ram(sig_begin) || !in_ram(sig_end - 1) || sig_end < sig_begin) begin
        $display("FAIL %s bad +sig_begin / +sig_end", tname);
        $finish;
      end
    end
    tcm_en = !slow || keep_tcm;
    rng_if = xorshift(32'h9E37_79B9 ^ (slow_seed * 32'd2654435761) ^ 32'h1);
    rng_dm = xorshift(32'h7F4A_7C15 ^ (slow_seed * 32'd40503) ^ 32'h2);
    for (int unsigned i = 0; i < MEM_WORDS; i++) mem[i] = 32'h0;
    $readmemh(hexfile, mem);
`ifdef RVFI
    if ($value$plusargs("trace=%s", tracefile)) trace_fd = $fopen(tracefile, "w");
`endif
    repeat (5) @(posedge clk);
    #1 rst = 1'b0;

    while (!done && cycle < max_cycles && n_proto == 0) @(posedge clk);
    @(negedge clk);
    if (n_proto != 0) begin
      n_fail++;
    end else if (!done) begin
      $display("FAIL %s cycle=%0d timeout (max_cycles) last fetch address 0x%08x priv=%0d wfi=%0d",
               tname, cycle, last_if_addr, priv, core_wfi);
      n_fail++;
    end else if (tohost_val != 32'h1) begin
      $display("FAIL %s cycle=%0d tohost=0x%08x (failing check %0d)", tname, cycle, tohost_val, tohost_val >> 1);
      n_fail++;
    end
    if (console_line.len() != 0) $display("[console] %s", console_line);
    dump_signature();
    if (n_fail == 0)
      $display("PASS %s cycles=%0d%s", tname, cycle, slow ? (keep_tcm ? " slow(keep_tcm)" : " slow") : "");
`ifdef RVFI
    if (trace_fd != 0) $fclose(trace_fd);
`endif
    $finish;
  end
endmodule
