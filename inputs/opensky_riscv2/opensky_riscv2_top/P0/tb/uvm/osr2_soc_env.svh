// osr2_soc_env.svh — opensky_riscv2_top SoC test environment (user-owned, included by
// opensky_riscv2_top_tests.sv). Ported from opensky_risc P3 (osr_soc_env.svh). The DUT is the
// whole subsystem: tests run firmware (tb/sw/soc/build_soc.py) and drive the pins.
//
//   osr2_soc_test  base of every test: the pin-level models around the DUT and the tasks the
//                  tests use, on the misc interface (every DUT port) + osr2_tb_ctl_if (reset pin)
//     Wishbone     wb_write / wb_read — the management port; the loader (sr_wbs at 0x3000_0000:
//                  CTRL.hold, STATUS, ITCM_ADDR, ITCM_DATA) holds the core and loads / reads the ITCM
//     QSPI flash   1 MB NOR model for the EF_QSPI_XIP_CTRL protocol: 0x66 / 0x99 software reset,
//                  0xEB quad I/O read (6 address nibbles, mode byte, 4 dummy cycles) with the
//                  continuous mode (mode[5:4] = 10: the next frame starts at the address), plus
//                  0x03 / 0x0B / 0x3B / 0x6B / 0x9F / 0x05; records every frame (flash_frames)
//                  (mode 0: sample on the rising edge, drive on the falling edge; qspi_io_oe = 1:
//                  the DUT drives that line)
//     UART         receiver on uart_tx (8N1, uart_bit_cycles clk per bit = 16 x divisor; the
//                  programs use divisor 2): lines -> uart_lines; uart_rx loops back from uart_tx
//                  unless a test drives it (uart_send / uart_send_raw)
//     SPI          spi_miso = spi_mosi (loopback); every chip-select frame recorded as
//                  {cs, SCK pulses} in spi_frames
//     I2C          open-drain bus with pull-ups and a 24C02-like target at i2c_addr (word
//                  address, then data; reads continue from it), optional clock stretch at ACKs
//     GPIO         an input follows its own output when enabled; pin 3 follows OUT[0] (edge
//                  loopback of the system test); else the pull (pd -> 0, pu / floating -> 1),
//                  or gpio_drive / gpio_drive_en from the test
//     JTAG / DMI   tck at 10 MHz; tap_reset, shift_ir / shift_dr, dmi_rd / dmi_wr, DM tasks
//                  (riscv-debug 0.13.2: dmcontrol 0x10, dmstatus 0x11, abstractcs 0x16,
//                  command 0x17, data0 0x04, progbuf 0x20, sbcs 0x38, sbaddress0 0x39,
//                  sbdata0 0x3C)
//   run_prog       one program image of the SoC builder (OSR2_SW_DIR / +osr_sw=<dir>): hold the
//                  core, load the flash and the ITCM, set boot_sel, pulse the reset pin (the
//                  XIP controller's line cache has no flush register), wait for the result on
//                  GPIO OUT[13:8] (0x2A pass / 0x15 fail, [7:0] = check number), compare an arch
//                  test's signature (read back from the ITCM) with Spike's
// Timing convention (as the generated agents): drive 1 time unit after the rising edge,
// sample at the rising edge.

