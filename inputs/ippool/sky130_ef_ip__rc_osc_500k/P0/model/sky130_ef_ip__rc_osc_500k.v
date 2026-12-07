// sky130_ef_ip__rc_osc_500k — CBflow behavioural model (CBflow-authored, Apache-2.0)
// Written from the upstream README / pinout: 500 kHz nominal current-starved ring
// oscillator; dout toggles while ena = 1 and the supplies are up, else 0.
// Functional only: no frequency variation, no start-up time, no supply levels.
`timescale 1ns / 1ps
module sky130_ef_ip__rc_osc_500k (
    inout  wire avdd,   // 3.3 V analog supply
    inout  wire avss,
    inout  wire dvss,
    inout  wire dvdd,   // 1.8 V digital supply
    input  wire ena,    // enable (1.8 V domain)
    output reg  dout    // 500 kHz nominal
);
    parameter real HALF_PERIOD_NS = 1000.0;
    initial dout = 1'b0;
    always begin
        #(HALF_PERIOD_NS);
        if (ena === 1'b1 && avdd !== 1'b0 && dvdd !== 1'b0) dout = ~dout;
        else dout = 1'b0;
    end
endmodule
