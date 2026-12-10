`timescale 1ns/1ps
module rev_regtb;
  logic clk;
  logic reset;
  logic req_val;
  logic req_rdy;
  logic [31:0] req_msg;
  logic resp_val;
  logic resp_rdy;
  logic [15:0] resp_msg;
  logic s_apb_psel;
  logic s_apb_penable;
  logic s_apb_pwrite;
  logic [2:0] s_apb_pprot;
  logic [5:0] s_apb_paddr;
  logic [31:0] s_apb_pwdata;
  logic [3:0] s_apb_pstrb;
  logic s_apb_pready;
  logic [31:0] s_apb_prdata;
  logic s_apb_pslverr;
  logic irq;
  gcd dut (.clk(clk), .reset(reset), .req_val(req_val), .req_rdy(req_rdy), .req_msg(req_msg), .resp_val(resp_val), .resp_rdy(resp_rdy), .resp_msg(resp_msg), .s_apb_psel(s_apb_psel), .s_apb_penable(s_apb_penable), .s_apb_pwrite(s_apb_pwrite), .s_apb_pprot(s_apb_pprot), .s_apb_paddr(s_apb_paddr), .s_apb_pwdata(s_apb_pwdata), .s_apb_pstrb(s_apb_pstrb), .s_apb_pready(s_apb_pready), .s_apb_prdata(s_apb_prdata), .s_apb_pslverr(s_apb_pslverr), .irq(irq));
  integer errs = 0, checks = 0;
  initial clk = 0; always #5 clk = ~clk;
  task automatic apb_wr(input [5:0] a, input [31:0] d); begin
    @(posedge clk); s_apb_psel <= 1; s_apb_penable <= 0; s_apb_pwrite <= 1; s_apb_paddr <= a; s_apb_pwdata <= d; s_apb_pstrb <= '1;
    @(posedge clk); s_apb_penable <= 1; do @(posedge clk); while (!s_apb_pready);
    s_apb_psel <= 0; s_apb_penable <= 0; s_apb_pwrite <= 0; end endtask
  task automatic apb_rd(input [5:0] a, output [31:0] d); begin
    @(posedge clk); s_apb_psel <= 1; s_apb_penable <= 0; s_apb_pwrite <= 0; s_apb_paddr <= a;
    @(posedge clk); s_apb_penable <= 1; do @(posedge clk); while (!s_apb_pready); d = s_apb_prdata;
    s_apb_psel <= 0; s_apb_penable <= 0; end endtask
  logic [31:0] rd;
  initial begin
    req_val = 0;
    req_msg = 0;
    resp_rdy = 0;
    s_apb_psel = 0;
    s_apb_penable = 0;
    s_apb_pwrite = 0;
    s_apb_pprot = 0;
    s_apb_paddr = 0;
    s_apb_pwdata = 0;
    s_apb_pstrb = 0;
    reset = 1; repeat (8) @(posedge clk); reset = 0; repeat (4) @(posedge clk);
    apb_rd(6'h0, rd); checks++; if ((rd & 32'h1) !== 32'h0) begin errs++; $display("REGFAIL reset gcd_regs.CTRL @0x0: read %h expected 0 (mask 1)", rd); end else $display("REGPASS reset gcd_regs.CTRL @0x0");
    apb_wr(6'h0, 32'h1); apb_rd(6'h0, rd); checks++; if ((rd & 32'h1) !== 32'h1) begin errs++; $display("REGFAIL rw gcd_regs.CTRL @0x0: read %h wrote 1 (mask 1)", rd); end else $display("REGPASS rw gcd_regs.CTRL @0x0");
    apb_rd(6'h4, rd); checks++; if ((rd & 32'h4) !== 32'h0) begin errs++; $display("REGFAIL reset gcd_regs.STATUS @0x4: read %h expected 0 (mask 4)", rd); end else $display("REGPASS reset gcd_regs.STATUS @0x4");
    apb_rd(6'h18, rd); checks++; if ((rd & 32'hff) !== 32'h0) begin errs++; $display("REGFAIL reset gcd_regs.RES_ADDR @0x18: read %h expected 0 (mask ff)", rd); end else $display("REGPASS reset gcd_regs.RES_ADDR @0x18");
    apb_wr(6'h18, 32'ha5); apb_rd(6'h18, rd); checks++; if ((rd & 32'hff) !== 32'ha5) begin errs++; $display("REGFAIL rw gcd_regs.RES_ADDR @0x18: read %h wrote a5 (mask ff)", rd); end else $display("REGPASS rw gcd_regs.RES_ADDR @0x18");
    $display("REGTB checks=%0d errors=%0d", checks, errs); $finish; end
  initial begin #5000000; $display("REGTB timeout"); $finish; end
endmodule
