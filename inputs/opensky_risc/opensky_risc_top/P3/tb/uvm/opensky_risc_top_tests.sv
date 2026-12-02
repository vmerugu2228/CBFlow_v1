// opensky_risc_top_tests — tests of the opensky_risc_top vPlan (user-owned). The DUT is
// the whole subsystem, so a test is firmware run on it (osr_soc_env.svh): the sr_core
// arch suites (riscv-arch-test, signatures against Spike) and directed tests relinked
// for the SoC map, C programs for the bus, peripherals and interrupts, and testbench
// sequences for the Wishbone loader and the JTAG debug port. Program images: the SoC
// builder tb/sw/soc/build_soc.py (OSR_SW_DIR).

`include "osr_soc_env.svh"

// runs a list of program images (whole suites or single programs)
class osr_prog_test extends osr_soc_test;
    `uvm_component_utils(osr_prog_test)
    string suites[$];                     // every program of these suites
    string ids[$];                        // and these "suite/name" programs
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    task test_body();
        string run[$];
        foreach (suites[i]) suite_progs(suites[i], run);
        foreach (ids[i]) run.push_back(ids[i]);
        run_progs(run);
    endtask
endclass

// ── F1 RV32I base ───────────────────────────────────────────────────────────
class arch_rv32i extends osr_prog_test;
    `uvm_component_utils(arch_rv32i)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"I", "hints"}; endfunction
endclass
class dir_hazards extends osr_prog_test;
    `uvm_component_utils(dir_hazards)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_hazards"}; endfunction
endclass

// ── F2 M extension ──────────────────────────────────────────────────────────
class arch_rv32m extends osr_prog_test;
    `uvm_component_utils(arch_rv32m)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"M"}; endfunction
endclass
class dir_muldiv extends osr_prog_test;
    `uvm_component_utils(dir_muldiv)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_muldiv"}; endfunction
endclass

// ── F3 A extension ──────────────────────────────────────────────────────────
class arch_rv32a extends osr_prog_test;
    `uvm_component_utils(arch_rv32a)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"A"}; endfunction
endclass
class dir_atomics extends osr_prog_test;
    `uvm_component_utils(dir_atomics)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_atomics"}; endfunction
endclass

// ── F4 C extension ──────────────────────────────────────────────────────────
class arch_rv32c extends osr_prog_test;
    `uvm_component_utils(arch_rv32c)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"C"}; endfunction
endclass
class dir_rvc_align extends osr_prog_test;
    `uvm_component_utils(dir_rvc_align)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_rvc_align"}; endfunction
endclass

// ── F5 CSRs and traps ───────────────────────────────────────────────────────
// (the riscv-arch-test release has no Zicsr suite: the directed CSR test covers it)
class arch_zicsr extends osr_prog_test;
    `uvm_component_utils(arch_zicsr)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_csr"}; endfunction
endclass
class arch_privilege extends osr_prog_test;
    `uvm_component_utils(arch_privilege)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"privilege"}; endfunction
endclass
class dir_traps extends osr_prog_test;
    `uvm_component_utils(dir_traps)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_traps"}; endfunction
endclass

// ── F6 PMP / F7 counters ────────────────────────────────────────────────────
class arch_pmp extends osr_prog_test;
    `uvm_component_utils(arch_pmp)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"pmp"}; endfunction
endclass
class dir_pmp extends osr_prog_test;
    `uvm_component_utils(dir_pmp)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_pmp"}; endfunction
endclass
class dir_counters extends osr_prog_test;
    `uvm_component_utils(dir_counters)
    function new(string name, uvm_component parent); super.new(name, parent);
        ids = '{"directed/dir_counters", "directed/dir_hpm"}; endfunction
endclass

// ── F8 memory map and bus ───────────────────────────────────────────────────
class dir_memmap extends osr_prog_test;
    `uvm_component_utils(dir_memmap)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_memmap"}; endfunction
    task test_body();
        for (int i = 0; i < 4; i++)                  // the pattern the program reads through XIP
            {flash[32'h1003 + 4*i], flash[32'h1002 + 4*i], flash[32'h1001 + 4*i], flash[32'h1000 + 4*i]} = 32'hC0DE0000 + i;
        super.test_body();
    endtask
endclass
// boot from the ITCM (loaded through Wishbone) and from the QSPI flash: the system tests
class sys_boot extends osr_prog_test;
    `uvm_component_utils(sys_boot)
    function new(string name, uvm_component parent); super.new(name, parent);
        ids = '{"c/sys_basic", "c/sys_xip"}; endfunction
