// SR-E1 system bus: address decode for the core's fetch / fast-read / data
// ports and the debug system-bus access port, the native TCM ports, and one
// AHB-Lite master (one transfer at a time; priority data > debug > fetch) with
// the slave response mux. Illegal or unmapped accesses get an error response
// without touching the bus.
//
// AHB slaves: 0 debug module (0x0000_0000, debug mode only), 1 boot ROM
// (0x0001_0000, read / execute), 2 APB bridge (CLINT 0x0200_0000, PLIC
// 0x0C00_0000, peripherals 0x4000_0000 - 0x4000_6FFF), 3 QSPI XIP (0x8000_0000,
// 16 MB, read / execute).
`default_nettype none

module sr_bus #(
    parameter bit TCM_WAIT = 1'b0          // 1 = TCM loads take the data port (one wait state)
) (
    input  wire logic        clk,
    input  wire logic        rst,
    input  wire logic        debug_mode,
    // the core is in reset: its in-flight AHB response is dropped
    input  wire logic        core_rst,

    // core: fetch
    input  wire logic        if_req,
    input  wire logic [31:0] if_addr,
    output logic             if_gnt,
    output logic             if_rvalid,
    output logic [31:0]      if_rdata,
    output logic             if_err,
    // core: fast read
    input  wire logic        dr_req,
    input  wire logic [31:0] dr_addr,
    output logic             dr_tcm,
    output logic [31:0]      dr_rdata,
    // core: data
    input  wire logic        dm_req,
    input  wire logic [31:0] dm_addr,
    input  wire logic        dm_we,
    input  wire logic [3:0]  dm_be,
    input  wire logic [31:0] dm_wdata,
    output logic             dm_tcm,
    output logic             dm_gnt,
    output logic             dm_rvalid,
    output logic [31:0]      dm_rdata,
    output logic             dm_err,

    // debug system-bus access
    input  wire logic        sb_req,
    input  wire logic [31:0] sb_addr,
    input  wire logic        sb_we,
    input  wire logic [3:0]  sb_be,
    input  wire logic [31:0] sb_wdata,
    output logic             sb_gnt,
    output logic             sb_rvalid,
    output logic [31:0]      sb_rdata,
    output logic             sb_err,

    // Wishbone loader: ITCM port 0 while the core is held in reset
    input  wire logic        ld_req,
    input  wire logic        ld_we,
    input  wire logic [10:0] ld_addr,
    input  wire logic [31:0] ld_wdata,

    // ITCM
    output logic             itcm_p0_en,
    output logic             itcm_p0_we,
    output logic [3:0]       itcm_p0_be,
    output logic [10:0]      itcm_p0_addr,
    output logic [31:0]      itcm_p0_wdata,
    input  wire logic [31:0] itcm_p0_rdata,
    output logic             itcm_p1_en,
    output logic [10:0]      itcm_p1_addr,
    input  wire logic [31:0] itcm_p1_rdata,
    // DTCM
    output logic             dtcm_p0_en,
    output logic             dtcm_p0_we,
    output logic [3:0]       dtcm_p0_be,
    output logic [10:0]      dtcm_p0_addr,
    output logic [31:0]      dtcm_p0_wdata,
    input  wire logic [31:0] dtcm_p0_rdata,

    // AHB-Lite master + slave responses
    output logic [31:0]      haddr,
    output logic             hwrite,
    output logic [2:0]       hsize,
    output logic [1:0]       htrans,
    output logic [31:0]      hwdata,
    output logic             hready,
    output logic [3:0]       hsel,
    input  wire logic [3:0][31:0] hrdata_s,
    input  wire logic [3:0]  hreadyout_s,
    input  wire logic [3:0]  hresp_s
);
    // ------------------------------------------------------------------ decode
    typedef enum logic [2:0] {R_NONE, R_ITCM, R_DTCM, R_DM, R_ROM, R_APB, R_XIP} region_e;

    function automatic region_e region(input logic [31:12] a);   // 4 KB granularity
        if (a[31:13] == 19'h08000)                       region = R_ITCM;   // 0x1000_0000, 8 KB
        else if (a[31:13] == 19'h10000)                  region = R_DTCM;   // 0x2000_0000, 8 KB
        else if (a[31:12] == 20'h00000)                  region = R_DM;
        else if (a[31:12] == 20'h00010)                  region = R_ROM;
        else if (a[31:16] == 16'h0200)                   region = R_APB;    // CLINT
        else if (a[31:22] == 10'h030)                    region = R_APB;    // PLIC, 4 MB
        else if (a[31:15] == 17'h08000 && a[14:12] != 3'd7) region = R_APB; // peripherals 0..6
        else if (a[31:24] == 8'h80)                      region = R_XIP;
        else                                             region = R_NONE;
    endfunction

    function automatic logic [1:0] slave_of(input region_e r);
        unique case (r)
            R_DM:    slave_of = 2'd0;
            R_ROM:   slave_of = 2'd1;
            R_APB:   slave_of = 2'd2;
            default: slave_of = 2'd3;
        endcase
    endfunction

    function automatic logic [2:0] size_of(input logic [3:0] be);
        if (be == 4'b1111)                          size_of = 3'b010;
        else if (be == 4'b0011 || be == 4'b1100)    size_of = 3'b001;
        else                                        size_of = 3'b000;
    endfunction

    region_e f_reg, r_reg, d_reg, s_reg;
    assign f_reg = region(if_addr[31:12]);
    assign r_reg = region(dr_addr[31:12]);
    assign d_reg = region(dm_addr[31:12]);
    assign s_reg = region(sb_addr[31:12]);

    logic f_tcm, f_ahb, d_is_tcm, d_ahb, s_is_tcm, s_ahb;
    assign f_tcm    = (f_reg == R_ITCM);
    assign f_ahb    = (f_reg == R_ROM) || (f_reg == R_XIP) || (f_reg == R_DM && debug_mode);
    assign d_is_tcm = (d_reg == R_ITCM) || (d_reg == R_DTCM);
    assign d_ahb    = (d_reg == R_APB) || (d_reg == R_DM && debug_mode)
                    || ((d_reg == R_ROM || d_reg == R_XIP) && !dm_we);
    assign s_is_tcm = (s_reg == R_ITCM) || (s_reg == R_DTCM);
    assign s_ahb    = (s_reg == R_APB) || ((s_reg == R_ROM || s_reg == R_XIP) && !sb_we);

    assign dr_tcm = !TCM_WAIT && ((r_reg == R_ITCM) || (r_reg == R_DTCM));
    assign dm_tcm = d_is_tcm;

    // ------------------------------------------------------------------ AHB master
    typedef enum logic [1:0] {O_DATA, O_SBA, O_FETCH} owner_e;
    logic        busy_q;                 // a transfer is in its data phase
    owner_e      owner_q;
    logic [1:0]  slave_q;
    logic [31:0] hwdata_q;
    // the transfer in flight belongs to a core that was reset since
    logic        drop_q;

    logic pick_d, pick_s, pick_f, ahb_done, ahb_err;
    logic f_itcm_q, f_itcm_q2, f_errq, f_errq2;   // fetch responses (ITCM / error), see below
    logic f_block;

    assign f_block = busy_q && (owner_q == O_FETCH);
    assign pick_d  = !busy_q && !core_rst && dm_req && d_ahb;
    assign pick_s  = !busy_q && !pick_d && sb_req && s_ahb;
    // P3: no AHB fetch while an ITCM fetch is in flight (its response is two cycles
    // out; an AHB response could overtake it)
    assign pick_f  = !busy_q && !core_rst && !pick_d && !pick_s && if_req && f_ahb && !f_itcm_q;

    always_comb begin
        haddr  = if_addr;
        hwrite = 1'b0;
        hsize  = 3'b010;
        htrans = 2'b00;
        hsel   = 4'b0000;
        if (pick_d) begin
            haddr = dm_addr; hwrite = dm_we; hsize = size_of(dm_be); htrans = 2'b10;
            hsel[slave_of(d_reg)] = 1'b1;
        end else if (pick_s) begin
            haddr = sb_addr; hwrite = sb_we; hsize = size_of(sb_be); htrans = 2'b10;
            hsel[slave_of(s_reg)] = 1'b1;
        end else if (pick_f) begin
            htrans = 2'b10;
            hsel[slave_of(f_reg)] = 1'b1;
        end
    end

    assign hready   = busy_q ? hreadyout_s[slave_q] : 1'b1;
    assign ahb_done = busy_q && hreadyout_s[slave_q];
    assign ahb_err  = hresp_s[slave_q];
    assign hwdata   = hwdata_q;

    always_ff @(posedge clk) begin
        if (rst) begin
            busy_q   <= 1'b0;
            owner_q  <= O_DATA;
            slave_q  <= 2'd0;
            hwdata_q <= 32'd0;
            drop_q   <= 1'b0;
        end else begin
            if (core_rst && busy_q && owner_q != O_SBA) drop_q <= 1'b1;
            if (pick_d || pick_s || pick_f) begin
                busy_q <= 1'b1;
                drop_q <= 1'b0;
                if (pick_d)      begin owner_q <= O_DATA;  slave_q <= slave_of(d_reg); hwdata_q <=
                    dm_wdata; end
                else if (pick_s) begin owner_q <= O_SBA;   slave_q <= slave_of(s_reg); hwdata_q <=
                    sb_wdata; end
                else             begin owner_q <= O_FETCH; slave_q <= slave_of(f_reg); end
            end else if (ahb_done) begin
                busy_q <= 1'b0;
                drop_q <= 1'b0;
            end
        end
    end

    // ------------------------------------------------------------------ TCM port 0 users
    logic c_dr_i, c_dr_d, c_dm_i, c_dm_d, s_i, s_d;
    assign c_dr_i = dr_req && dr_tcm && (r_reg == R_ITCM);
    assign c_dr_d = dr_req && dr_tcm && (r_reg == R_DTCM);
    assign c_dm_i = dm_req && (d_reg == R_ITCM);
    assign c_dm_d = dm_req && (d_reg == R_DTCM);
    assign s_i    = sb_req && (s_reg == R_ITCM) && !c_dr_i && !c_dm_i && !ld_req;
    assign s_d    = sb_req && (s_reg == R_DTCM) && !c_dr_d && !c_dm_d;

    always_comb begin
        itcm_p0_en    = ld_req || c_dm_i || c_dr_i || s_i;
        itcm_p0_we    = 1'b0;
        itcm_p0_be    = 4'b1111;
        itcm_p0_addr  = dr_addr[12:2];
        itcm_p0_wdata = dm_wdata;
        if (ld_req) begin
            itcm_p0_we = ld_we; itcm_p0_addr = ld_addr; itcm_p0_wdata = ld_wdata;
        end else if (c_dm_i) begin
            itcm_p0_we = dm_we; itcm_p0_be = dm_be; itcm_p0_addr = dm_addr[12:2];
        end else if (c_dr_i) begin
            itcm_p0_addr = dr_addr[12:2];
        end else if (s_i) begin
            itcm_p0_we = sb_we; itcm_p0_be = sb_be; itcm_p0_addr = sb_addr[12:2]; itcm_p0_wdata =
                sb_wdata;
        end
    end

    always_comb begin
        dtcm_p0_en    = c_dm_d || c_dr_d || s_d;
        dtcm_p0_we    = 1'b0;
        dtcm_p0_be    = 4'b1111;
        dtcm_p0_addr  = dr_addr[12:2];
        dtcm_p0_wdata = dm_wdata;
        if (c_dm_d) begin
            dtcm_p0_we = dm_we; dtcm_p0_be = dm_be; dtcm_p0_addr = dm_addr[12:2];
        end else if (c_dr_d) begin
            dtcm_p0_addr = dr_addr[12:2];
        end else if (s_d) begin
            dtcm_p0_we = sb_we; dtcm_p0_be = sb_be; dtcm_p0_addr = sb_addr[12:2]; dtcm_p0_wdata =
                sb_wdata;
        end
    end

    // ------------------------------------------------------------------ responses
    // P3 timing: TCM read data is registered in sr_tcm_if (two cycles after the
    // access); the TCM response flags are delayed one more cycle (*_q2) to match.
    logic dr_itcm_q, dr_itcm_q2;           // which TCM the fast read used
    logic dm_tcm_rd_q, dm_tcm_itcm_q;      // data-port read of a TCM
    logic dm_tcm_rd_q2, dm_tcm_itcm_q2;
    logic dm_errq;                         // error-only response
    logic sb_tcm_q, sb_tcm_itcm_q, sb_errq;
    logic sb_tcm_q2, sb_tcm_itcm_q2;

    // data port
    assign dm_gnt    = dm_req && (d_is_tcm || pick_d || !d_ahb);
    logic core_ahb_done;
    assign core_ahb_done = ahb_done && !drop_q && !core_rst;
    assign dm_rvalid = dm_tcm_rd_q2 || dm_errq || (core_ahb_done && owner_q == O_DATA);
    assign dm_err    = dm_errq || (core_ahb_done && owner_q == O_DATA && ahb_err);
    assign dm_rdata  = dm_tcm_rd_q2 ? (dm_tcm_itcm_q2 ? itcm_p0_rdata : dtcm_p0_rdata)
        : hrdata_s[slave_q];
    assign dr_rdata  = dr_itcm_q2 ? itcm_p0_rdata : dtcm_p0_rdata;

    // debug system-bus access
    assign sb_gnt    = sb_req && (s_i || s_d || pick_s || (!s_is_tcm && !s_ahb));
    assign sb_rvalid = sb_tcm_q2 || sb_errq || (ahb_done && owner_q == O_SBA);
    assign sb_err    = sb_errq || (ahb_done && owner_q == O_SBA && ahb_err);
    assign sb_rdata  = sb_tcm_q2 ? (sb_tcm_itcm_q2 ? itcm_p0_rdata : dtcm_p0_rdata)
        : hrdata_s[slave_q];

    // fetch: ITCM answers two cycles later (registered data, P3); nothing is granted while
    // an AHB fetch is in flight
    assign itcm_p1_en   = if_req && f_tcm && !f_block;
    assign itcm_p1_addr = if_addr[12:2];
    assign if_gnt       = if_req && !f_block && (f_tcm || pick_f || (!f_ahb && !f_tcm));
    assign if_rvalid    = f_itcm_q2 || f_errq2 || (core_ahb_done && owner_q == O_FETCH);
    assign if_err       = f_errq2 || (core_ahb_done && owner_q == O_FETCH && ahb_err);
    // P1 timing: fetches only reach the executable slaves (debug module, boot ROM,
    // XIP; f_ahb), so the fetch response mux leaves the APB bridge out — no path
    // from peripheral / PLIC read data into the instruction stream
    logic [31:0] f_hrdata;
    always_comb begin
        unique case (slave_q)
            2'd0:    f_hrdata = hrdata_s[0];
            2'd1:    f_hrdata = hrdata_s[1];
            default: f_hrdata = hrdata_s[3];
        endcase
    end
    assign if_rdata     = f_itcm_q2 ? itcm_p1_rdata : f_hrdata;

    always_ff @(posedge clk) begin
        if (rst) begin
            dr_itcm_q     <= 1'b0;
            dm_tcm_rd_q   <= 1'b0;
            dm_tcm_itcm_q <= 1'b0;
            dm_errq       <= 1'b0;
            sb_tcm_q      <= 1'b0;
            sb_tcm_itcm_q <= 1'b0;
            sb_errq       <= 1'b0;
            f_itcm_q      <= 1'b0;
            f_errq        <= 1'b0;
            dr_itcm_q2    <= 1'b0;
            dm_tcm_rd_q2  <= 1'b0;
            dm_tcm_itcm_q2 <= 1'b0;
            sb_tcm_q2     <= 1'b0;
            sb_tcm_itcm_q2 <= 1'b0;
            f_itcm_q2     <= 1'b0;
            f_errq2       <= 1'b0;
        end else begin
            dr_itcm_q2     <= dr_itcm_q;
            dm_tcm_rd_q2   <= dm_tcm_rd_q;
            dm_tcm_itcm_q2 <= dm_tcm_itcm_q;
            sb_tcm_q2      <= sb_tcm_q;
            sb_tcm_itcm_q2 <= sb_tcm_itcm_q;
            f_itcm_q2      <= f_itcm_q;
            f_errq2        <= f_errq;          // in order behind ITCM responses
            if (c_dr_i || c_dr_d) dr_itcm_q <= c_dr_i;
            dm_tcm_rd_q   <= dm_req && d_is_tcm && !dm_we;
            dm_tcm_itcm_q <= (d_reg == R_ITCM);
            dm_errq       <= dm_req && !d_is_tcm && !d_ahb;
            sb_tcm_q      <= s_i || s_d;
            sb_tcm_itcm_q <= s_i;
            sb_errq       <= sb_req && !s_is_tcm && !s_ahb;
            f_itcm_q      <= itcm_p1_en;
            f_errq        <= if_req && !f_block && !f_tcm && !f_ahb;
        end
    end
    // TCM reads are whole words: the core picks the byte lane of a fast read
    logic unused_bus;
    assign unused_bus = ^dr_addr[1:0];
endmodule

`default_nettype wire