`ifndef OSR2_SW_DIR
`define OSR2_SW_DIR "/Users/vmerugu/projects/opensky_riscv2/workarea/opensky_riscv2_top/dv/sw_p0"
`endif

typedef struct {
    string       suite, name, layout;
    bit          boot_sel;
    int          nflash, nitcm;
    bit [31:0]   sig_b, sig_e, tohost;
} osr2_prog_t;

typedef struct { int cs; int nsck; } osr2_spi_frame_t;
typedef struct { byte unsigned cmd; bit cont; int nsck; bit [23:0] addr; } osr2_flash_frame_t;

class osr2_soc_test extends opensky_riscv2_top_base_test;
    `uvm_component_utils(osr2_soc_test)

    localparam bit [31:0] WB_CTRL = 32'h3000_0000, WB_STATUS = 32'h3000_0004,
                          WB_ITCM_ADDR = 32'h3000_0008, WB_ITCM_DATA = 32'h3000_000C;
    localparam bit [31:0] ITCM_BASE = 32'h1000_0000;
    localparam bit [31:0] SC_RESET_CAUSE = 32'h4000_7018;
    localparam int unsigned FLASH_BYTES = 1 << 20;

    virtual opensky_riscv2_top_misc_if vif;
    virtual osr2_tb_ctl_if             ctl;
    string        sw_dir = `OSR2_SW_DIR;
    osr2_prog_t   progs[string];                  // "suite/name"
    string        prog_order[$];
    int unsigned  prog_timeout = 50_000_000;      // clk cycles per program
    int unsigned  n_prog_pass, n_prog_fail;
    int unsigned  por_cycles = 200;               // POR model 500 ns + synchroniser, with margin

    // ---- QSPI flash model
    byte unsigned flash [FLASH_BYTES];
    logic [3:0]   f_o, f_oe;
    int           f_rise, f_bit;
    logic [7:0]   f_cmd, f_mode;
    logic [23:0]  f_addr;
    bit           f_cont;                         // continuous read mode armed
    int unsigned  f_ncmd;
    osr2_flash_frame_t flash_frames[$];
    // ---- UART
    int unsigned  uart_bit_cycles = 32;           // divisor 2 (the programs' setting)
    string        uart_lines[$];
    string        uart_cur;
    bit           uart_loop = 1;
    // ---- SPI
    osr2_spi_frame_t spi_frames[$];
    // ---- GPIO
    logic [15:0]  gpio_drive, gpio_drive_en;
    // ---- I2C target
    bit [6:0]     i2c_addr = 7'h50;
    byte unsigned i2c_mem [256];
    bit           i2c_scl_slave = 1, i2c_sda_slave = 1;   // target pull-downs (1 = released)
    int unsigned  i2c_stretch = 0;                // clock-stretch clk cycles at each ACK

    function new(string name, uvm_component parent); super.new(name, parent); endfunction

    virtual function void configure();
        cfg.timeout_cycles = 400_000_000;
    endfunction

    // the stimulus of a test (after reset and POR; the models run already)
    virtual task test_body(); endtask
    task body();
        start_models();
        repeat (por_cycles) @(posedge vif.clk);
        test_body();
    endtask

    function void build_phase(uvm_phase phase);
        super.build_phase(phase);
        if (!uvm_config_db #(virtual opensky_riscv2_top_misc_if)::get(this, "", "misc_vif", vif))
            `uvm_fatal("NOVIF", "misc virtual interface not set")
        if (!uvm_config_db #(virtual osr2_tb_ctl_if)::get(this, "", "ctl_vif", ctl))
            `uvm_fatal("NOVIF", "ctl virtual interface not set (user-owned opensky_riscv2_top_tb_top.sv)")
        void'($value$plusargs("osr_sw=%s", sw_dir));
        read_manifest();
    endfunction

    function void read_manifest();
        int fd = $fopen({sw_dir, "/manifest.txt"}, "r");
        if (fd == 0) begin
            `uvm_warning("SW", $sformatf("no program manifest in %s (build: tb/sw/soc/build_soc.py)", sw_dir))
            return;
        end
        while (!$feof(fd)) begin
            osr2_prog_t p;
            int bs;
            if ($fscanf(fd, "%s %s %s %d %d %d %h %h %h\n", p.suite, p.name, p.layout, bs,
                        p.nflash, p.nitcm, p.sig_b, p.sig_e, p.tohost) == 9) begin
                p.boot_sel = bs[0];
                progs[{p.suite, "/", p.name}] = p;
                prog_order.push_back({p.suite, "/", p.name});
            end
        end
        $fclose(fd);
    endfunction

    function void suite_progs(string suite, ref string ids[$]);
        foreach (prog_order[i]) if (progs[prog_order[i]].suite == suite) ids.push_back(prog_order[i]);
    endfunction

    // ------------------------------------------------------------------ models
    task start_models();
        f_o = '0; f_oe = '0; f_cont = 0;
        gpio_drive = '0; gpio_drive_en = '0;
        vif.dbg_disable = 0; vif.ext_irq = 0;
        vif.tck = 0; vif.tms = 1; vif.tdi = 0;
        vif.wbs_cyc_i = 0; vif.wbs_stb_i = 0; vif.wbs_we_i = 0; vif.wbs_sel_i = 4'hF;
        vif.wbs_adr_i = '0; vif.wbs_dat_i = '0;
        flash_drive();
        fork
            flash_model();
            uart_monitor();
            forever begin if (uart_loop) vif.uart_rx = vif.uart_tx; @(vif.uart_tx or vif.clk); end
            forever begin vif.spi_miso = vif.spi_mosi; @(vif.spi_mosi); end
            spi_monitor();
            gpio_model();
            i2c_bus();
            i2c_slave();
        join_none
    endtask

    // pulse the reset pin (sys_rst: core, peripherals, XIP controller, loader, debug module)
    task sys_reset(int unsigned cycles = 8);
        @(posedge vif.clk); #1 ctl.ext_rst = 1;
        repeat (cycles) @(posedge vif.clk);
        #1 ctl.ext_rst = 0;
        repeat (4) @(posedge vif.clk);
    endtask

    // ---- QSPI flash
    function void flash_drive();
        logic [3:0] v;
        for (int i = 0; i < 4; i++)
            v[i] = f_oe[i] ? f_o[i] : (vif.qspi_io_oe[i] ? vif.qspi_io_o[i] : 1'b1);
        vif.qspi_io_i = v;
    endfunction

    // the rising edge after which data starts (command + address + mode + dummy), per command
    function int data_start(logic [7:0] c);
        case (c)
            8'h03:               return 32;
            8'h0B, 8'h3B, 8'h6B: return 40;
            8'hEB:               return 20;       // 8 cmd + 6 address + 2 mode + 4 dummy (continuous: from 8)
            8'h9F, 8'h05:        return 8;
            default:             return 1 << 30;  // 0x66 / 0x99 / unknown: no data
        endcase
    endfunction

    task flash_model();
        fork
            forever begin
                @(negedge vif.qspi_csn);
                f_bit = 0; f_addr = 0; f_mode = 0; f_ncmd++;
                if (f_cont) begin f_rise = 8; f_cmd = 8'hEB; end   // continuous: no command phase
                else        begin f_rise = 0; f_cmd = 0; end
            end
            forever begin
                @(posedge vif.qspi_csn);
                f_oe = '0; flash_drive();
                begin
                    osr2_flash_frame_t fr;
                    fr.cmd = f_cmd; fr.cont = f_cont; fr.nsck = f_rise - (f_cont ? 8 : 0); fr.addr = f_addr;
                    flash_frames.push_back(fr);
                end
                if (f_cmd == 8'hEB) f_cont = (f_mode[5:4] == 2'b10);
                else if (f_cmd inside {8'h66, 8'h99}) f_cont = 0;
            end
            forever begin @(vif.qspi_io_o or vif.qspi_io_oe); flash_drive(); end
            forever begin
                @(posedge vif.qspi_sck);
                if (!vif.qspi_csn) begin
                    if (f_rise < 8) f_cmd = {f_cmd[6:0], vif.qspi_io_o[0]};
                    else if (f_cmd == 8'hEB) begin
                        if (f_rise < 14)      f_addr = {f_addr[19:0], vif.qspi_io_o};
                        else if (f_rise < 16) f_mode = {f_mode[3:0], vif.qspi_io_o};
                    end else if (f_cmd inside {8'h03, 8'h0B, 8'h3B, 8'h6B} && f_rise < 32)
                        f_addr = {f_addr[22:0], vif.qspi_io_o[0]};
                    f_rise++;
                end
            end
            forever begin
                @(negedge vif.qspi_sck);
                if (!vif.qspi_csn && f_rise >= data_start(f_cmd)) begin
                    byte unsigned b = flash_byte(f_bit / 8);
                    int k = 7 - (f_bit % 8);
                    case (f_cmd)
                        8'h3B:        begin f_o = {2'b00, b[k], b[k - 1]}; f_oe = 4'b0011; f_bit += 2; end
                        8'h6B, 8'hEB: begin f_o = (k == 7) ? b[7:4] : b[3:0]; f_oe = 4'b1111; f_bit += 4; end
                        default:      begin f_o = {2'b00, b[k], 1'b0}; f_oe = 4'b0010; f_bit += 1; end
                    endcase
                    flash_drive();
                end
            end
        join_none
    endtask

    function byte unsigned flash_byte(int n);
        case (f_cmd)
            8'h9F:   return (n % 3 == 0) ? 8'hEF : (n % 3 == 1) ? 8'h40 : 8'h18;   // W25Q128
            8'h05:   return 8'h00;                                            // not busy
            default: return flash[(f_addr + n) % FLASH_BYTES];
        endcase
    endfunction

    // number of read frames (0xEB / continuous) recorded since index `from`
    function int flash_reads(int from);
        int n = 0;
        for (int i = from; i < flash_frames.size(); i++) if (flash_frames[i].cmd == 8'hEB) n++;
        return n;
    endfunction

    // ---- UART
    task uart_monitor();
        forever begin
            byte c;
            @(negedge vif.uart_tx);
            repeat (uart_bit_cycles / 2) @(posedge vif.clk);   // middle of the start bit
            for (int i = 0; i < 8; i++) begin
                repeat (uart_bit_cycles) @(posedge vif.clk);
                c[i] = vif.uart_tx;
            end
            repeat (uart_bit_cycles) @(posedge vif.clk);       // stop bit
            if (c == 8'h0a) begin
                `uvm_info("UART", uart_cur, UVM_MEDIUM)
                uart_lines.push_back(uart_cur);
                uart_cur = "";
            end else if (c != 8'h0d) uart_cur = {uart_cur, string'(c)};
        end
    endtask

    // one raw frame on uart_rx: start, 8 data bits, an optional parity bit, a stop bit of the given value
    task uart_send_raw(byte c, bit has_par, bit par, bit stop);
        bit lp = uart_loop;
        uart_loop = 0;
        vif.uart_rx = 0; repeat (uart_bit_cycles) @(posedge vif.clk);
        for (int i = 0; i < 8; i++) begin vif.uart_rx = c[i]; repeat (uart_bit_cycles) @(posedge vif.clk); end
        if (has_par) begin vif.uart_rx = par; repeat (uart_bit_cycles) @(posedge vif.clk); end
        vif.uart_rx = stop; repeat (uart_bit_cycles) @(posedge vif.clk);
        vif.uart_rx = 1; repeat (2 * uart_bit_cycles) @(posedge vif.clk);
        uart_loop = lp;
    endtask

    // ---- SPI: frames per chip select, SCK pulses per frame
    task spi_monitor();
        forever begin
            osr2_spi_frame_t fr;
            @(vif.spi_csn);
            if (!$onehot(~vif.spi_csn)) continue;           // a frame starts: exactly one CS low
            for (int i = 0; i < 4; i++) if (!vif.spi_csn[i]) fr.cs = i;
            fr.nsck = 0;
            fork
                begin : count
                    forever begin @(posedge vif.spi_sck); if (vif.spi_csn[fr.cs] == 0) fr.nsck++; end
                end
            join_none
            @(posedge vif.spi_csn[fr.cs]);
            disable fork;
            spi_frames.push_back(fr);
        end
    endtask

    // ---- GPIO
    task gpio_model();
        forever begin
            logic [15:0] v;
            for (int i = 0; i < 16; i++)
                v[i] = vif.gpio_oe[i]    ? vif.gpio_o[i] :
                       (i == 3)         ? vif.gpio_o[0] :
                       gpio_drive_en[i] ? gpio_drive[i] :
                       vif.gpio_pd[i]   ? 1'b0 : 1'b1;      // pull-up or floating (reads 1)
            vif.gpio_i = v;
            @(vif.gpio_o or vif.gpio_oe or vif.gpio_pu or vif.gpio_pd or vif.clk);
        end
    endtask

    // ---- I2C
    task i2c_bus();
        forever begin
            vif.i2c_scl_i = !vif.i2c_scl_oe && i2c_scl_slave;
            vif.i2c_sda_i = !vif.i2c_sda_oe && i2c_sda_slave;
            @(vif.i2c_scl_oe or vif.i2c_sda_oe or vif.clk);
        end
    endtask

    // target, oversampled on clk: START / STOP, address + R/W, ACK; write = word address then
    // data (auto-increment), read = data from the current address until the controller NACKs.
    // SDA changes only while SCL is low; optional clock stretch at each ACK.
    typedef enum {I_IDLE, I_ADDR, I_ACK_A, I_WDATA, I_ACK_W, I_RDATA, I_RACK} i2c_st_e;
    task i2c_slave();
        i2c_st_e st = I_IDLE;
        bit pscl = 1, psda = 1, scl, sda, rd, got_ptr, nack;
        bit [7:0] sh;
        int bitn, stretch = 0;
        byte unsigned ptr = 0;
        forever begin
            @(posedge vif.clk);
            scl = vif.i2c_scl_i; sda = vif.i2c_sda_i;
            if (stretch > 0 && --stretch == 0) i2c_scl_slave = 1;
            if (pscl && scl && psda && !sda) begin            // START (or repeated START)
                st = I_ADDR; bitn = 7; got_ptr = 0; i2c_sda_slave = 1;
            end else if (pscl && scl && !psda && sda) begin   // STOP
                st = I_IDLE; i2c_sda_slave = 1;
            end else if (!pscl && scl) begin                  // SCL rising: sample
                case (st)
                    I_ADDR, I_WDATA: begin sh[bitn] = sda; bitn--; end
                    I_RACK:          nack = sda;
                    default: ;
                endcase
            end else if (pscl && !scl) begin                  // SCL falling: drive
                case (st)
                    I_ADDR: if (bitn < 0) begin
                        if (sh[7:1] == i2c_addr) begin
                            rd = sh[0]; st = I_ACK_A; i2c_sda_slave = 0;
                            if (i2c_stretch) begin i2c_scl_slave = 0; stretch = i2c_stretch; end
                        end else st = I_IDLE;
                    end
                    I_ACK_A: if (rd) begin
                        st = I_RDATA; bitn = 7; i2c_sda_slave = i2c_mem[ptr][7];
                    end else begin
                        st = I_WDATA; bitn = 7; i2c_sda_slave = 1;
                    end
                    I_WDATA: if (bitn < 0) begin
                        if (!got_ptr) begin ptr = sh; got_ptr = 1; end
                        else begin i2c_mem[ptr] = sh; ptr++; end
                        st = I_ACK_W; i2c_sda_slave = 0;
                        if (i2c_stretch) begin i2c_scl_slave = 0; stretch = i2c_stretch; end
                    end
                    I_ACK_W: begin st = I_WDATA; bitn = 7; i2c_sda_slave = 1; end
                    I_RDATA: begin
                        bitn--;
                        if (bitn >= 0) i2c_sda_slave = i2c_mem[ptr][bitn];
                        else begin i2c_sda_slave = 1; st = I_RACK; end
                    end
                    I_RACK: begin
                        ptr++;
                        if (nack) st = I_IDLE;
                        else begin st = I_RDATA; bitn = 7; i2c_sda_slave = i2c_mem[ptr][7]; end
                    end
                    default: ;
                endcase
            end
            pscl = scl; psda = sda;
        end
    endtask

    // ------------------------------------------------------------------ Wishbone
    task wb_write(bit [31:0] a, bit [31:0] d);
        int n = 0;
        @(posedge vif.clk); #1;
        vif.wbs_adr_i = a; vif.wbs_dat_i = d; vif.wbs_we_i = 1; vif.wbs_sel_i = 4'hF;
        vif.wbs_cyc_i = 1; vif.wbs_stb_i = 1;
        do begin @(posedge vif.clk); n++; end while (!vif.wbs_ack_o && n < 10000);
        if (!vif.wbs_ack_o) `uvm_error("WB", $sformatf("no ack for the write of %08h", a))
        #1; vif.wbs_cyc_i = 0; vif.wbs_stb_i = 0; vif.wbs_we_i = 0;
    endtask

    task wb_read(bit [31:0] a, output bit [31:0] d);
        int n = 0;
        @(posedge vif.clk); #1;
        vif.wbs_adr_i = a; vif.wbs_we_i = 0; vif.wbs_sel_i = 4'hF; vif.wbs_cyc_i = 1; vif.wbs_stb_i = 1;
        do begin @(posedge vif.clk); n++; end while (!vif.wbs_ack_o && n < 10000);
        if (!vif.wbs_ack_o) `uvm_error("WB", $sformatf("no ack for the read of %08h", a))
        d = vif.wbs_dat_o;
        #1; vif.wbs_cyc_i = 0; vif.wbs_stb_i = 0;
    endtask

    task core_hold();
        bit [31:0] st;
        int n = 0;
        wb_write(WB_CTRL, 1);
        do begin wb_read(WB_STATUS, st); n++; end while (!st[0] && n < 100);
        if (!st[0]) `uvm_error("WB", $sformatf("STATUS.core_reset not set while held: %08h", st))
    endtask

    task core_release(); wb_write(WB_CTRL, 0); endtask

    task itcm_write(int unsigned word, bit [31:0] words[$]);
        wb_write(WB_ITCM_ADDR, word * 4);
        foreach (words[i]) wb_write(WB_ITCM_DATA, words[i]);
    endtask

    task itcm_read(int unsigned word, int unsigned n, ref bit [31:0] words[$]);
        wb_write(WB_ITCM_ADDR, word * 4);
        repeat (n) begin bit [31:0] d; wb_read(WB_ITCM_DATA, d); words.push_back(d); end
    endtask

    // ------------------------------------------------------------------ programs
    function bit read_hex(string path, ref bit [31:0] words[$]);
        int fd = $fopen(path, "r");
        if (fd == 0) return 0;
        while (!$feof(fd)) begin
            bit [31:0] w;
            if ($fscanf(fd, "%h\n", w) == 1) words.push_back(w);
        end
        $fclose(fd);
        return 1;
    endfunction

    // wait for the program's result marker; -1 = timeout, 0 = pass, else the check number
    task wait_result(int unsigned timeout, output int code, output int unsigned cycles);
        int unsigned n = 0;
        while (vif.gpio_o[13:8] inside {6'h2A, 6'h15} && n < 100000) begin @(posedge vif.clk); n++; end
        while (!(vif.gpio_o[13:8] inside {6'h2A, 6'h15}) && n < timeout) begin @(posedge vif.clk); n++; end
        cycles = n;
        if (vif.gpio_o[13:8] == 6'h2A)      code = 0;
        else if (vif.gpio_o[13:8] == 6'h15) code = (vif.gpio_o[7:0] == 0) ? 256 : vif.gpio_o[7:0];
        else                                code = -1;
    endtask

    // load a program and start it: hold, flash + ITCM, boot_sel, then the reset pin
    // (use_reset = 0: release through the loader's CTRL instead — dir_wb_loader)
    task load_and_start(string id, output bit ok, input bit use_reset = 1);
        osr2_prog_t p;
        bit [31:0] fw[$], iw[$];
        ok = 0;
        if (!progs.exists(id) || !read_hex({sw_dir, "/", id, "/flash.hex"}, fw) ||
            !read_hex({sw_dir, "/", id, "/itcm.hex"}, iw)) begin
            `uvm_error("SW", $sformatf("%s: no image in %s (manifest / hex files)", id, sw_dir))
            return;
        end
        p = progs[id];
        core_hold();
        foreach (fw[i]) {flash[4*i+3], flash[4*i+2], flash[4*i+1], flash[4*i]} = fw[i];
        itcm_write(0, iw);
        vif.boot_sel = p.boot_sel;
        if (use_reset) sys_reset();
        core_release();
        ok = 1;
    endtask

    task run_prog(string id, output bit ok);
        osr2_prog_t p;
        int code;
        int unsigned cycles;
        bit started;
        ok = 0;
        load_and_start(id, started);
        if (!started) begin n_prog_fail++; return; end
        p = progs[id];
        wait_result(prog_timeout, code, cycles);
        if (code != 0) begin
            core_hold();
            `uvm_error("PROG", $sformatf("%s: %s after %0d cycles", id,
                       code < 0 ? "timeout (no result on GPIO)" : $sformatf("FAIL check %0d", code), cycles))
            n_prog_fail++;
            return;
        end
        if (p.sig_e != p.sig_b) begin
            bit [31:0] sig[$], ref_w[$];
            int unsigned nw = (p.sig_e - p.sig_b) / 4;
            core_hold();
            itcm_read((p.sig_b - ITCM_BASE) / 4, nw, sig);
            if (!read_hex({sw_dir, "/", id, "/ref.sig"}, ref_w) || ref_w.size() != nw) begin
                `uvm_error("PROG", $sformatf("%s: reference signature missing / %0d words, expected %0d",
                           id, ref_w.size(), nw))
                n_prog_fail++;
                return;
            end
            foreach (sig[i]) if (sig[i] !== ref_w[i]) begin
                `uvm_error("PROG", $sformatf("%s: signature word %0d (0x%08h): dut %08h, Spike %08h",
                           id, i, p.sig_b + 4 * i, sig[i], ref_w[i]))
                n_prog_fail++;
                return;
            end
        end
        `uvm_info("PROG", $sformatf("%s: PASS (%0d cycles)", id, cycles), UVM_LOW)
        n_prog_pass++;
        ok = 1;
    endtask

    task start_prog(string id);
        bit ok;
        load_and_start(id, ok);
    endtask

    task run_progs(string ids[$]);
        foreach (ids[i]) begin bit ok; run_prog(ids[i], ok); end
        `uvm_info("PROG", $sformatf("%0d programs: %0d passed, %0d failed", ids.size(), n_prog_pass,
                  n_prog_fail), UVM_LOW)
        if (ids.size() == 0) `uvm_error("PROG", "no programs to run")
    endtask

    // ------------------------------------------------------------------ JTAG / DMI (10 MHz TCK)
    bit tdo_oe_seen;                               // tdo_oe was 1 during a shift (dbg_disable check)
    task tck_cycle(bit tms_v, bit tdi_v, output bit tdo_v);
        vif.tms = tms_v; vif.tdi = tdi_v;
        #50; tdo_v = vif.tdo; tdo_oe_seen |= vif.tdo_oe; vif.tck = 1;
        #50; vif.tck = 0;
    endtask
    task tap_reset();
        bit x;
        repeat (6) tck_cycle(1, 0, x);
        tck_cycle(0, 0, x);
    endtask
    task jtag_idle(int n);
        bit x;
        repeat (n) tck_cycle(0, 0, x);
    endtask
    task shift_ir(bit [4:0] v);
        bit x;
        tck_cycle(1, 0, x); tck_cycle(1, 0, x); tck_cycle(0, 0, x); tck_cycle(0, 0, x);
        for (int i = 0; i < 5; i++) tck_cycle(i == 4, v[i], x);
        tck_cycle(1, 0, x); tck_cycle(0, 0, x);
    endtask
    task shift_dr(int n, bit [40:0] v, output bit [40:0] o);
        bit x;
        o = '0;
        tck_cycle(1, 0, x); tck_cycle(0, 0, x); tck_cycle(0, 0, x);
        for (int i = 0; i < n; i++) begin tck_cycle(i == n - 1, v[i], x); o[i] = x; end
        tck_cycle(1, 0, x); tck_cycle(0, 0, x);
    endtask
    // DMI access with busy retry (dtmcs.dmireset); returns the read data
    task dmi(bit [6:0] a, bit [31:0] d, bit [1:0] op, output bit [31:0] rd);
        bit [40:0] o;
        int tries = 0;
        forever begin
            shift_dr(41, {a, d, op}, o);
            jtag_idle(8);
            shift_dr(41, {a, 32'd0, 2'b00}, o);
            if (o[1:0] == 2'b00) break;
            shift_ir(5'h10); shift_dr(32, 41'h1_0000, o); shift_ir(5'h11);
            jtag_idle(32);
            if (++tries == 5) begin `uvm_error("DMI", "DMI stays busy") break; end
        end
        rd = o[33:2];
    endtask
    task dmi_wr(bit [6:0] a, bit [31:0] d); bit [31:0] x; dmi(a, d, 2'b10, x); endtask
    task dmi_rd(bit [6:0] a, output bit [31:0] d); dmi(a, 32'd0, 2'b01, d); endtask
    task dm_select(); shift_ir(5'h11); endtask
    task dm_activate();
        tap_reset(); dm_select();
        dmi_wr(7'h10, 32'h0000_0001);
    endtask
    task dm_halt(output bit ok);
        bit [31:0] d;
        int n = 0;
        dmi_wr(7'h10, 32'h8000_0001);
        do begin dmi_rd(7'h11, d); n++; end while (!d[9] && n < 50);
        dmi_wr(7'h10, 32'h0000_0001);
        ok = d[9];
        if (!ok) `uvm_error("DBG", $sformatf("hart did not halt: dmstatus %08h", d))
    endtask
    task dm_resume(output bit ok);
        bit [31:0] d;
        int n = 0;
        dmi_wr(7'h10, 32'h4000_0001);
        do begin dmi_rd(7'h11, d); n++; end while (!(d[17] && d[11]) && n < 50);
        dmi_wr(7'h10, 32'h0000_0001);
        ok = d[17] && d[11];
        if (!ok) `uvm_error("DBG", $sformatf("hart did not resume: dmstatus %08h", d))
    endtask
    // abstract command; returns cmderr (cleared afterwards)
    task dm_cmd(bit [31:0] cmd, output bit [2:0] err);
        bit [31:0] cs;
        int n = 0;
        dmi_wr(7'h17, cmd);
        do begin dmi_rd(7'h16, cs); n++; end while (cs[12] && n < 50);
        err = cs[10:8];
        if (cs[12]) `uvm_error("DBG", $sformatf("abstract command %08h stays busy", cmd))
        if (err) dmi_wr(7'h16, 32'h0000_0700);
    endtask
    // access register: regno 0x1000 + n = GPR n, else a CSR number
    task dm_reg_rd(bit [15:0] regno, output bit [31:0] v, output bit [2:0] err);
        dm_cmd((32'd2 << 20) | (32'd1 << 17) | regno, err);
        dmi_rd(7'h04, v);
    endtask
    task dm_reg_wr(bit [15:0] regno, bit [31:0] v, output bit [2:0] err);
        dmi_wr(7'h04, v);
        dm_cmd((32'd2 << 20) | (32'd1 << 17) | (32'd1 << 16) | regno, err);
    endtask
    // system bus access (32-bit); returns sberror (cleared afterwards)
    task sba_wait(output bit [2:0] err);
        bit [31:0] cs;
        int n = 0;
        do begin dmi_rd(7'h38, cs); n++; end while (cs[21] && n < 50);
        err = cs[14:12];
        if (err) dmi_wr(7'h38, 32'h0000_7000 | (cs & 32'h001F_8000));
    endtask
    task sba_rd(bit [31:0] a, output bit [31:0] v, output bit [2:0] err);
        dmi_wr(7'h38, (32'd2 << 17) | (32'd1 << 20));       // 32-bit, read on address
        dmi_wr(7'h39, a);
        sba_wait(err);
        dmi_rd(7'h3C, v);
    endtask
    task sba_wr(bit [31:0] a, bit [31:0] v, output bit [2:0] err);
        dmi_wr(7'h38, (32'd2 << 17));
        dmi_wr(7'h39, a);
        dmi_wr(7'h3C, v);
        sba_wait(err);
    endtask

    // the requests a program raises on GPIO OUT[13:8] (codes 0x01-0x0F) -> handler task
    virtual task on_request(bit [5:0] code); endtask
    task request_watch();
        fork
            forever begin
                @(posedge vif.clk);
                if (vif.gpio_o[13:8] inside {[6'h01:6'h0F]}) begin
                    bit [5:0] c = vif.gpio_o[13:8];
                    on_request(c);
                    while (vif.gpio_o[13:8] == c) @(posedge vif.clk);
                end
            end
        join_none
    endtask
endclass