endclass

// ── F9 interrupts ───────────────────────────────────────────────────────────
class dir_clint extends osr_prog_test;
    `uvm_component_utils(dir_clint)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_irq_clint"}; endfunction
endclass

class dir_plic extends osr_prog_test;
    `uvm_component_utils(dir_plic)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_plic"}; endfunction
    task on_request(bit [5:0] code);                // 0x02 raise / 0x03 lower the external interrupt
        if (code == 6'h02) vif.ext_irq = 1;
        if (code == 6'h03) vif.ext_irq = 0;
    endtask
    task test_body(); request_watch(); super.test_body(); endtask
endclass
class dir_irq_latency extends osr_prog_test;
    `uvm_component_utils(dir_irq_latency)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_irq_latency"}; endfunction
endclass

// ── F11 QSPI XIP ────────────────────────────────────────────────────────────
class dir_qspi_xip extends osr_prog_test;
    `uvm_component_utils(dir_qspi_xip)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_qspi_xip"}; endfunction
    task test_body();
        for (int i = 0; i < 256; i++)
            {flash[32'h2003 + 4*i], flash[32'h2002 + 4*i], flash[32'h2001 + 4*i], flash[32'h2000 + 4*i]} = 32'hF1A50000 + i;
        super.test_body();
    endtask
endclass

// ── F12-F17 peripherals ─────────────────────────────────────────────────────
class per_uart extends osr_prog_test;
    `uvm_component_utils(per_uart)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_uart"}; endfunction
    task on_request(bit [5:0] code);
        if (code == 6'h01) uart_send_raw(8'h55, 0, 0, 0);          // 0 stop bit: framing error
        if (code == 6'h04) uart_send_raw(8'hA5, 1, 1, 1);          // 0xA5 has even weight: parity 0 is right
    endtask
    task test_body();
        uart_bit_cycles = 32;                       // the program runs at divisor 2
        request_watch();
        super.test_body();
        if (!(uart_lines.size() >= 2 && uart_lines[0] == "per_uart: divisor 2"))
            `uvm_error("UART", $sformatf("lines received: %p", uart_lines))
    endtask
endclass
class per_spi extends osr_prog_test;
    `uvm_component_utils(per_spi)
    int unsigned cs_n[4];
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_spi"}; endfunction
    task test_body();
        fork
            forever begin
                logic [3:0] p = vif.spi_csn;
                @(vif.spi_csn);
                for (int i = 0; i < 4; i++) if (p[i] && !vif.spi_csn[i]) cs_n[i]++;
            end
        join_none
        super.test_body();
        // expected assertions per chip select (per_spi.c: 26 frames on cs 0, one held
        // assertion + one frame on cs 2, one frame each on cs 1 / 3)
        if (cs_n[0] != 26 || cs_n[1] != 1 || cs_n[2] != 2 || cs_n[3] != 1)
            `uvm_error("SPI", $sformatf("chip-select assertions %0d %0d %0d %0d, expected 26 1 2 1",
                       cs_n[0], cs_n[1], cs_n[2], cs_n[3]))
    endtask
endclass
class per_i2c extends osr_prog_test;
    `uvm_component_utils(per_i2c)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_i2c"}; endfunction
    task test_body();
        i2c_stretch = 40;                           // SCL held low at every ACK
        super.test_body();
        if (i2c_mem[8'h10] != 8'h11 || i2c_mem[8'h11] != 8'h22 || i2c_mem[8'h12] != 8'h33 || i2c_mem[8'h20] != 8'h5A)
            `uvm_error("I2C", $sformatf("slave memory 0x10.. %02h %02h %02h, 0x20 %02h", i2c_mem[8'h10],
                       i2c_mem[8'h11], i2c_mem[8'h12], i2c_mem[8'h20]))
    endtask
endclass
class per_gpio extends osr_prog_test;
    `uvm_component_utils(per_gpio)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_gpio"}; endfunction
endclass
class per_timer extends osr_prog_test;
    `uvm_component_utils(per_timer)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_timer"}; endfunction
endclass
class per_wdt extends osr_prog_test;
    `uvm_component_utils(per_wdt)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_wdt"}; endfunction
endclass

// ── F18 Wishbone loader ─────────────────────────────────────────────────────
class dir_wb_loader extends osr_soc_test;
    `uvm_component_utils(dir_wb_loader)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    task test_body();
        bit [31:0] st, d, pat[$], rb[$];
        bit ok;
        // hold: STATUS.core_reset; the whole ITCM written and read back
        core_hold();
        wb_read(WB_STATUS, st);
        if (st[3:0] != 4'b0001) `uvm_error("WB", $sformatf("STATUS while held %08h, expected 1", st))
        for (int i = 0; i < 2048; i++) pat.push_back({i[15:0], ~i[15:0]} ^ 32'h5A5A_0000);
        itcm_write(0, pat);
        itcm_read(0, 2048, rb);
        foreach (pat[i]) if (rb[i] !== pat[i]) begin
            `uvm_error("WB", $sformatf("ITCM word %0d: %08h, wrote %08h", i, rb[i], pat[i])) break; end
        // the address register: read back, auto-increment wraps at the end of the ITCM
        wb_write(WB_ITCM_ADDR, 32'h1FFC); wb_read(WB_ITCM_ADDR, d);
        if (d != 32'h1FFC) `uvm_error("WB", $sformatf("ITCM_ADDR reads %08h", d))
        wb_read(WB_ITCM_DATA, d); wb_read(WB_ITCM_DATA, d);
        if (d !== pat[0]) `uvm_error("WB", $sformatf("auto-increment past the end: %08h, expected word 0 %08h", d, pat[0]))
        // ITCM_DATA while the core runs: no effect
        start_prog("c/dbg_target");
        repeat (2000) @(posedge vif.clk);
        wb_read(WB_STATUS, st);
        if (st[0]) `uvm_error("WB", $sformatf("STATUS.core_reset while running: %08h", st))
        wb_write(WB_ITCM_ADDR, 32'h1F00); wb_write(WB_ITCM_DATA, 32'hDEAD_BEEF);
        core_hold();
        rb.delete(); itcm_read(32'h1F00 / 4, 1, rb);
        if (rb[0] == 32'hDEAD_BEEF) `uvm_error("WB", "ITCM_DATA write took effect while the core ran")
        // STATUS.halted: the debug module halts the core
        start_prog("c/dbg_target");
        repeat (2000) @(posedge vif.clk);
        dm_activate(); dm_halt(ok);
        wb_read(WB_STATUS, st);
        if (!st[1]) `uvm_error("WB", $sformatf("STATUS.halted not set: %08h", st))
        dm_resume(ok);
        dmi_wr(7'h10, 32'h0000_0000);                // dmactive off
        // STATUS.wfi
        start_prog("c/wb_wfi");
        repeat (3000) @(posedge vif.clk);
        wb_read(WB_STATUS, st);
        if (!st[3]) `uvm_error("WB", $sformatf("STATUS.wfi not set: %08h", st))
        // STATUS.wdt: a watchdog reset
        start_prog("c/wb_wdt");
        repeat (3000) @(posedge vif.clk);
        wb_read(WB_STATUS, st);
        if (!st[2]) `uvm_error("WB", $sformatf("STATUS.wdt not set: %08h", st))
        // unmapped loader offsets read 0
        wb_read(32'h3000_0010, d);
        if (d != 0) `uvm_error("WB", $sformatf("offset 0x10 reads %08h", d))
        core_hold();
    endtask
endclass

// ── F10 debug ───────────────────────────────────────────────────────────────
class osr_dbg_test extends osr_soc_test;
    `uvm_component_utils(osr_dbg_test)
    bit [31:0] a_func, a_counter, a_store;
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    // start the target program, activate the debug module, read the published addresses
    task dbg_start();
        bit [31:0] rdy;
        bit [2:0] e;
        start_prog("c/dbg_target");
        repeat (3000) @(posedge vif.clk);
        dm_activate();
        sba_rd(32'h2000_100C, rdy, e);
        if (rdy != 32'h600D_CAFE) `uvm_error("DBG", $sformatf("target not ready: %08h (sberror %0d)", rdy, e))
        sba_rd(32'h2000_1000, a_func, e); sba_rd(32'h2000_1004, a_counter, e); sba_rd(32'h2000_1008, a_store, e);
    endtask
    function void chk(bit c, string what);
        if (!c) `uvm_error("DBG", what)
    endfunction
endclass

class dir_debug_halt extends osr_dbg_test;
    `uvm_component_utils(dir_debug_halt)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    task test_body();
        bit [40:0] o;
        bit [31:0] d, pc0, pc1, c0, c1;
        bit [2:0] e;
        bit ok;
        dbg_start();
        // TAP: IDCODE, DTMCS
        shift_ir(5'h01); shift_dr(32, 41'd0, o);
        chk(o[31:0] == 32'h1000_0001, $sformatf("IDCODE %08h", o[31:0]));
        shift_ir(5'h10); shift_dr(32, 41'd0, o);
        chk(o[3:0] == 1 && o[9:4] == 7, $sformatf("DTMCS %08h", o[31:0]));
        dm_select();
        // halt: cause haltreq (3), dpc in the ITCM; the program does not advance while halted
        dm_halt(ok);
        dm_reg_rd(16'h07B0, d, e); chk(e == 0 && d[8:6] == 3 && d[31:28] == 4, $sformatf("dcsr %08h", d));
        dm_reg_rd(16'h07B1, pc0, e); chk(pc0 >= 32'h1000_0000 && pc0 < 32'h1000_2000, $sformatf("dpc %08h", pc0));
        sba_rd(a_counter, c0, e); repeat (500) @(posedge vif.clk); sba_rd(a_counter, c1, e);
        chk(c0 == c1, "counter moves while halted");
        // single step: dcsr.step, resume -> halts again after one instruction (cause 4)
        dm_reg_wr(16'h07B0, d | 32'h4, e);
        dmi_wr(7'h10, 32'h4000_0001);
        begin int n = 0; do begin dmi_rd(7'h11, d); n++; end while (!d[9] && n < 50); end
        dmi_wr(7'h10, 32'h0000_0001);
        chk(d[9], "not halted after a step");
        dm_reg_rd(16'h07B0, d, e); chk(d[8:6] == 4, $sformatf("dcsr after step %08h", d));
        dm_reg_rd(16'h07B1, pc1, e); chk(pc1 != pc0 && pc1 - pc0 <= 4 || pc1 < pc0, $sformatf("dpc %08h -> %08h", pc0, pc1));
        dm_reg_wr(16'h07B0, d & ~32'h4, e);
        // resume: the program runs again
        dm_resume(ok);
        sba_rd(a_counter, c0, e); repeat (500) @(posedge vif.clk); sba_rd(a_counter, c1, e);
        chk(c1 != c0, "counter does not move after resume");
        // reset-halt: ndmreset with setresethaltreq -> halted at the boot ROM, havereset
        dmi_wr(7'h10, 32'h0000_000B);                // setresethaltreq + ndmreset + dmactive
        dmi_wr(7'h10, 32'h0000_0001);
        begin int n = 0; do begin dmi_rd(7'h11, d); n++; end while (!d[9] && n < 50); end
        chk(d[9] && d[19:18] == 2'b11, $sformatf("after reset-halt dmstatus %08h", d));
        dm_reg_rd(16'h07B1, d, e); chk(d == 32'h0001_0000, $sformatf("dpc after reset-halt %08h", d));
        dmi_wr(7'h10, 32'h1000_0005);                // ackhavereset + clrresethaltreq
        dmi_rd(7'h11, d); chk(d[19:18] == 0, $sformatf("havereset not acknowledged %08h", d));
        dm_resume(ok);                               // boot ROM -> ITCM program again
        repeat (3000) @(posedge vif.clk);
        sba_rd(a_counter, c0, e); repeat (500) @(posedge vif.clk); sba_rd(a_counter, c1, e);
        chk(c1 != c0, "program not running after reset-halt + resume");
        // dbg_disable: every instruction is BYPASS (uarch 8): IDCODE unreadable, the data
        // register is the 1-bit bypass (a pattern comes back one bit late), then works again
        vif.dbg_disable = 1;
        shift_ir(5'h01); shift_dr(32, 41'd0, o);
        chk(o[31:0] == 0, $sformatf("IDCODE readable with dbg_disable: %08h", o[31:0]));
        shift_dr(33, {8'd0, 33'h0_A5C3_9617}, o);
        chk(o[32:1] == 32'hA5C3_9617, $sformatf("bypass with dbg_disable: %09h", o[32:0]));
        vif.dbg_disable = 0;
        tap_reset(); shift_ir(5'h01); shift_dr(32, 41'd0, o);
        chk(o[31:0] == 32'h1000_0001, $sformatf("IDCODE after dbg_disable %08h", o[31:0]));
        core_hold();
    endtask
endclass

class dir_debug_abstract extends osr_dbg_test;
    `uvm_component_utils(dir_debug_abstract)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    task test_body();
        bit [31:0] d, save[32];
        bit [2:0] e;
        bit ok;
        dbg_start();
        dm_halt(ok);
        // every GPR: save, write a pattern, read back, restore
        for (int r = 1; r < 32; r++) begin
            dm_reg_rd(16'h1000 + r, save[r], e);
            dm_reg_wr(16'h1000 + r, 32'hA000_0000 + r * 32'h0101, e);
            dm_reg_rd(16'h1000 + r, d, e);
            chk(e == 0 && d == 32'hA000_0000 + r * 32'h0101, $sformatf("x%0d reads %08h (cmderr %0d)", r, d, e));
        end
        dm_reg_rd(16'h1000, d, e); chk(d == 0, "x0 not 0");
        // CSRs
        dm_reg_rd(16'h0301, d, e); chk(d == 32'h4010_1105, $sformatf("misa %08h", d));
        dm_reg_rd(16'h0F14, d, e); chk(d == 0, $sformatf("mhartid %08h", d));
        dm_reg_wr(16'h0340, 32'h1234_5678, e); dm_reg_rd(16'h0340, d, e);
        chk(d == 32'h1234_5678, $sformatf("mscratch %08h", d));
        dm_reg_rd(16'h07B1, d, e); dm_reg_wr(16'h07B1, d, e);
        // program buffer: x5 = 10; addi x5, x5, 1 twice (+ implicit ebreak) -> 12
        dm_reg_wr(16'h1005, 32'd10, e);
        dmi_wr(7'h20, 32'h0012_8293); dmi_wr(7'h21, 32'h0012_8293);
        dm_cmd((32'd2 << 20) | (32'd1 << 18), e); chk(e == 0, $sformatf("progbuf cmderr %0d", e));
        dm_reg_rd(16'h1005, d, e); chk(d == 12, $sformatf("x5 after progbuf %0d", d));
        // transfer + postexec in one command: write x6 = 7 then run progbuf (addi x6, x6, 1; nop)
        dmi_wr(7'h20, 32'h0013_0313); dmi_wr(7'h21, 32'h0000_0013);
        dmi_wr(7'h04, 32'd7);
        dm_cmd((32'd2 << 20) | (32'd1 << 18) | (32'd1 << 17) | (32'd1 << 16) | 16'h1006, e);
        dm_reg_rd(16'h1006, d, e); chk(d == 8, $sformatf("x6 after transfer + postexec %0d", d));
        // an exception in the program buffer: cmderr 3
        dm_reg_wr(16'h1007, 32'hA000_0000, e);
        dmi_wr(7'h20, 32'h0003_a383);                 // lw x7, 0(x7): unmapped
        dm_cmd((32'd2 << 20) | (32'd1 << 18), e); chk(e == 3, $sformatf("progbuf exception: cmderr %0d", e));
        // unsupported: 64-bit access, unknown command type, a CSR that does not exist
        dm_cmd((32'd3 << 20) | (32'd1 << 17) | 16'h1005, e); chk(e == 2, $sformatf("aarsize 3: cmderr %0d", e));
        dm_cmd(32'h0100_0000, e); chk(e == 2, $sformatf("quick access: cmderr %0d", e));
        // restore the GPRs, resume; an abstract command while running: cmderr 4
        for (int r = 1; r < 32; r++) dm_reg_wr(16'h1000 + r, save[r], e);
        dm_resume(ok);
        dm_cmd((32'd2 << 20) | (32'd1 << 17) | 16'h1005, e); chk(e == 4, $sformatf("command while running: cmderr %0d", e));
        core_hold();
    endtask
endclass

class dir_debug_sba extends osr_dbg_test;
    `uvm_component_utils(dir_debug_sba)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    task test_body();
        bit [31:0] d, cs, iw[$];
        bit [2:0] e;
        dbg_start();
        // capabilities: version 1, 32-bit addresses, 32-bit accesses only
        dmi_rd(7'h38, cs);
        chk(cs[31:29] == 1 && cs[11:5] == 32 && cs[4:0] == 5'b00100, $sformatf("sbcs %08h", cs));
        // DTCM write / read while the hart runs; ITCM word 0 = the program's first word
        sba_wr(32'h2000_1100, 32'hCAFE_F00D, e); sba_rd(32'h2000_1100, d, e);
        chk(e == 0 && d == 32'hCAFE_F00D, $sformatf("DTCM %08h (sberror %0d)", d, e));
        void'(read_hex({sw_dir, "/c/dbg_target/itcm.hex"}, iw));
        sba_rd(32'h1000_0000, d, e); chk(d == iw[0], $sformatf("ITCM word 0 %08h, image %08h", d, iw[0]));
        // auto-increment: 8 writes, then 8 reads with read-on-address + read-on-data
        dmi_wr(7'h38, (32'd2 << 17) | (32'd1 << 16));
        dmi_wr(7'h39, 32'h2000_1200);
        for (int i = 0; i < 8; i++) begin dmi_wr(7'h3C, 32'h1111_0000 + i); sba_wait(e); end
        dmi_wr(7'h38, (32'd1 << 20) | (32'd2 << 17) | (32'd1 << 16) | (32'd1 << 15));
        dmi_wr(7'h39, 32'h2000_1200); sba_wait(e);
        for (int i = 0; i < 8; i++) begin
            dmi_rd(7'h3C, d); sba_wait(e);
            chk(d == 32'h1111_0000 + i, $sformatf("auto-increment word %0d: %08h", i, d));
        end
        sba_rd(32'h2000_1220, d, e);                 // sbaddress moved past the block
        // a peripheral register (GPIO pull-ups) through the system bus
        sba_wr(32'h4000_300C, 32'h0000_0003, e); sba_rd(32'h4000_300C, d, e);
        chk(d == 3, $sformatf("GPIO PU via SBA %08h", d));
        sba_wr(32'h4000_300C, 0, e);
        // errors: bus error (unmapped, ROM write), misaligned, unsupported size
        sba_rd(32'h3000_0000, d, e); chk(e == 2, $sformatf("unmapped: sberror %0d", e));
        sba_wr(32'h0001_0000, 0, e); chk(e == 2, $sformatf("ROM write: sberror %0d", e));
        sba_rd(32'h2000_1102, d, e); chk(e == 3, $sformatf("misaligned: sberror %0d", e));
        dmi_wr(7'h38, (32'd0 << 17) | (32'd1 << 20)); dmi_wr(7'h39, 32'h2000_1100); sba_wait(e);
        chk(e == 4, $sformatf("8-bit access: sberror %0d", e));
        core_hold();
    endtask
endclass

class dir_debug_trigger extends osr_dbg_test;
    `uvm_component_utils(dir_debug_trigger)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    // halts expected after a resume; returns dpc
    task wait_halt(string what, output bit [31:0] dpc, output bit [31:0] dcsr);
        bit [31:0] d;
        bit [2:0] e;
        int n = 0;
        do begin dmi_rd(7'h11, d); n++; end while (!d[9] && n < 200);
        chk(d[9], {what, ": no halt"});
        dm_reg_rd(16'h07B1, dpc, e); dm_reg_rd(16'h07B0, dcsr, e);
    endtask
    task test_body();
        bit [31:0] d, dpc, dcsr;
        bit [2:0] e;
        bit ok;
        bit [31:0] MC = (32'd2 << 28) | (32'd1 << 27) | (32'd1 << 12) | (32'd1 << 6);  // mcontrol, dmode, action debug, M
        dbg_start();
        dm_halt(ok);
        // two triggers exist; tselect 2 is refused
        dm_reg_wr(16'h07A0, 1, e); dm_reg_rd(16'h07A0, d, e); chk(d == 1, $sformatf("tselect 1 reads %0d", d));
        dm_reg_wr(16'h07A0, 2, e); dm_reg_rd(16'h07A0, d, e); chk(d != 2, "tselect 2 accepted");
        // execute trigger on dbg_func (trigger 0)
        dm_reg_wr(16'h07A0, 0, e);
        dm_reg_wr(16'h07A2, a_func, e);
        dm_reg_wr(16'h07A1, MC | 32'h4, e);
        dm_reg_rd(16'h07A1, d, e); chk(d[2] && d[27], $sformatf("tdata1 %08h", d));
        dmi_wr(7'h10, 32'h4000_0001); dmi_wr(7'h10, 32'h0000_0001);
        wait_halt("execute trigger", dpc, dcsr);
        chk(dpc == a_func && dcsr[8:6] == 2, $sformatf("execute trigger: dpc %08h (dbg_func %08h) cause %0d", dpc, a_func, dcsr[8:6]));
        dm_reg_wr(16'h07A1, 0, e);
        // store trigger on store_tgt (trigger 1)
        dm_reg_wr(16'h07A0, 1, e);
        dm_reg_wr(16'h07A2, a_store, e);
        dm_reg_wr(16'h07A1, MC | 32'h2, e);
        dmi_wr(7'h10, 32'h4000_0001); dmi_wr(7'h10, 32'h0000_0001);
        wait_halt("store trigger", dpc, dcsr);
        chk(dcsr[8:6] == 2 && dpc >= 32'h1000_0000 && dpc < 32'h1000_2000, $sformatf("store trigger: dpc %08h cause %0d", dpc, dcsr[8:6]));
        dm_reg_wr(16'h07A1, 0, e);
        // load trigger on counter (trigger 0)
        dm_reg_wr(16'h07A0, 0, e);
        dm_reg_wr(16'h07A2, a_counter, e);
        dm_reg_wr(16'h07A1, MC | 32'h1, e);
        dmi_wr(7'h10, 32'h4000_0001); dmi_wr(7'h10, 32'h0000_0001);
        wait_halt("load trigger", dpc, dcsr);
        chk(dcsr[8:6] == 2, $sformatf("load trigger: cause %0d", dcsr[8:6]));
        dm_reg_wr(16'h07A1, 0, e);
        // ebreak with dcsr.ebreakm: enters debug mode (cause 1)
        dm_reg_wr(16'h07B0, dcsr | (32'd1 << 15), e);
        sba_wr(32'h2000_1010, 32'hEB, e);
        dmi_wr(7'h10, 32'h4000_0001); dmi_wr(7'h10, 32'h0000_0001);
        wait_halt("ebreak", dpc, dcsr);
        chk(dcsr[8:6] == 1, $sformatf("ebreak: cause %0d", dcsr[8:6]));
        sba_wr(32'h2000_1010, 0, e);
        dm_reg_wr(16'h07B0, dcsr & ~(32'd1 << 15), e);
        dm_reg_wr(16'h07B1, dpc + 4, e);             // past the 4-byte ebreak
        // no triggers left: the program runs
        dm_resume(ok);
        core_hold();
    endtask
endclass

// ── F19 optional extensions: the default build (both off) ─────────────────────
class arch_zba_zbb extends osr_prog_test;
    `uvm_component_utils(arch_zba_zbb)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/arch_zba_zbb"}; endfunction
endclass
class dir_smepmp extends osr_prog_test;
    `uvm_component_utils(dir_smepmp)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_smepmp"}; endfunction
endclass

// sanity (TB_SETUP): the CSR directed test through the Wishbone loader
class opensky_risc_top_sanity_test extends osr_prog_test;
    `uvm_component_utils(opensky_risc_top_sanity_test)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_csr"}; endfunction
endclass
