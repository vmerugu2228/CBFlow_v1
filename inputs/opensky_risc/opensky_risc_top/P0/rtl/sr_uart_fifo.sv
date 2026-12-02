// sr_uart_fifo — 8 x 8 synchronous FIFO of sr_uart (TX and RX).
// deep = 1: 8 entries; deep = 0: one entry (16550 holding register mode).
// A push when full and a pop when empty are ignored. rdata = oldest entry
// (combinational). clr empties the FIFO and wins over push / pop.
`default_nettype none
module sr_uart_fifo (
    input  wire        clk,
    input  wire        rst,
    input  wire        clr,
    input  wire        deep,
    input  wire        push,
    input  wire [7:0]  wdata,
    input  wire        pop,
    output wire [7:0]  rdata,
    output wire        empty,
    output wire        full,
    output wire [3:0]  level
);
    logic [7:0] mem [8];
    logic [2:0] wptr, rptr;
    logic [3:0] count;

    assign empty = (count == 4'd0);
    assign full  = deep ? (count == 4'd8) : (count != 4'd0);
    assign level = count;
    assign rdata = mem[rptr];

    wire do_push = push & ~full;
    wire do_pop  = pop  & ~empty;

    always_ff @(posedge clk) begin
        if (rst || clr) begin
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
