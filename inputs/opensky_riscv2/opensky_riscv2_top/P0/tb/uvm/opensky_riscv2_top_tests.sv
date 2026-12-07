// opensky_riscv2_top_tests — tests of the opensky_riscv2_top vPlan (user-owned; spec features
// F1-F21, test names as in the spec). The DUT is the whole subsystem, so a test is firmware run
// on it (osr2_soc_env.svh): riscv-arch-test suites (signatures against Spike) and directed tests
// relinked for the SoC map, C programs for the bus, peripherals, interrupts, reset and clocks,
// and testbench sequences for the Wishbone loader and the JTAG debug port. Program images: the
// SoC builder tb/sw/soc/build_soc.py (OSR2_SW_DIR / +osr_sw=<dir>).
// Ported from opensky_risc P3 (opensky_risc_top_tests.sv): no A extension (F3 dropped).

`include "osr2_soc_env.svh"

// runs a list of program images (whole suites or single programs)
class osr2_prog_test extends osr2_soc_test;
    `uvm_component_utils(osr2_prog_test)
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
class arch_rv32i extends osr2_prog_test;
    `uvm_component_utils(arch_rv32i)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"I", "hints"}; endfunction
endclass
class dir_hazards extends osr2_prog_test;
    `uvm_component_utils(dir_hazards)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_hazards"}; endfunction
endclass

// ── F2 M extension ──────────────────────────────────────────────────────────
class arch_rv32m extends osr2_prog_test;
    `uvm_component_utils(arch_rv32m)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"M"}; endfunction
endclass
class dir_muldiv extends osr2_prog_test;
    `uvm_component_utils(dir_muldiv)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_muldiv"}; endfunction
endclass

// ── F4 C extension ──────────────────────────────────────────────────────────
class arch_rv32c extends osr2_prog_test;
    `uvm_component_utils(arch_rv32c)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"C"}; endfunction
endclass
class dir_rvc_align extends osr2_prog_test;
    `uvm_component_utils(dir_rvc_align)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_rvc_align"}; endfunction
endclass

// ── F5 CSRs and traps ───────────────────────────────────────────────────────
// (the riscv-arch-test release has no Zicsr suite: the directed CSR test covers it; Zifencei's
// only test, Fencei, does not fit the 8 KB ITCM: fence.i is exercised by crt0_xip / dir_traps)
class arch_zicsr extends osr2_prog_test;
    `uvm_component_utils(arch_zicsr)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_csr"}; endfunction
endclass
class arch_privilege extends osr2_prog_test;
    `uvm_component_utils(arch_privilege)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"privilege"}; endfunction
endclass
class dir_traps extends osr2_prog_test;
    `uvm_component_utils(dir_traps)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_traps", "directed/dir_ebreak"}; endfunction
endclass

// ── F6 PMP / F7 counters ────────────────────────────────────────────────────
class arch_pmp extends osr2_prog_test;
    `uvm_component_utils(arch_pmp)
    function new(string name, uvm_component parent); super.new(name, parent); suites = '{"pmp"}; endfunction
endclass
class dir_pmp extends osr2_prog_test;
    `uvm_component_utils(dir_pmp)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_pmp"}; endfunction
endclass
class dir_counters extends osr2_prog_test;
    `uvm_component_utils(dir_counters)
    function new(string name, uvm_component parent); super.new(name, parent);
        ids = '{"directed/dir_hpm", "directed/dir_counters"}; endfunction
endclass

// ── F8 memory map and bus ───────────────────────────────────────────────────
class dir_memmap extends osr2_prog_test;
    `uvm_component_utils(dir_memmap)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_memmap"}; endfunction
    task test_body();
        for (int i = 0; i < 4; i++)                  // the pattern the program reads through XIP
            {flash[32'h1003 + 4*i], flash[32'h1002 + 4*i], flash[32'h1001 + 4*i], flash[32'h1000 + 4*i]} = 32'hC0DE0000 + i;
        super.test_body();
    endtask
endclass
// boot from the ITCM (loaded through Wishbone) and from the QSPI flash: the system tests
class sys_boot extends osr2_prog_test;
    `uvm_component_utils(sys_boot)
    function new(string name, uvm_component parent); super.new(name, parent);
        ids = '{"c/sys_basic", "c/sys_xip"}; endfunction
    task test_body();
        super.test_body();
        if (uart_lines.size() < 2 || uart_lines[0] != "SR-E2 system test" ||
            uart_lines.find_first_index(s) with (s == "XIP boot").size() == 0 ||
            uart_lines.find_index(s) with (s == "RESULT PASS").size() != 2)
            `uvm_error("UART", $sformatf("lines received: %p", uart_lines))
    endtask
endclass

// ── F9 interrupts ───────────────────────────────────────────────────────────
class dir_clint extends osr2_prog_test;
    `uvm_component_utils(dir_clint)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_irq_clint"}; endfunction
