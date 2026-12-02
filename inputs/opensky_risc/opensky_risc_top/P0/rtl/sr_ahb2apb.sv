// SR-E1 AHB-Lite to APB4 bridge: one APB master port; the top decodes PSEL per
// peripheral from PADDR and muxes PRDATA / PREADY / PSLVERR back.
//   AHB address phase -> SETUP (psel) -> ACCESS (penable, until pready) ; error = 2-cycle HRESP
`default_nettype none

module sr_ahb2apb (
    input  wire logic        clk,
    input  wire logic        rst,
    // AHB-Lite slave
    input  wire logic        hsel,
    input  wire logic        hready,       // bus HREADY (address phase accepted)
    input  wire logic [31:0] haddr,
    input  wire logic        hwrite,
    input  wire logic [2:0]  hsize,
    input  wire logic [1:0]  htrans,
    input  wire logic [31:0] hwdata,
    output logic [31:0]      hrdata,
    output logic             hreadyout,
    output logic             hresp,
    // APB4 master
    output logic             psel,
    output logic             penable,
    output logic [31:0]      paddr,
    output logic             pwrite,
    output logic [31:0]      pwdata,
    output logic [3:0]       pstrb,
    output logic [2:0]       pprot,
    input  wire logic [31:0] prdata,
    input  wire logic        pready,
    input  wire logic        pslverr
);
    typedef enum logic [1:0] {B_IDLE, B_SETUP, B_ACCESS, B_ERR} state_e;
    state_e      state_q;
    logic [31:2] addr_q;
    logic        write_q;
    logic [3:0]  strb_q;

    always_ff @(posedge clk) begin
        if (rst) begin
            state_q <= B_IDLE;
            addr_q  <= 30'd0;
            write_q <= 1'b0;
            strb_q  <= 4'd0;
        end else begin
            unique case (state_q)
                B_IDLE: if (hsel && hready && htrans[1]) begin
                    addr_q  <= haddr[31:2];
                    write_q <= hwrite;
                    unique case (hsize[1:0])
                        2'b00:   strb_q <= 4'b0001 << haddr[1:0];
                        2'b01:   strb_q <= haddr[1] ? 4'b1100 : 4'b0011;
                        default: strb_q <= 4'b1111;
                    endcase
                    state_q <= B_SETUP;
                end
                B_SETUP:  state_q <= B_ACCESS;
                B_ACCESS: if (pready) state_q <= pslverr ? B_ERR : B_IDLE;
                default:  state_q <= B_IDLE;       // B_ERR: second cycle of the error response
            endcase
        end
    end

    assign psel    = (state_q == B_SETUP) || (state_q == B_ACCESS);
    assign penable = (state_q == B_ACCESS);
    assign paddr   = {addr_q, 2'b00};          // word aligned: byte lanes are on pstrb
    assign pwrite  = write_q;
    assign pwdata  = hwdata;                       // held by the master through the data phase
    assign pstrb   = write_q ? strb_q : 4'b0000;
    assign pprot   = 3'b001;

    assign hrdata    = prdata;
    assign hreadyout = (state_q == B_IDLE) || (state_q == B_ERR) || ((state_q == B_ACCESS) && pready
        && !pslverr);
    assign hresp     = (state_q == B_ERR) || ((state_q == B_ACCESS) && pready && pslverr);
    // at most word transfers; SEQ and NONSEQ are handled alike
    logic unused_ahb;
    assign unused_ahb = ^{hsize[2], htrans[0]};
endmodule

`default_nettype wire
