// osr2_clkgen — opensky_riscv2 clock sources (uarch.md section 5, sysctrl CLKCTRL / DLL_*).
//   clk_core = clk pin (clk_sel = 0, reset default) or DLL clockp[0] / CORE_DIV (clk_sel = 1),
//              switched by the glitch-free mux (common_cells clk_mux_glitch_free, u_clkmux);
//   DLL      = caravel digital_pll (u_dll, hard IP): f = DLL_DIV x f_clk (reference = clk pin),
//              or a free-running DCO (dll_dco, trim);
//   divider  = common_cells clk_int_div (u_clkdiv) on the DLL clock, divider = CORE_DIV (1..15);
//   clk_aon  = 16 MHz RC oscillator (u_rcosc, hard IP), enable = sysctrl RCOSC_EN (reset 1).
// CDC: core_div (quasi-static, written before the switch) is synchronised into the DLL domain
// per bit and handed to clk_int_div through its valid / ready port; clk_sel goes to the mux's own
// synchronisers. clk_ok: clk_sel has been stable for 31 clk_core edges (the mux switch takes
// 2 edges of the old and 2 of the new clock; clk_core has no edges in between), so software
// enables the DLL, waits, sets clk_sel and polls CLKCTRL.clk_ok.
// Supply pins of the RC oscillator are connected to supply nets named after their UPF domains
// (PD_ANA 3.3 V VDDA / VSSA, PD_SRE2 1.8 V VPWR / VGND); the PDN connects the real supplies.
`default_nettype none

module osr2_clkgen (
    input  wire         clk_i,          // clk pin
    input  wire         por_ni,         // power-on reset, asynchronous (simple_por porb_l)
    input  wire         rst_core_ni,    // por synchronised to clk_core (clk_ok logic)
    input  wire         clk_sel_i,      // sysctrl CLKCTRL.clk_sel (clk_core domain)
    input  wire         dll_en_i,
    input  wire         dll_dco_i,
    input  wire  [4:0]  dll_div_i,
    input  wire  [25:0] dll_trim_i,
    input  wire  [3:0]  core_div_i,
    input  wire         rcosc_en_i,
    output logic        clk_core_o,
    output logic        clk_aon_o,
    output logic        clk_ok_o        // clk_core domain
);
    // ── DLL (digital_pll) ──
    logic [1:0] dll_clockp;
    logic       clk_dll;
    digital_pll u_dll (
        .resetb   (por_ni),
        .enable   (dll_en_i),
        .osc      (clk_i),
        .div      (dll_div_i),
        .dco      (dll_dco_i),
        .ext_trim (dll_trim_i),
        .clockp   (dll_clockp)
    );
    assign clk_dll = dll_clockp[0];

    // DLL-domain reset: por and DLL enable, released synchronously to the DLL clock
    logic rst_dll_n, rst_dll_init_n;
    rstgen u_dll_rst (
        .clk_i       (clk_dll),
        .rst_ni      (por_ni & dll_en_i),
        .test_mode_i (1'b0),
        .rst_no      (rst_dll_n),
        .init_no     (rst_dll_init_n)
    );

    // core_div -> DLL domain (quasi-static), then the divider's valid / ready handshake
    logic [3:0] core_div_s, div_q;
    logic       div_valid, div_ready;
    for (genvar b = 0; b < 4; b++) begin : g_div_sync
        sync #(.STAGES(2), .ResetValue(b == 2)) u_sync (      // reset value 4 = CLKCTRL reset
            .clk_i    (clk_dll),
            .rst_ni   (rst_dll_n),
            .serial_i (core_div_i[b]),
            .serial_o (core_div_s[b])
        );
    end
    always_ff @(posedge clk_dll or negedge rst_dll_n) begin
        if (!rst_dll_n)                  div_q <= 4'd4;
        else if (div_valid && div_ready) div_q <= core_div_s;
    end
    assign div_valid = (core_div_s != div_q);

    logic       clk_div;
    logic [3:0] div_count;
    clk_int_div #(
        .DIV_VALUE_WIDTH       (4),
        .DEFAULT_DIV_VALUE     (4),
        .ENABLE_CLOCK_IN_RESET (1'b0)
    ) u_clkdiv (
        .clk_i          (clk_dll),
        .rst_ni         (rst_dll_n),
        .en_i           (1'b1),
        .test_mode_en_i (1'b0),
        .div_i          (core_div_s),
        .div_valid_i    (div_valid),
        .div_ready_o    (div_ready),
        .clk_o          (clk_div),
        .cycl_count_o   (div_count)
    );

    // ── glitch-free core clock mux: input 0 = clk pin, 1 = DLL / CORE_DIV ──
    clk_mux_glitch_free #(
        .NUM_INPUTS         (2),
        .NUM_SYNC_STAGES    (2),
        .CLOCK_DURING_RESET (1'b1)
    ) u_clkmux (
        .clks_i       ({clk_div, clk_i}),
        .test_clk_i   (1'b0),
        .test_en_i    (1'b0),
        .async_rstn_i (por_ni),
        .async_sel_i  (clk_sel_i),
        .clk_o        (clk_core_o)
    );

    // ── clock switch done (clk_core domain) ──
    logic       sel_q;
    logic [4:0] stable_q;
    always_ff @(posedge clk_core_o or negedge rst_core_ni) begin
        if (!rst_core_ni) begin
            sel_q    <= 1'b0;
            stable_q <= 5'd31;
        end else if (clk_sel_i != sel_q) begin
            sel_q    <= clk_sel_i;
            stable_q <= 5'd0;
        end else if (stable_q != 5'd31) begin
            stable_q <= stable_q + 5'd1;
        end
    end
    assign clk_ok_o = (stable_q == 5'd31) && (clk_sel_i == sel_q);

    // ── always-on RC oscillator ──
    // supply nets (named for the UPF domains, driven by the PDN, not by RTL; yosys-slang
    // does not accept supply0 / supply1 declarations)
    wire pd_ana_vdda;                 // PD_ANA 3.3 V
    wire pd_ana_vssa;
    wire pd_sre2_vpwr;                // PD_SRE2 1.8 V
    wire pd_sre2_vgnd;
    logic rcosc_dout;
    sky130_ef_ip__rc_osc_16M u_rcosc (
        .avdd (pd_ana_vdda),
        .avss (pd_ana_vssa),
        .dvss (pd_sre2_vgnd),
        .dvdd (pd_sre2_vpwr),
        .ena  (rcosc_en_i),
        .dout (rcosc_dout)
    );
    assign clk_aon_o = rcosc_dout;

    logic unused_clkgen;
    assign unused_clkgen = ^{dll_clockp[1], rst_dll_init_n, div_count};
endmodule

`default_nettype wire