endclass
class dir_plic extends osr2_prog_test;
    `uvm_component_utils(dir_plic)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_plic"}; endfunction
    task on_request(bit [5:0] code);                // 0x02 raise / 0x03 lower the external interrupt
        if (code == 6'h02) vif.ext_irq = 1;
        if (code == 6'h03) vif.ext_irq = 0;
    endtask
    task test_body(); request_watch(); super.test_body(); endtask
endclass
class dir_irq_latency extends osr2_prog_test;
    `uvm_component_utils(dir_irq_latency)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_irq_latency"}; endfunction
    task test_body();
        super.test_body();
        foreach (uart_lines[i]) if (uart_lines[i].substr(0, 11) == "irq latency ")
            `uvm_info("LATENCY", uart_lines[i], UVM_NONE)   // the value for the spec (F9)
    endtask
endclass

// ── F11 QSPI XIP ────────────────────────────────────────────────────────────
class dir_qspi_xip extends osr2_prog_test;
    `uvm_component_utils(dir_qspi_xip)
    int mark, n1 = -1, n2 = -1, n3 = -1;
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_qspi_xip"}; endfunction
    task on_request(bit [5:0] code);
        case (code)
            6'h05: mark = flash_frames.size();
            6'h06: begin n1 = flash_reads(mark); mark = flash_frames.size(); end
            6'h07: begin n2 = flash_reads(mark); mark = flash_frames.size(); end
            6'h0A: begin n3 = flash_reads(mark); mark = flash_frames.size(); end
            default: ;
        endcase
    endtask
    task test_body();
        for (int i = 0; i < 256; i++)
            {flash[32'h2003 + 4*i], flash[32'h2002 + 4*i], flash[32'h2001 + 4*i], flash[32'h2000 + 4*i]} = 32'hF1A50000 + i;
        for (int i = 0; i < 16; i++)
            {flash[32'h12003 + 4*i], flash[32'h12002 + 4*i], flash[32'h12001 + 4*i], flash[32'h12000 + 4*i]} = 32'hBEEF0000 + i;
        request_watch();
        super.test_body();
        // 256 bytes = 8 lines of 32 B (pool default) .. 16 lines of 16 B; then all hits; then 2 misses
        if (!(n1 >= 8 && n1 <= 16) || n2 != 0 || n3 != 2)
            `uvm_error("XIP", $sformatf("flash read frames: first pass %0d (8..16), second pass %0d (0), conflict %0d (2)", n1, n2, n3))
        begin
            int first_eb = -1;
            foreach (flash_frames[i]) begin
                if (!(flash_frames[i].cmd inside {8'h66, 8'h99, 8'hEB}))
                    `uvm_error("XIP", $sformatf("frame %0d: command %02h (only 66 / 99 / EB expected)", i, flash_frames[i].cmd))
                if (flash_frames[i].cmd == 8'hEB && first_eb < 0) first_eb = i;
                if (flash_frames[i].cmd == 8'hEB && i > first_eb && !flash_frames[i].cont)
                    `uvm_error("XIP", $sformatf("frame %0d: EB with a command phase after the first (continuous mode not used)", i))
            end
            if (first_eb < 0) `uvm_error("XIP", "no 0xEB read seen")
        end
    endtask
endclass

// ── F12-F17 peripherals ─────────────────────────────────────────────────────
class per_uart extends osr2_prog_test;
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
        if (!(uart_lines.size() >= 2 && uart_lines[0] == "per_uart: divisor 2" &&
              uart_lines[uart_lines.size() - 1] == "per_uart: done"))
            `uvm_error("UART", $sformatf("lines received: %p", uart_lines))
    endtask
endclass
class per_spi extends osr2_prog_test;
    `uvm_component_utils(per_spi)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_spi"}; endfunction
    task test_body();
        // per_spi.c: {cs, SCK pulses} per chip-select frame
        int exp_cs[$]   = '{0, 0, 0, 0, 1, 2, 3, 2, 1, 3, 0, 0};
        int exp_nsck[$] = '{32, 32, 32, 32, 32, 32, 32, 32, 16, 8, 32, 32};
        super.test_body();
        if (spi_frames.size() != exp_cs.size())
            `uvm_error("SPI", $sformatf("%0d chip-select frames, expected %0d: %p", spi_frames.size(), exp_cs.size(), spi_frames))
        else foreach (spi_frames[i])
            if (spi_frames[i].cs != exp_cs[i] || spi_frames[i].nsck != exp_nsck[i])
                `uvm_error("SPI", $sformatf("frame %0d: cs %0d, %0d SCK pulses; expected cs %0d, %0d",
                           i, spi_frames[i].cs, spi_frames[i].nsck, exp_cs[i], exp_nsck[i]))
    endtask
endclass
class per_i2c extends osr2_prog_test;
    `uvm_component_utils(per_i2c)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_i2c"}; endfunction
    task test_body();
        i2c_stretch = 40;                           // SCL held low at every ACK
        super.test_body();
        if (i2c_mem[8'h10] != 8'h11 || i2c_mem[8'h11] != 8'h22 || i2c_mem[8'h12] != 8'h33 || i2c_mem[8'h20] != 8'h5A)
            `uvm_error("I2C", $sformatf("target memory 0x10.. %02h %02h %02h, 0x20 %02h", i2c_mem[8'h10],
                       i2c_mem[8'h11], i2c_mem[8'h12], i2c_mem[8'h20]))
    endtask
endclass
class per_gpio extends osr2_prog_test;
    `uvm_component_utils(per_gpio)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_gpio"}; endfunction
    task test_body();
        bit pu_seen, pd_seen;
        fork forever begin @(vif.gpio_pu or vif.gpio_pd);
            pu_seen |= vif.gpio_pu == 16'h0007; pd_seen |= vif.gpio_pd == 16'h00F0; end join_none
        super.test_body();
        if (!pu_seen || !pd_seen) `uvm_error("GPIO", "gpio_pu / gpio_pd pins never showed sysctrl GPIO_PU 0x0007 / GPIO_PD 0x00F0")
    endtask
endclass
class per_timer extends osr2_prog_test;
    `uvm_component_utils(per_timer)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_timer"}; endfunction
endclass
class per_wdt extends osr2_prog_test;
    `uvm_component_utils(per_wdt)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/per_wdt"}; endfunction
    task test_body();
        bit [31:0] st;
        super.test_body();
        wb_read(WB_STATUS, st);                     // the loader shows the watchdog reset cause
        if (st[2]) `uvm_error("WDT", "STATUS.wdt still set after the program cleared RESET_CAUSE.wdt")
    endtask
endclass

// ── F18 Wishbone loader ─────────────────────────────────────────────────────
class dir_wb_loader extends osr2_soc_test;
    `uvm_component_utils(dir_wb_loader)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    task test_body();
        bit [31:0] st, d, pat[$], rb[$], iw[$];
        bit ok;
        int code;
        int unsigned cyc;
        // hold: STATUS.core_reset; the whole ITCM written and read back
        core_hold();
        wb_read(WB_STATUS, st);
        if (st[3:0] != 4'b0001) `uvm_error("WB", $sformatf("STATUS while held %08h, expected 1", st))
        wb_read(WB_CTRL, d);
        if (d != 1) `uvm_error("WB", $sformatf("CTRL reads %08h, expected 1", d))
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
        // a program loaded and started through CTRL alone (no reset pin): it runs and passes
        load_and_start("c/arch_zba_zbb", ok, 0);
        wait_result(2_000_000, code, cyc);
        if (code != 0) `uvm_error("WB", $sformatf("program released through CTRL: result %0d", code))
        // ITCM_DATA while the core runs: writes ignored, reads 0
        start_prog("c/dbg_target");
        repeat (2000) @(posedge vif.clk);
        wb_read(WB_STATUS, st);
        if (st[0]) `uvm_error("WB", $sformatf("STATUS.core_reset while running: %08h", st))
        wb_write(WB_ITCM_ADDR, 32'h1F00); wb_write(WB_ITCM_DATA, 32'hDEAD_BEEF);
        wb_write(WB_ITCM_ADDR, 32'h0000); wb_read(WB_ITCM_DATA, d);
        if (d != 0) `uvm_error("WB", $sformatf("ITCM_DATA read while running: %08h, expected 0", d))
        core_hold();
        rb.delete(); itcm_read(32'h1F00 / 4, 1, rb);
        if (rb[0] == 32'hDEAD_BEEF) `uvm_error("WB", "ITCM_DATA write took effect while the core ran")
        void'(read_hex({sw_dir, "/c/dbg_target/itcm.hex"}, iw));
        rb.delete(); itcm_read(0, 1, rb);
        if (iw.size() == 0 || rb[0] !== iw[0]) `uvm_error("WB", "ITCM word 0 is not the program's after the hold")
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
        // STATUS.wdt: a watchdog reset (the aon clock: 100 ticks of 62.5 ns + synchronisers)
        start_prog("c/wb_wdt");
        repeat (6000) @(posedge vif.clk);
        wb_read(WB_STATUS, st);
        if (!st[2]) `uvm_error("WB", $sformatf("STATUS.wdt not set: %08h", st))
        // unmapped loader offsets read 0
        wb_read(32'h3000_0010, d);
        if (d != 0) `uvm_error("WB", $sformatf("offset 0x10 reads %08h", d))
        core_hold();
    endtask
endclass

// ── F10 debug ───────────────────────────────────────────────────────────────
class osr2_dbg_test extends osr2_soc_test;
    `uvm_component_utils(osr2_dbg_test)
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

class dir_debug_halt extends osr2_dbg_test;
    `uvm_component_utils(dir_debug_halt)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    task test_body();
        bit [40:0] o;
        bit [31:0] d, pc0, pc1, c0, c1, idcode;
        bit [2:0] e;
        bit ok;
        dbg_start();
        // TAP: IDCODE (the spec gives no value: bit 0 = 1, not all ones), DTMCS version 0.13 / abits 7
        shift_ir(5'h01); shift_dr(32, 41'd0, o); idcode = o[31:0];
        chk(idcode[0] == 1 && idcode != 32'hFFFF_FFFF, $sformatf("IDCODE %08h", idcode));
        `uvm_info("DBG", $sformatf("IDCODE %08h", idcode), UVM_NONE)
        shift_ir(5'h10); shift_dr(32, 41'd0, o);
        chk(o[3:0] == 1 && o[9:4] == 7, $sformatf("DTMCS %08h", o[31:0]));
        dm_select();
        // dmstatus: version 2 (0.13), authenticated
        dmi_rd(7'h11, d); chk(d[3:0] == 2 && d[7], $sformatf("dmstatus %08h", d));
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
        // reset-halt (dm_top has no resethaltreq: haltreq held through ndmreset): halted at the
        // Ibex boot address (boot ROM + 0x80), havereset set; ndmreset leaves its cause in sysctrl
        dmi_wr(7'h10, 32'h8000_0003);                // haltreq + ndmreset + dmactive
        repeat (50) @(posedge vif.clk);
        dmi_wr(7'h10, 32'h8000_0001);                // ndmreset released, haltreq kept
        begin int n = 0; do begin dmi_rd(7'h11, d); n++; end while (!d[9] && n < 50); end
        dmi_wr(7'h10, 32'h0000_0001);
        chk(d[9] && d[19:18] == 2'b11, $sformatf("after reset-halt dmstatus %08h", d));
        dm_reg_rd(16'h07B1, d, e); chk(d == 32'h0001_0080, $sformatf("dpc after reset-halt %08h (boot ROM + 0x80)", d));
        dmi_wr(7'h10, 32'h1000_0001);                // ackhavereset
        dmi_rd(7'h11, d); chk(d[19:18] == 0, $sformatf("havereset not acknowledged %08h", d));
        sba_rd(SC_RESET_CAUSE, d, e); chk(e == 0 && d[3], $sformatf("sysctrl RESET_CAUSE after ndmreset %08h", d));
        dm_resume(ok);                               // boot ROM -> ITCM program again
        repeat (3000) @(posedge vif.clk);
        sba_rd(a_counter, c0, e); repeat (500) @(posedge vif.clk); sba_rd(a_counter, c1, e);
        chk(c1 != c0, "program not running after reset-halt + resume");
        // dbg_disable (uarch section 7): the TAP is gated — TDO not driven (tdo_oe stays 0), no
        // debug request reaches the core; then the TAP works again
        vif.dbg_disable = 1;
        tdo_oe_seen = 0;
        tap_reset(); shift_ir(5'h01); shift_dr(32, 41'd0, o);
        chk(!tdo_oe_seen, "tdo_oe driven with dbg_disable");
        shift_ir(5'h11); shift_dr(41, {7'h10, 32'h8000_0001, 2'b10}, o);   // haltreq: must not reach the core
        jtag_idle(8);
        repeat (200) @(posedge vif.clk);
        vif.dbg_disable = 0;
        tap_reset(); dm_select();
        dmi_wr(7'h10, 32'h0000_0001);                // clear a haltreq that might have landed
        sba_rd(a_counter, c0, e); repeat (500) @(posedge vif.clk); sba_rd(a_counter, c1, e);
        chk(c1 != c0, "the core halted although dbg_disable was set");
        tdo_oe_seen = 0;
        tap_reset(); shift_ir(5'h01); shift_dr(32, 41'd0, o);
        chk(o[31:0] == idcode && tdo_oe_seen, $sformatf("IDCODE after dbg_disable %08h", o[31:0]));
        core_hold();
    endtask
endclass

class dir_debug_abstract extends osr2_dbg_test;
    `uvm_component_utils(dir_debug_abstract)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    task test_body();
        bit [31:0] d, save[32];
        bit [2:0] e;
        bit ok;
        dbg_start();
        // abstractcs: 2 data registers, 8 program-buffer words (riscv-dbg dm_pkg)
        dmi_rd(7'h16, d); chk(d[3:0] >= 1 && d[28:24] >= 2, $sformatf("abstractcs %08h", d));
        dm_halt(ok);
        // every GPR: save, write a pattern, read back, restore
        for (int r = 1; r < 32; r++) begin
            dm_reg_rd(16'h1000 + r, save[r], e);
            dm_reg_wr(16'h1000 + r, 32'hA000_0000 + r * 32'h0101, e);
            dm_reg_rd(16'h1000 + r, d, e);
            chk(e == 0 && d == 32'hA000_0000 + r * 32'h0101, $sformatf("x%0d reads %08h (cmderr %0d)", r, d, e));
        end
        dm_reg_rd(16'h1000, d, e); chk(d == 0, "x0 not 0");
        // CSRs: misa RV32IMC + U (no A), mhartid, a writable CSR
        dm_reg_rd(16'h0301, d, e); chk(d == 32'h4010_1104, $sformatf("misa %08h", d));
        dm_reg_rd(16'h0F14, d, e); chk(e == 0, $sformatf("mhartid %08h", d));
        dm_reg_wr(16'h0340, 32'h1234_5678, e); dm_reg_rd(16'h0340, d, e);
        chk(d == 32'h1234_5678, $sformatf("mscratch %08h", d));
        // program buffer: x5 = 10; addi x5, x5, 1 twice (+ ebreak) -> 12
        dm_reg_wr(16'h1005, 32'd10, e);
        dmi_wr(7'h20, 32'h0012_8293); dmi_wr(7'h21, 32'h0012_8293); dmi_wr(7'h22, 32'h0010_0073);
        dm_cmd((32'd2 << 20) | (32'd1 << 18), e); chk(e == 0, $sformatf("progbuf cmderr %0d", e));
        dm_reg_rd(16'h1005, d, e); chk(d == 12, $sformatf("x5 after progbuf %0d", d));
        // transfer + postexec in one command: write x6 = 7 then run progbuf (addi x6, x6, 1; ebreak)
        dmi_wr(7'h20, 32'h0013_0313); dmi_wr(7'h21, 32'h0010_0073);
        dmi_wr(7'h04, 32'd7);
        dm_cmd((32'd2 << 20) | (32'd1 << 18) | (32'd1 << 17) | (32'd1 << 16) | 16'h1006, e);
        dm_reg_rd(16'h1006, d, e); chk(d == 8, $sformatf("x6 after transfer + postexec %0d", d));
        // an exception in the program buffer: cmderr 3
        dm_reg_wr(16'h1007, 32'hA000_0000, e);
        dmi_wr(7'h20, 32'h0003_a383); dmi_wr(7'h21, 32'h0010_0073);   // lw x7, 0(x7): unmapped
        dm_cmd((32'd2 << 20) | (32'd1 << 18), e); chk(e == 3, $sformatf("progbuf exception: cmderr %0d", e));
        // unsupported: 64-bit access, quick access
        dm_cmd((32'd3 << 20) | (32'd1 << 17) | 16'h1005, e); chk(e == 2, $sformatf("aarsize 3: cmderr %0d", e));
        dm_cmd(32'h0100_0000, e); chk(e == 2, $sformatf("quick access: cmderr %0d", e));
        // restore the GPRs, resume; an abstract command while running: cmderr 4
        for (int r = 1; r < 32; r++) dm_reg_wr(16'h1000 + r, save[r], e);
        dm_resume(ok);
        dm_cmd((32'd2 << 20) | (32'd1 << 17) | 16'h1005, e); chk(e == 4, $sformatf("command while running: cmderr %0d", e));
        core_hold();
    endtask
endclass

class dir_debug_sba extends osr2_dbg_test;
    `uvm_component_utils(dir_debug_sba)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
    task test_body();
        bit [31:0] d, cs, iw[$];
        bit [2:0] e;
        dbg_start();
        // capabilities: version 1, 32-bit addresses, 8 / 16 / 32-bit accesses (BusWidth 32)
        dmi_rd(7'h38, cs);
        chk(cs[31:29] == 1 && cs[11:5] == 32 && cs[4:0] == 5'b00111, $sformatf("sbcs %08h", cs));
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
        // a byte access (sbaccess 0)
        dmi_wr(7'h38, (32'd0 << 17)); dmi_wr(7'h39, 32'h2000_1101); dmi_wr(7'h3C, 32'h0000_00AB); sba_wait(e);
        sba_rd(32'h2000_1100, d, e); chk(e == 0 && d == 32'hCAFE_AB0D, $sformatf("after a byte write %08h", d));
        // a peripheral register (sysctrl GPIO pull-ups) through the system bus
        sba_wr(32'h4000_7004, 32'h0000_0003, e); sba_rd(32'h4000_7004, d, e);
        chk(d == 3, $sformatf("sysctrl GPIO_PU via SBA %08h", d));
        sba_wr(32'h4000_7004, 0, e);
        // errors: bus error (unmapped, ROM write) 2, misaligned 3, unsupported size (64-bit) 4
        sba_rd(32'h3000_0000, d, e); chk(e == 2, $sformatf("unmapped: sberror %0d", e));
        sba_wr(32'h0001_0000, 0, e); chk(e == 2, $sformatf("ROM write: sberror %0d", e));
        sba_rd(32'h2000_1102, d, e); chk(e == 3, $sformatf("misaligned: sberror %0d", e));
        dmi_wr(7'h38, (32'd3 << 17) | (32'd1 << 20)); dmi_wr(7'h39, 32'h2000_1100); sba_wait(e);
        chk(e == 4, $sformatf("64-bit access: sberror %0d", e));
        core_hold();
    endtask
endclass

class dir_debug_trigger extends osr2_dbg_test;
    `uvm_component_utils(dir_debug_trigger)
    function new(string name, uvm_component parent); super.new(name, parent); endfunction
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
        // two triggers (DbgHwBreakNum = 2): tselect 1 holds, tselect 2 is refused
        dm_reg_wr(16'h07A0, 1, e); dm_reg_rd(16'h07A0, d, e); chk(d == 1, $sformatf("tselect 1 reads %0d", d));
        dm_reg_wr(16'h07A0, 2, e); dm_reg_rd(16'h07A0, d, e); chk(d != 2, "tselect 2 accepted");
        // execute trigger on dbg_func with each trigger
        for (int t = 0; t < 2; t++) begin
            dm_reg_wr(16'h07A0, t, e);
            dm_reg_wr(16'h07A2, a_func, e);
            dm_reg_wr(16'h07A1, MC | 32'h4, e);
            dm_reg_rd(16'h07A1, d, e); chk(d[2] && d[27] && d[31:28] == 2, $sformatf("tdata1 %08h", d));
            dmi_wr(7'h10, 32'h4000_0001); dmi_wr(7'h10, 32'h0000_0001);
            wait_halt("execute trigger", dpc, dcsr);
            chk(dpc == a_func && dcsr[8:6] == 2, $sformatf("trigger %0d: dpc %08h (dbg_func %08h) cause %0d", t, dpc, a_func, dcsr[8:6]));
            dm_reg_wr(16'h07A1, MC, e);              // execute off
        end
        // trigger registers are not accessible outside debug mode: the program runs, no trap
        // (load / store address triggers: not in the spec's trigger list; not checked)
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
        begin bit [31:0] c0, c1; sba_rd(a_counter, c0, e); repeat (500) @(posedge vif.clk); sba_rd(a_counter, c1, e);
            chk(c1 != c0, "program not running after the triggers"); end
        core_hold();
    endtask
endclass

// ── F19 optional extensions: the default build ──────────────────────────────
class arch_zba_zbb extends osr2_prog_test;
    `uvm_component_utils(arch_zba_zbb)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/arch_zba_zbb"}; endfunction
endclass
class dir_smepmp extends osr2_prog_test;
    `uvm_component_utils(dir_smepmp)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_smepmp"}; endfunction
endclass

// ── F20 power-on reset ──────────────────────────────────────────────────────
class dir_por extends osr2_prog_test;
    `uvm_component_utils(dir_por)
    bit pulse;
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_por"}; endfunction
    task on_request(bit [5:0] code);                // 0x08: one more reset-pin pulse
        if (code == 6'h08) begin pulse = 1; sys_reset(); end
    endtask
    task test_body();
        request_watch();
        super.test_body();
        if (!pulse) `uvm_error("POR", "the program never asked for the second reset")
    endtask
endclass

// ── F21 clock sources ───────────────────────────────────────────────────────
class dir_clk_switch extends osr2_prog_test;
    `uvm_component_utils(dir_clk_switch)
    realtime per[$];
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"c/dir_clk_switch"}; endfunction
    task on_request(bit [5:0] code);                // 0x09: measure the PWM period on gpio 14
        if (code == 6'h09) begin
            realtime t0, t1;
            @(posedge vif.gpio_o[14]); @(posedge vif.gpio_o[14]); t0 = $realtime;
            repeat (4) @(posedge vif.gpio_o[14]); t1 = $realtime;
            per.push_back((t1 - t0) / 4);
            `uvm_info("CLK", $sformatf("PWM period %0.1f ns", (t1 - t0) / 4), UVM_LOW)
        end
    endtask
    function bit near(realtime v, realtime e); return v > e * 0.95 && v < e * 1.05; endfunction
    task test_body();
        request_watch();
        super.test_body();
        // 100 core clocks: 2.5 us on the 25 ns external clock, 5 us on DLL (x4) / 8
        if (per.size() != 3 || !near(per[0], 2500) || !near(per[1], 5000) || !near(per[2], 2500))
            `uvm_error("CLK", $sformatf("PWM periods %p ns, expected 2500 / 5000 / 2500", per))
    endtask
endclass

// sanity (TB_SETUP): the CSR directed test through the Wishbone loader
class opensky_riscv2_top_sanity_test extends osr2_prog_test;
    `uvm_component_utils(opensky_riscv2_top_sanity_test)
    function new(string name, uvm_component parent); super.new(name, parent); ids = '{"directed/dir_csr"}; endfunction
endclass
