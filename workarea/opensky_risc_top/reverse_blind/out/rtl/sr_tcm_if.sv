// SR-E1 TCM macro interface: one 8 KB memory built from 8 sky130 1 KB SRAM
// macros (256 x 32, 1rw + 1r). Address bits [10:8] select the macro; csb is
// asserted only for the selected macro on a real access.
// P3 timing: the macros drive dout after the falling clock edge (half a cycle
// left) and sit at the die edge; the read data is registered here, next to the
// macros (mux on the registered select, then a flop), so it returns two cycles
// after the access instead of one.
`default_nettype none

module sr_tcm_if (
    input  wire logic             clk,
    // port 0: read / write
    input  wire logic             p0_en,
    input  wire logic             p0_we,
    input  wire logic [3:0]       p0_be,
    input  wire logic [10:0]      p0_addr,      // word address
    input  wire logic [31:0]      p0_wdata,
    output logic [31:0]           p0_rdata,
    // port 1: read
    input  wire logic             p1_en,
    input  wire logic [10:0]      p1_addr,
    output logic [31:0]           p1_rdata,
    // macro pins (shared address / data, one chip select per macro)
    output logic [7:0]            m_csb0,
    output logic                  m_web0,
    output logic [3:0]            m_wmask0,
    output logic [7:0]            m_addr0,
    output logic [31:0]           m_din0,
    input  wire logic [7:0][31:0] m_dout0,
    output logic [7:0]            m_csb1,
    output logic [7:0]            m_addr1,
    input  wire logic [7:0][31:0] m_dout1
);
    logic [2:0] sel0_q, sel1_q;

    always_comb begin
        m_csb0 = 8'hFF;
        m_csb1 = 8'hFF;
        if (p0_en) m_csb0[p0_addr[10:8]] = 1'b0;
        if (p1_en) m_csb1[p1_addr[10:8]] = 1'b0;
    end
    assign m_web0   = !p0_we;
    assign m_wmask0 = p0_be;
    assign m_addr0  = p0_addr[7:0];
    assign m_din0   = p0_wdata;
    assign m_addr1  = p1_addr[7:0];

    always_ff @(posedge clk) begin
        if (p0_en) sel0_q <= p0_addr[10:8];
        if (p1_en) sel1_q <= p1_addr[10:8];
    end

    always_ff @(posedge clk) begin
        p0_rdata <= m_dout0[sel0_q];
        p1_rdata <= m_dout1[sel1_q];
    end
endmodule

`default_nettype wire
