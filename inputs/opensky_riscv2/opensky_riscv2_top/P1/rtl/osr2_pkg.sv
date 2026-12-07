// osr2_pkg — opensky_riscv2 glue package: the OBI / APB bus types every glue block shares
// (pulp_obi default OBI configuration: 32-bit address / data, 1-bit ID, no rready; pulp_apb
// APB4 request / response structs) and the memory map of uarch.md section 3.
`default_nettype none
`include "obi/typedef.svh"
`include "apb/typedef.svh"

package osr2_pkg;

    // ── OBI (pulp_obi ObiDefaultConfig) ──
    localparam obi_pkg::obi_cfg_t ObiCfg = obi_pkg::ObiDefaultConfig;
    `OBI_TYPEDEF_DEFAULT_ALL(osr2_obi, ObiCfg)

    // ── APB4 (pulp_apb typedef) ──
    typedef logic [31:0] apb_addr_t;
    typedef logic [31:0] apb_data_t;
    typedef logic [3:0]  apb_strb_t;
    `APB_TYPEDEF_ALL(osr2_apb, apb_addr_t, apb_data_t, apb_strb_t)

    // ── crossbar address rule (addr_decode: start inclusive, end exclusive) ──
    typedef struct packed {
        int unsigned idx;
        logic [31:0] start_addr;
        logic [31:0] end_addr;
    } xbar_rule_t;

    // crossbar masters (subordinate ports of obi_xbar)
    localparam int unsigned XbarMInstr = 0;     // Ibex instruction (non-ITCM fetches)
    localparam int unsigned XbarMData  = 1;     // Ibex data
    localparam int unsigned XbarMSba   = 2;     // dm_top system-bus access
    localparam int unsigned XbarNumM   = 3;

    // crossbar slaves (manager ports of obi_xbar)
    localparam int unsigned XbarSDm     = 0;    // 0x0000_0000 debug module
    localparam int unsigned XbarSRom    = 1;    // 0x0001_0000 boot ROM
    localparam int unsigned XbarSItcm   = 2;    // 0x1000_0000 ITCM data port (p0)
    localparam int unsigned XbarSDtcm   = 3;    // 0x2000_0000 DTCM
    localparam int unsigned XbarSPeriph = 4;    // CLINT / PLIC / peripherals
    localparam int unsigned XbarSXip    = 5;    // 0x8000_0000 QSPI XIP
    localparam int unsigned XbarSErr    = 6;    // default: OBI error (obi_err_sbr)
    localparam int unsigned XbarNumS    = 7;

    localparam int unsigned XbarNumRules = 8;
    localparam xbar_rule_t [XbarNumRules-1:0] XbarAddrMap = '{
        '{idx: XbarSXip,    start_addr: 32'h8000_0000, end_addr: 32'h8100_0000}, // 16 MB XIP
        '{idx: XbarSPeriph, start_addr: 32'h4000_0000, end_addr: 32'h4000_8000}, // 8 x 4 KB periph
        '{idx: XbarSDtcm,   start_addr: 32'h2000_0000, end_addr: 32'h2000_2000}, // 8 KB DTCM
        '{idx: XbarSItcm,   start_addr: 32'h1000_0000, end_addr: 32'h1000_2000}, // 8 KB ITCM
        '{idx: XbarSPeriph, start_addr: 32'h0C00_0000, end_addr: 32'h0C40_0000}, // 4 MB PLIC
        '{idx: XbarSPeriph, start_addr: 32'h0200_0000, end_addr: 32'h0201_0000}, // 64 KB CLINT
        '{idx: XbarSRom,    start_addr: 32'h0001_0000, end_addr: 32'h0001_1000}, // 4 KB boot ROM
        '{idx: XbarSDm,     start_addr: 32'h0000_0000, end_addr: 32'h0000_1000}  // 4 KB debug mod.
    };

    // ITCM window (instruction fetches to it bypass the crossbar: ITCM port p1)
    localparam logic [31:0] ItcmBase = 32'h1000_0000;
    localparam logic [31:0] ItcmMask = 32'hFFFF_E000;   // 8 KB

    // core configuration (uarch.md sections 3 / 7)
    localparam logic [31:0] BootAddr    = 32'h0001_0000;  // Ibex: reset PC = BootAddr + 0x80
    localparam logic [31:0] JtagIdcode  = 32'h1000_0001;  // as opensky_risc_top

endpackage

`default_nettype wire
