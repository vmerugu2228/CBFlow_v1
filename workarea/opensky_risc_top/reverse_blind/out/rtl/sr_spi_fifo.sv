// sr_spi_fifo — 8 x 32 synchronous FIFO of sr_spi (TX and RX).
// A push when full and a pop when empty are ignored. rdata = oldest entry
// (combinational).
`default_nettype none
module sr_spi_fifo (
    input  wire         clk,
    input  wire         rst,
    input  wire         push,
    input  wire [31:0]  wdata,
    input  wire         pop,
    output wire [31:0]  rdata,
    output wire         empty,
    output wire         full
);
    logic [31:0] mem [8];
    logic [2:0]  wptr, rptr;
    logic [3:0]  count;

    assign empty = (count == 4'd0);
    assign full  = (count == 4'd8);
    assign rdata = mem[rptr];

    wire do_push = push & ~full;
    wire do_pop  = pop  & ~empty;

    always_ff @(posedge clk) begin
        if (rst) begin
            wptr  <= 3'd0;
            rptr  <= 3'd0;
            count <= 4'd0;
        end else begin
            if (do_push) wptr <= wptr + 3'd1;
            if (do_pop)  rptr <= rptr + 3'd1;
            if (do_push && !do_pop)      count <= count + 4'd1;
            else if (do_pop && !do_push) count <= count - 4'd1;
        end
    end

    always_ff @(posedge clk) begin
        if (do_push) mem[wptr] <= wdata;
    end
endmodule
`default_nettype wire
