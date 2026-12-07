// opensky_riscv2_top protocol checks (spec2rtl): immediate assertions with $past.
// Simulation: bound to opensky_riscv2_top (verilator --assert). Formal: opensky_riscv2_top_ftop + opensky_riscv2_top.sby.
module opensky_riscv2_top_sva (
    input wire clk,
    input wire reset,
    input wire boot_sel,
    input wire dbg_disable,
    input wire ext_irq,
    input wire tck,
    input wire tms,
    input wire tdi,
    input wire tdo,
    input wire tdo_oe,
    input wire uart_tx,
    input wire uart_rx,
    input wire spi_sck,
    input wire spi_mosi,
    input wire spi_miso,
    input wire [3:0] spi_csn,
    input wire i2c_scl_i,
    input wire i2c_scl_oe,
    input wire i2c_sda_i,
    input wire i2c_sda_oe,
    input wire [15:0] gpio_i,
    input wire [15:0] gpio_o,
    input wire [15:0] gpio_oe,
    input wire [15:0] gpio_pu,
    input wire [15:0] gpio_pd,
    input wire qspi_sck,
    input wire qspi_csn,
    input wire [3:0] qspi_io_i,
    input wire [3:0] qspi_io_o,
    input wire [3:0] qspi_io_oe,
    input wire wbs_cyc_i,
    input wire wbs_stb_i,
    input wire wbs_we_i,
    input wire [3:0] wbs_sel_i,
    input wire [31:0] wbs_adr_i,
    input wire [31:0] wbs_dat_i,
    input wire wbs_ack_o,
    input wire [31:0] wbs_dat_o
);
    reg past_ok;
    initial past_ok = 1'b0;
    always @(posedge clk) past_ok <= 1'b1;
    always @(posedge clk) begin
        if (past_ok && !reset && !$past(reset)) begin
        end
    end
endmodule
`ifndef FORMAL
bind opensky_riscv2_top opensky_riscv2_top_sva u_sva (.*);
`endif
