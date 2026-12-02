// SR-E1 system testbench: the real opensky_risc_top top with the sky130 SRAM models.
//   1. Wishbone: hold the core, load the program into the ITCM, read some back, release.
//      With +xip instead: boot_sel = 0, the program sits in a SPI NOR flash model (0x03 / 0xEB).
//   2. The program runs (boot ROM -> ITCM) and reports on gpio_o[13:8] (0x2A pass, 0x15 fail).
//   3. JTAG: IDCODE, DTMCS, halt, abstract register read / write, program buffer, system bus access, resume.
// Loopbacks: uart_rx = uart_tx, spi_miso = spi_mosi, gpio_i[3] = gpio_o[0], I2C pull-ups, no slave.
// Output: one PASS line, or FAIL lines.
`default_nettype none

module opensky_risc_top_tb;
    logic clk = 1'b0, reset = 1'b1;
    logic boot_sel = 1'b1;
    always #10 clk = !clk;                 // 50 MHz

    logic tck = 1'b0, tms = 1'b1, tdi = 1'b0;
    wire  tdo, tdo_oe;
    wire  uart_tx, spi_sck, spi_mosi, i2c_scl_oe, i2c_sda_oe, qspi_sck, qspi_csn;
    wire  [3:0]  spi_csn, qspi_io_o, qspi_io_oe;
    wire  [15:0] gpio_o, gpio_oe, gpio_pu, gpio_pd;
    logic        wbs_cyc_i = 0, wbs_stb_i = 0, wbs_we_i = 0;
    logic [3:0]  wbs_sel_i = 4'hF;
    logic [31:0] wbs_adr_i = 0, wbs_dat_i = 0;
    wire         wbs_ack_o;
    wire  [31:0] wbs_dat_o;

    opensky_risc_top dut (
        .clk(clk), .reset(reset), .boot_sel(boot_sel), .dbg_disable(1'b0), .ext_irq(1'b0),
        .tck(tck), .tms(tms), .tdi(tdi), .tdo(tdo), .tdo_oe(tdo_oe),
        .uart_tx(uart_tx), .uart_rx(uart_tx),
        .spi_sck(spi_sck), .spi_mosi(spi_mosi), .spi_miso(spi_mosi), .spi_csn(spi_csn),
        .i2c_scl_i(!i2c_scl_oe), .i2c_scl_oe(i2c_scl_oe), .i2c_sda_i(!i2c_sda_oe), .i2c_sda_oe(i2c_sda_oe),
        .gpio_i({12'd0, gpio_o[0], 3'd0}), .gpio_o(gpio_o), .gpio_oe(gpio_oe), .gpio_pu(gpio_pu), .gpio_pd(gpio_pd),
        .qspi_sck(qspi_sck), .qspi_csn(qspi_csn), .qspi_io_i(qspi_io_i), .qspi_io_o(qspi_io_o), .qspi_io_oe(qspi_io_oe),
        .wbs_cyc_i(wbs_cyc_i), .wbs_stb_i(wbs_stb_i), .wbs_we_i(wbs_we_i), .wbs_sel_i(wbs_sel_i),
        .wbs_adr_i(wbs_adr_i), .wbs_dat_i(wbs_dat_i), .wbs_ack_o(wbs_ack_o), .wbs_dat_o(wbs_dat_o)
    );

    // ------------------------------------------------------------------ SPI NOR flash model
    // 0x03 read: command, 24-bit address on io0, data on io1. 0xEB quad I/O read: command
    // on io0, address on io[3:0] (6 clocks), 6 dummy clocks (2 mode + 4), data on io[3:0].
    // Mode 0: inputs sampled on the rising edge, outputs change on the falling edge.
    logic [7:0]  flash [0:65535];
    logic [3:0]  f_o = 4'd0, f_oe = 4'd0;
    wire  [3:0]  qspi_io_i;
    int          f_rise;
    logic [7:0]  f_cmd;
    logic [23:0] f_addr;
    int          f_bit;                  // data bit pointer
    int          f_ncmd = 0;
    for (genvar i = 0; i < 4; i++) begin : g_io
        assign qspi_io_i[i] = f_oe[i] ? f_o[i] : (qspi_io_oe[i] ? qspi_io_o[i] : 1'b1);
    end
    always @(posedge qspi_csn) begin f_oe = 4'd0; end
    always @(negedge qspi_csn) begin f_rise = 0; f_cmd = 0; f_addr = 0; f_bit = 0; f_ncmd++; end
    always @(posedge qspi_sck) if (!qspi_csn) begin
        if (f_rise < 8) f_cmd = {f_cmd[6:0], qspi_io_o[0]};
        else if (f_cmd == 8'h03 && f_rise < 32) f_addr = {f_addr[22:0], qspi_io_o[0]};
        else if (f_cmd == 8'hEB && f_rise < 14) f_addr = {f_addr[19:0], qspi_io_o};
        f_rise++;
    end
    always @(negedge qspi_sck) if (!qspi_csn) begin
        logic [7:0] b;
        if (f_cmd == 8'h03 && f_rise >= 32) begin
            b = flash[16'(f_addr + 24'(f_bit / 8))];
            f_o[1] = b[7 - (f_bit % 8)]; f_oe = 4'b0010; f_bit++;
        end else if (f_cmd == 8'hEB && f_rise >= 20) begin
            b = flash[16'(f_addr + 24'(f_bit / 8))];
            f_o = (f_bit % 8 == 0) ? b[7:4] : b[3:0]; f_oe = 4'b1111; f_bit += 4;
        end
    end

    int errors = 0;
    task automatic fail(input string msg);
        $display("FAIL %s (t=%0t)", msg, $time);
        errors++;
    endtask

    // ------------------------------------------------------------------ UART monitor (divisor 1: 16 clk / bit)
    string line = "";
    initial begin
        forever begin
            byte c;
            @(negedge uart_tx);
            repeat (8) @(posedge clk);                      // middle of the start bit
            for (int i = 0; i < 8; i++) begin
                repeat (16) @(posedge clk);
                c[i] = uart_tx;
            end
            repeat (16) @(posedge clk);                     // stop bit
            if ($test$plusargs("uart_raw")) $display("uart raw %02h t=%0t", c, $time);
            if (c == 8'h0a) begin
                $display("uart: %s", line);
                line = "";
            end else line = {line, string'(c)};
        end
    end

    // ------------------------------------------------------------------ Wishbone master
    task automatic wb_write(input logic [31:0] a, input logic [31:0] d);
        @(posedge clk);
        wbs_adr_i <= a; wbs_dat_i <= d; wbs_we_i <= 1; wbs_cyc_i <= 1; wbs_stb_i <= 1;
        do @(posedge clk); while (!wbs_ack_o);
        wbs_cyc_i <= 0; wbs_stb_i <= 0; wbs_we_i <= 0;
    endtask
    task automatic wb_read(input logic [31:0] a, output logic [31:0] d);
        @(posedge clk);
        wbs_adr_i <= a; wbs_we_i <= 0; wbs_cyc_i <= 1; wbs_stb_i <= 1;
        do @(posedge clk); while (!wbs_ack_o);
        d = wbs_dat_o;
        wbs_cyc_i <= 0; wbs_stb_i <= 0;
    endtask

    // ------------------------------------------------------------------ JTAG (10 MHz)
    task automatic tck_cycle(input logic tms_v, input logic tdi_v, output logic tdo_v);
        tms = tms_v; tdi = tdi_v;
        #50; tdo_v = tdo; tck = 1'b1;
        #50; tck = 1'b0;
    endtask
    task automatic tap_reset();
        logic x;
        repeat (6) tck_cycle(1'b1, 1'b0, x);
        tck_cycle(1'b0, 1'b0, x);
    endtask
    task automatic idle(input int n);
        logic x;
        repeat (n) tck_cycle(1'b0, 1'b0, x);
    endtask
    task automatic shift_ir(input logic [4:0] v);
        logic x;
        tck_cycle(1, 0, x); tck_cycle(1, 0, x); tck_cycle(0, 0, x); tck_cycle(0, 0, x);
        for (int i = 0; i < 5; i++) tck_cycle(i == 4, v[i], x);
        tck_cycle(1, 0, x); tck_cycle(0, 0, x);
    endtask
    task automatic shift_dr(input int n, input logic [40:0] v, output logic [40:0] o);
        logic x;
        o = '0;
        tck_cycle(1, 0, x); tck_cycle(0, 0, x); tck_cycle(0, 0, x);
        for (int i = 0; i < n; i++) begin
            tck_cycle(i == n - 1, v[i], x);
            o[i] = x;
        end
        tck_cycle(1, 0, x); tck_cycle(0, 0, x);
    endtask

    // DMI access with busy retry; returns the read data
    task automatic dmi(input logic [6:0] a, input logic [31:0] d, input logic [1:0] op, output logic [31:0] rd);
        logic [40:0] o;
        int tries = 0;
        forever begin
            shift_dr(41, {a, d, op}, o);
            idle(8);
            shift_dr(41, {a, 32'd0, 2'b00}, o);
            if (o[1:0] == 2'b00) break;
            // busy: clear the sticky error (dtmcs.dmireset) and retry with more idle time
            shift_ir(5'h10); shift_dr(32, 41'h1_0000, o); shift_ir(5'h11);
            idle(32);
            if (++tries == 5) begin fail("DMI stays busy"); break; end
        end
        rd = o[33:2];
    endtask
    task automatic dmi_wr(input logic [6:0] a, input logic [31:0] d);
        logic [31:0] x;
        dmi(a, d, 2'b10, x);
    endtask
    task automatic dmi_rd(input logic [6:0] a, output logic [31:0] d);
        dmi(a, 32'd0, 2'b01, d);
    endtask
    task automatic abs_wait(input string what);
        logic [31:0] cs;
        int n = 0;
        do begin dmi_rd(7'h16, cs); n++; end while (cs[12] && n < 50);
        if (cs[12] || cs[10:8] != 3'd0) fail($sformatf("%s: abstractcs=%08h", what, cs));
        if (cs[10:8] != 3'd0) dmi_wr(7'h16, 32'h0000_0700);
    endtask
    task automatic sba_wait(input string what);
        logic [31:0] cs;
        int n = 0;
        do begin dmi_rd(7'h38, cs); n++; end while (cs[21] && n < 50);
        if (cs[21] || cs[14:12] != 3'd0 || cs[22]) fail($sformatf("%s: sbcs=%08h", what, cs));
    endtask

    // ------------------------------------------------------------------ test sequence
    logic [31:0] prog [0:2047];
    int unsigned nwords;
    initial begin
        logic [31:0] d;
        logic [40:0] o;
        if (!$value$plusargs("nwords=%d", nwords)) nwords = 0;
        $readmemh("prog.hex", prog);
        if ($test$plusargs("xip")) begin
            boot_sel = 1'b0;
            for (int i = 0; i < 16384; i++) {flash[4*i+3], flash[4*i+2], flash[4*i+1], flash[4*i]} = (i < nwords) ? prog[i] : 32'hFFFF_FFFF;
        end
        repeat (10) @(posedge clk);
        reset <= 1'b0;
        tap_reset();
        if (!$test$plusargs("xip")) begin

        // ---- 1. Wishbone loader
        repeat (50) @(posedge clk);
        wb_write(32'h3000_0000, 32'd1);                     // CTRL.hold
        wb_read(32'h3000_0004, d);
        repeat (4) @(posedge clk);
        wb_read(32'h3000_0004, d);
        if (!d[0]) fail($sformatf("STATUS.core_reset not set while held: %08h", d));
        wb_write(32'h3000_0008, 32'd0);                     // ITCM_ADDR
        for (int i = 0; i < nwords; i++) wb_write(32'h3000_000C, prog[i]);
        wb_write(32'h3000_0008, 32'd0);
        for (int i = 0; i < 16; i++) begin
            wb_read(32'h3000_000C, d);
            if (d !== prog[i]) fail($sformatf("ITCM readback word %0d: %08h exp %08h", i, d, prog[i]));
        end
        wb_write(32'h3000_0000, 32'd0);                     // release the core
        $display("info: %0d words loaded through Wishbone, core released at %0t", nwords, $time);
        end

        // ---- 2. program
        begin
            int n = 0;
            while (gpio_o[13:8] != 6'h2A && gpio_o[13:8] != 6'h15 && n < 3_000_000) begin @(posedge clk); n++; end
            if (gpio_o[13:8] == 6'h2A)      $display("info: program passed after %0d cycles", n);
            else if (gpio_o[13:8] == 6'h15) fail($sformatf("program check %0d failed", gpio_o[7:0]));
            else                            fail("program timeout");
        end

        // ---- 3. JTAG debug
        shift_ir(5'h01); shift_dr(32, 41'd0, o);
        if (o[31:0] != 32'h1000_0001) fail($sformatf("IDCODE %08h", o[31:0]));
        shift_ir(5'h10); shift_dr(32, 41'd0, o);
        if (o[3:0] != 4'd1 || o[9:4] != 6'd7) fail($sformatf("DTMCS %08h", o[31:0]));
        shift_ir(5'h11);
        dmi_wr(7'h10, 32'h0000_0001);                       // dmactive
        dmi_wr(7'h10, 32'h8000_0001);                       // haltreq
        begin
            int n = 0;
            do begin dmi_rd(7'h11, d); n++; end while (!d[9] && n < 20);
            if (!d[9]) fail($sformatf("hart did not halt: dmstatus %08h", d));
        end
        dmi_wr(7'h10, 32'h0000_0001);
        // read sp
        dmi_wr(7'h17, (32'd2 << 20) | (32'd1 << 17) | 32'h1002); abs_wait("read sp");
        dmi_rd(7'h04, d);
        if (d < 32'h2000_0000 || d > 32'h2000_2000) fail($sformatf("sp %08h", d));
        // read dpc
        dmi_wr(7'h17, (32'd2 << 20) | (32'd1 << 17) | 32'h07b1); abs_wait("read dpc");
        dmi_rd(7'h04, d);
        if (!(d >= 32'h1000_0000 && d < 32'h1000_2000) && !(d >= 32'h8000_0000 && d < 32'h8100_0000)) fail($sformatf("dpc %08h", d));
        // write x5 = 10, run addi x5, x5, 1 from the program buffer, read x5
        dmi_wr(7'h04, 32'd10);
        dmi_wr(7'h17, (32'd2 << 20) | (32'd1 << 17) | (32'd1 << 16) | 32'h1005); abs_wait("write x5");
        dmi_wr(7'h20, 32'h0012_8293);
        dmi_wr(7'h21, 32'h0010_0073);
        dmi_wr(7'h17, (32'd2 << 20) | (32'd1 << 18)); abs_wait("progbuf");
        dmi_wr(7'h17, (32'd2 << 20) | (32'd1 << 17) | 32'h1005); abs_wait("read x5");
        dmi_rd(7'h04, d);
        if (d != 32'd11) fail($sformatf("x5 after progbuf %0d, exp 11", d));
        // system bus: read the first program word, write + read back DTCM
        dmi_wr(7'h38, (32'd2 << 17) | (32'd1 << 20));
        dmi_wr(7'h39, 32'h1000_0000); sba_wait("sba read itcm");
        dmi_rd(7'h3C, d);
        if (!$test$plusargs("xip") && d != prog[0]) fail($sformatf("SBA read %08h exp %08h", d, prog[0]));
        dmi_wr(7'h38, (32'd2 << 17));
        dmi_wr(7'h39, 32'h2000_1000);
        dmi_wr(7'h3C, 32'hCAFE_F00D); sba_wait("sba write dtcm");
        dmi_wr(7'h38, (32'd2 << 17) | (32'd1 << 20));
        dmi_wr(7'h39, 32'h2000_1000); sba_wait("sba read dtcm");
        dmi_rd(7'h3C, d);
        if (d != 32'hCAFE_F00D) fail($sformatf("SBA DTCM readback %08h", d));
        dmi_wr(7'h39, 32'h3000_0000); begin                 // unmapped: bus error
            logic [31:0] cs;
            int n = 0;
            do begin dmi_rd(7'h38, cs); n++; end while (cs[21] && n < 50);
            if (cs[14:12] != 3'd2) fail($sformatf("SBA unmapped: sberror %0d exp 2", cs[14:12]));
            dmi_wr(7'h38, 32'h0000_7000);
        end
        // resume
        dmi_wr(7'h10, 32'h4000_0001);
        begin
            int n = 0;
            do begin dmi_rd(7'h11, d); n++; end while (!(d[11] && d[17]) && n < 20);
            if (!(d[11] && d[17])) fail($sformatf("hart did not resume: dmstatus %08h", d));
        end
        $display("info: JTAG debug sequence done at %0t", $time);

        $display("info: %0d flash commands", f_ncmd);
        if (errors == 0) $display("PASS opensky_risc_top system test");
        $finish;
    end

    initial begin
        #200ms;
        $display("FAIL watchdog timeout");
        $finish;
    end
endmodule

`default_nettype wire
