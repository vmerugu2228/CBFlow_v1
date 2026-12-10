// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Design implementation internals
// See Vrev_regtb.h for the primary calling header

#include "Vrev_regtb__pch.h"

void Vrev_regtb___024root___timing_ready(Vrev_regtb___024root* vlSelf);

VL_ATTR_COLD void Vrev_regtb___024root___eval_static(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_static\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    {
        // Inlined CFunc: _eval_static__TOP
        vlSelfRef.rev_regtb__DOT__errs = 0U;
        vlSelfRef.rev_regtb__DOT__checks = 0U;
    }
    vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0 
        = vlSelfRef.rev_regtb__DOT__clk;
    Vrev_regtb___024root___timing_ready(vlSelf);
    do {
        vlSelfRef.__VactTriggeredAcc[vlSelfRef.__Vi] 
            = vlSelfRef.__VactTriggered[vlSelfRef.__Vi];
        vlSelfRef.__Vi = ((IData)(1U) + vlSelfRef.__Vi);
    } while ((0U >= vlSelfRef.__Vi));
}

#ifdef VL_DEBUG
VL_ATTR_COLD void Vrev_regtb___024root___dump_triggers__stl(const VlUnpacked<QData/*63:0*/, 1> &triggers, const std::string &tag);
#endif  // VL_DEBUG
VL_ATTR_COLD bool Vrev_regtb___024root___trigger_anySet__stl(const VlUnpacked<QData/*63:0*/, 1> &in);
VL_ATTR_COLD void Vrev_regtb___024root___stl_sequent__TOP__0(Vrev_regtb___024root* vlSelf);

VL_ATTR_COLD bool Vrev_regtb___024root___eval_stl(Vrev_regtb___024root* vlSelf, CData/*0:0*/ firstIteration) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_stl\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    CData/*0:0*/ __VstlExecute;
    // Body
    vlSelfRef.__VstlTriggered[0U] = ((0xfffffffffffffffeULL 
                                      & vlSelfRef.__VstlTriggered[0U]) 
                                     | (IData)((IData)(firstIteration)));
#ifdef VL_DEBUG
    if (VL_UNLIKELY(vlSymsp->_vm_contextp__->debug())) {
        Vrev_regtb___024root___dump_triggers__stl(vlSelfRef.__VstlTriggered, "stl"s);
    }
#endif
    __VstlExecute = Vrev_regtb___024root___trigger_anySet__stl(vlSelfRef.__VstlTriggered);
    if (__VstlExecute) {
        {
            // Inlined CFunc: _eval_body__stl
            if ((1ULL & vlSelfRef.__VstlTriggered[0U])) {
                Vrev_regtb___024root___stl_sequent__TOP__0(vlSelf);
            }
        }
    }
    return (__VstlExecute);
}

VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__stl(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_dump_triggers__stl\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
#ifdef VL_DEBUG
    Vrev_regtb___024root___dump_triggers__stl(vlSelfRef.__VstlTriggered, "stl"s);
#endif
}

#ifdef VL_DEBUG
VL_ATTR_COLD void Vrev_regtb___024root___dump_triggers__ico(const VlUnpacked<QData/*63:0*/, 1> &triggers, const std::string &tag);
#endif  // VL_DEBUG

VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__ico(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_dump_triggers__ico\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
#ifdef VL_DEBUG
    Vrev_regtb___024root___dump_triggers__ico(vlSelfRef.__VicoTriggered, "ico"s);
#endif
}

#ifdef VL_DEBUG
VL_ATTR_COLD void Vrev_regtb___024root___dump_triggers__act(const VlUnpacked<QData/*63:0*/, 1> &triggers, const std::string &tag);
#endif  // VL_DEBUG

VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__act(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_dump_triggers__act\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
#ifdef VL_DEBUG
    Vrev_regtb___024root___dump_triggers__act(vlSelfRef.__VactTriggered, "act"s);
#endif
}

VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__nba(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_dump_triggers__nba\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
#ifdef VL_DEBUG
    Vrev_regtb___024root___dump_triggers__act(vlSelfRef.__VnbaTriggered, "nba"s);
#endif
}

VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__obs(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_dump_triggers__obs\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
}

VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__react(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_dump_triggers__react\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
}

VL_ATTR_COLD void Vrev_regtb___024root___eval_final(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_final\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
}

#ifdef VL_DEBUG
VL_ATTR_COLD void Vrev_regtb___024root___dump_triggers__stl(const VlUnpacked<QData/*63:0*/, 1> &triggers, const std::string &tag) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___dump_triggers__stl\n"); );
    // Body
    if ((1U & (~ (IData)(Vrev_regtb___024root___trigger_anySet__stl(triggers))))) {
        VL_DBG_MSGS("         No '" + tag + "' region triggers active\n");
    }
    if ((1U & (IData)(triggers[0U]))) {
        VL_DBG_MSGS("         '" + tag + "' region trigger index 0 is active: Internal 'stl' trigger - first iteration\n");
    }
}
#endif  // VL_DEBUG

VL_ATTR_COLD bool Vrev_regtb___024root___trigger_anySet__stl(const VlUnpacked<QData/*63:0*/, 1> &in) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___trigger_anySet__stl\n"); );
    // Locals
    IData/*31:0*/ n;
    // Body
    n = 0U;
    do {
        if (in[n]) {
            return (1U);
        }
        n = ((IData)(1U) + n);
    } while ((1U > n));
    return (0U);
}

VL_ATTR_COLD void Vrev_regtb___024root___stl_sequent__TOP__0(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___stl_sequent__TOP__0\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__resp_fire;
    rev_regtb__DOT__dut__DOT__resp_fire = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__load_next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk4__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk4__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk5__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk5__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk6__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk6__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c = 0;
    IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__load_next_c = 0;
    CData/*7:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__load_next_c = 0;
    IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var = 0;
    // Body
    vlSelfRef.rev_regtb__DOT__dut__DOT____Vcellinp__u_sram_job__csb0 
        = (1U & (~ ((~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt) 
                        >> 8U)) & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__push_d))));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack 
        = ((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)) 
           & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack 
        = ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
           & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr));
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out.__PVT__CTRL.__PVT__irq_en.__PVT__value 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__CTRL.__PVT__irq_en.__PVT__value;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out.__PVT__CTRL.__PVT__cnt_clr.__PVT__value 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__CTRL.__PVT__cnt_clr.__PVT__value;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out.__PVT__CTRL.__PVT__start.__PVT__value 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__CTRL.__PVT__start.__PVT__value;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out.__PVT__CTRL.__PVT__q_clr.__PVT__value 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__CTRL.__PVT__q_clr.__PVT__value;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out.__PVT__STATUS.__PVT__irq.__PVT__value 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__STATUS.__PVT__irq.__PVT__value;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out.__PVT__JOB_DATA.__PVT__data.__PVT__value 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__JOB_DATA.__PVT__data.__PVT__value;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out.__PVT__RES_ADDR.__PVT__addr.__PVT__value 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__RES_ADDR.__PVT__addr.__PVT__value;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__busy.__PVT__next 
        = ((0U != (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)) 
           & (4U != (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__done.__PVT__next 
        = (4U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state));
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__q_busy.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__q_mode;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RESULT.__PVT__value.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__last_result;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__OPCOUNT.__PVT__count.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__op_count;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__JOB_COUNT.__PVT__count.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RES_DATA.__PVT__data.__PVT__next 
        = (0x0000ffffU & vlSelfRef.rev_regtb__DOT__dut__DOT__res_rd_data);
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RES_COUNT.__PVT__count.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__res_cnt;
    vlSelfRef.rev_regtb__DOT__dut__DOT__q_last = ((0x000001ffU 
                                                   & ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt) 
                                                      - (IData)(1U))) 
                                                  == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx));
    rev_regtb__DOT__dut__DOT__resp_fire = ((IData)(vlSelfRef.rev_regtb__DOT__resp_rdy) 
                                           & (4U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__CTRL 
        = ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
           & (0U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__STATUS 
        = ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
           & (4U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__RESULT 
        = (((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
            & (8U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) 
           & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__OPCOUNT 
        = (((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
            & (0x0cU == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) 
           & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__JOB_DATA 
        = (((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
            & (0x10U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) 
           & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__JOB_COUNT 
        = (((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
            & (0x14U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) 
           & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__RES_ADDR 
        = ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
           & (0x18U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__RES_DATA 
        = (((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
            & (0x1cU == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) 
           & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__RES_COUNT 
        = (((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
            & (0x20U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) 
           & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__done_op = (
                                                   (5U 
                                                    == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)) 
                                                   | (IData)(rev_regtb__DOT__dut__DOT__resp_fire));
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__irq.__PVT__hwset 
        = ((IData)(rev_regtb__DOT__dut__DOT__resp_fire) 
           | ((5U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)) 
              & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__q_last)));
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk4__DOT__next_c 
        = ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb
            .__PVT__CTRL & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)) 
           && (1U & ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
                      .__PVT__CTRL.__PVT__cnt_clr.__PVT__value 
                      & (~ (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten 
                            >> 1U))) | ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data 
                                         & vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten) 
                                        >> 1U))));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__cnt_clr.__PVT__next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk4__DOT__next_c;
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__cnt_clr.__PVT__load_next = 1U;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk5__DOT__next_c 
        = ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb
            .__PVT__CTRL & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)) 
           && (1U & ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
                      .__PVT__CTRL.__PVT__start.__PVT__value 
                      & (~ (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten 
                            >> 2U))) | ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data 
                                         & vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten) 
                                        >> 2U))));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__start.__PVT__next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk5__DOT__next_c;
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__start.__PVT__load_next = 1U;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk6__DOT__next_c 
        = ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb
            .__PVT__CTRL & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)) 
           && (1U & ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
                      .__PVT__CTRL.__PVT__q_clr.__PVT__value 
                      & (~ (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten 
                            >> 3U))) | ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data 
                                         & vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten) 
                                        >> 3U))));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__q_clr.__PVT__next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk6__DOT__next_c;
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__q_clr.__PVT__load_next = 1U;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__next_c 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__CTRL.__PVT__irq_en.__PVT__value;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__load_next_c = 0U;
    if ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb
         .__PVT__CTRL & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__next_c 
            = (1U & ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
                      .__PVT__CTRL.__PVT__irq_en.__PVT__value 
                      & (~ vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten)) 
                     | (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data 
                        & vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten)));
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__load_next_c = 1U;
    }
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__irq_en.__PVT__next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__next_c;
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__irq_en.__PVT__load_next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk3__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__next_c 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__JOB_DATA.__PVT__data.__PVT__value;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__load_next_c = 0U;
    if ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb
         .__PVT__JOB_DATA & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__next_c 
            = ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
                .__PVT__JOB_DATA.__PVT__data.__PVT__value 
                & (~ vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten)) 
               | (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data 
                  & vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten));
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__load_next_c = 1U;
    }
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__JOB_DATA.__PVT__data.__PVT__next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__next_c;
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__JOB_DATA.__PVT__data.__PVT__load_next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__load_next_c;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out.__PVT__JOB_DATA.__PVT__data.__PVT__swmod 
        = ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb
            .__PVT__JOB_DATA & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)) 
           & (0U != vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten));
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__next_c 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__RES_ADDR.__PVT__addr.__PVT__value;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__load_next_c = 0U;
    if ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb
         .__PVT__RES_ADDR & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__next_c 
            = (0x000000ffU & ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
                               .__PVT__RES_ADDR.__PVT__addr
                               .__PVT__value & (~ vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten)) 
                              | (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data 
                                 & vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten)));
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__load_next_c = 1U;
    }
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__RES_ADDR.__PVT__addr.__PVT__next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__next_c;
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__RES_ADDR.__PVT__addr.__PVT__load_next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var = 0U;
    if ((0U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xfffffffeU & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
               .__PVT__CTRL.__PVT__irq_en.__PVT__value);
    }
    if ((4U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xfffffffeU & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in
               .__PVT__STATUS.__PVT__busy.__PVT__next);
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xfffffffdU & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | (vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in
                  .__PVT__STATUS.__PVT__done.__PVT__next 
                  << 1U));
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xfffffffbU & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
                  .__PVT__STATUS.__PVT__irq.__PVT__value 
                  << 2U));
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xfffffff7U & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | (vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in
                  .__PVT__STATUS.__PVT__q_busy.__PVT__next 
                  << 3U));
    }
    if ((8U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xffff0000U & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in
               .__PVT__RESULT.__PVT__value.__PVT__next);
    }
    if ((0x0cU == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xffff0000U & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in
               .__PVT__OPCOUNT.__PVT__count.__PVT__next);
    }
    if ((0x14U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xfffffe00U & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in
               .__PVT__JOB_COUNT.__PVT__count.__PVT__next);
    }
    if ((0x18U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xffffff00U & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
               .__PVT__RES_ADDR.__PVT__addr.__PVT__value);
    }
    if ((0x1cU == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xffff0000U & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in
               .__PVT__RES_DATA.__PVT__data.__PVT__next);
    }
    if ((0x20U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var 
            = ((0xfffffe00U & rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var) 
               | vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in
               .__PVT__RES_COUNT.__PVT__count.__PVT__next);
    }
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__readback_data 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
        .__PVT__STATUS.__PVT__irq.__PVT__value;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c = 0U;
    if ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb
         .__PVT__STATUS & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr))) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c 
            = (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage
               .__PVT__STATUS.__PVT__irq.__PVT__value 
               & (~ ((vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data 
                      & vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten) 
                     >> 2U)));
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c = 1U;
    } else if (vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in
               .__PVT__STATUS.__PVT__irq.__PVT__hwset) {
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c = 1U;
        rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c = 1U;
    }
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__STATUS.__PVT__irq.__PVT__next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c;
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__STATUS.__PVT__irq.__PVT__load_next 
        = rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c;
    vlSelfRef.rev_regtb__DOT__dut__DOT__start_q = (
                                                   (vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
                                                    .__PVT__CTRL
                                                    .__PVT__start
                                                    .__PVT__value 
                                                    | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__start_pend)) 
                                                   & (0U 
                                                      != (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt)));
}

bool Vrev_regtb___024root___trigger_anySet__ico(const VlUnpacked<QData/*63:0*/, 1> &in);

#ifdef VL_DEBUG
VL_ATTR_COLD void Vrev_regtb___024root___dump_triggers__ico(const VlUnpacked<QData/*63:0*/, 1> &triggers, const std::string &tag) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___dump_triggers__ico\n"); );
    // Body
    if ((1U & (~ (IData)(Vrev_regtb___024root___trigger_anySet__ico(triggers))))) {
        VL_DBG_MSGS("         No '" + tag + "' region triggers active\n");
    }
    if ((1U & (IData)(triggers[0U]))) {
        VL_DBG_MSGS("         '" + tag + "' region trigger index 0 is active: Internal 'ico' trigger - first iteration\n");
    }
}
#endif  // VL_DEBUG

bool Vrev_regtb___024root___trigger_anySet__act(const VlUnpacked<QData/*63:0*/, 1> &in);

#ifdef VL_DEBUG
VL_ATTR_COLD void Vrev_regtb___024root___dump_triggers__act(const VlUnpacked<QData/*63:0*/, 1> &triggers, const std::string &tag) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___dump_triggers__act\n"); );
    // Body
    if ((1U & (~ (IData)(Vrev_regtb___024root___trigger_anySet__act(triggers))))) {
        VL_DBG_MSGS("         No '" + tag + "' region triggers active\n");
    }
    if ((1U & (IData)(triggers[0U]))) {
        VL_DBG_MSGS("         '" + tag + "' region trigger index 0 is active: @(posedge rev_regtb.clk)\n");
    }
    if ((1U & (IData)((triggers[0U] >> 1U)))) {
        VL_DBG_MSGS("         '" + tag + "' region trigger index 1 is active: @(negedge rev_regtb.clk)\n");
    }
    if ((1U & (IData)((triggers[0U] >> 2U)))) {
        VL_DBG_MSGS("         '" + tag + "' region trigger index 2 is active: @([true] __VdlySched.awaitingCurrentTime())\n");
    }
}
#endif  // VL_DEBUG

VL_ATTR_COLD void Vrev_regtb___024root___ctor_var_reset(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___ctor_var_reset\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    const uint64_t __VscopeHash = VL_MURMUR64_HASH(vlSelf->vlNamep);
    vlSelf->rev_regtb__DOT__clk = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 6226246009985962041ull);
    vlSelf->rev_regtb__DOT__reset = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 18155944192273455791ull);
    vlSelf->rev_regtb__DOT__req_val = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 114567147738933056ull);
    vlSelf->rev_regtb__DOT__req_msg = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 18395627063341741287ull);
    vlSelf->rev_regtb__DOT__resp_rdy = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 16346490568709159393ull);
    vlSelf->rev_regtb__DOT__s_apb_psel = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7423651434674356927ull);
    vlSelf->rev_regtb__DOT__s_apb_pwrite = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 11852223069004235827ull);
    vlSelf->rev_regtb__DOT__s_apb_paddr = VL_SCOPED_RAND_RESET_I(6, __VscopeHash, 16620886613157757564ull);
    vlSelf->rev_regtb__DOT__s_apb_pwdata = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 10823875976730517197ull);
    vlSelf->rev_regtb__DOT__s_apb_pstrb = VL_SCOPED_RAND_RESET_I(4, __VscopeHash, 15854222221180643073ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__busy.__PVT__next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 4406520207631949121ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__done.__PVT__next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 4406520207631949121ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__irq.__PVT__hwset = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 4406520207631949121ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__q_busy.__PVT__next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 4406520207631949121ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RESULT.__PVT__value.__PVT__next = VL_SCOPED_RAND_RESET_I(16, __VscopeHash, 4406520207631949121ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_in.__PVT__OPCOUNT.__PVT__count.__PVT__next = VL_SCOPED_RAND_RESET_I(16, __VscopeHash, 4406520207631949121ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_in.__PVT__JOB_COUNT.__PVT__count.__PVT__next = VL_SCOPED_RAND_RESET_I(9, __VscopeHash, 4406520207631949121ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RES_DATA.__PVT__data.__PVT__next = VL_SCOPED_RAND_RESET_I(16, __VscopeHash, 4406520207631949121ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RES_COUNT.__PVT__count.__PVT__next = VL_SCOPED_RAND_RESET_I(9, __VscopeHash, 4406520207631949121ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_out.__PVT__CTRL.__PVT__irq_en.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 17813992830132488371ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_out.__PVT__CTRL.__PVT__cnt_clr.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 17813992830132488371ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_out.__PVT__CTRL.__PVT__start.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 17813992830132488371ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_out.__PVT__CTRL.__PVT__q_clr.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 17813992830132488371ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_out.__PVT__STATUS.__PVT__irq.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 17813992830132488371ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_out.__PVT__JOB_DATA.__PVT__data.__PVT__value = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 17813992830132488371ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_out.__PVT__JOB_DATA.__PVT__data.__PVT__swmod = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 17813992830132488371ull);
    vlSelf->rev_regtb__DOT__dut__DOT__hwif_out.__PVT__RES_ADDR.__PVT__addr.__PVT__value = VL_SCOPED_RAND_RESET_I(8, __VscopeHash, 17813992830132488371ull);
    vlSelf->rev_regtb__DOT__dut__DOT__state = VL_SCOPED_RAND_RESET_I(3, __VscopeHash, 16344536686071258015ull);
    vlSelf->rev_regtb__DOT__dut__DOT__q_mode = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 4805469606976298668ull);
    vlSelf->rev_regtb__DOT__dut__DOT__a = VL_SCOPED_RAND_RESET_I(16, __VscopeHash, 11343118197752587036ull);
    vlSelf->rev_regtb__DOT__dut__DOT__b = VL_SCOPED_RAND_RESET_I(16, __VscopeHash, 3537696506024515723ull);
    vlSelf->rev_regtb__DOT__dut__DOT__job_cnt = VL_SCOPED_RAND_RESET_I(9, __VscopeHash, 16066300494042350595ull);
    vlSelf->rev_regtb__DOT__dut__DOT__job_idx = VL_SCOPED_RAND_RESET_I(8, __VscopeHash, 12554452346303699458ull);
    vlSelf->rev_regtb__DOT__dut__DOT__res_cnt = VL_SCOPED_RAND_RESET_I(9, __VscopeHash, 15577792587338199495ull);
    vlSelf->rev_regtb__DOT__dut__DOT__last_result = VL_SCOPED_RAND_RESET_I(16, __VscopeHash, 17911506704724470934ull);
    vlSelf->rev_regtb__DOT__dut__DOT__op_count = VL_SCOPED_RAND_RESET_I(16, __VscopeHash, 2179831495201326666ull);
    vlSelf->rev_regtb__DOT__dut__DOT__push_d = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 9320133506298386778ull);
    vlSelf->rev_regtb__DOT__dut__DOT__job_rd_data = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 14795351350607359865ull);
    vlSelf->rev_regtb__DOT__dut__DOT__res_rd_data = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 15349406029181871978ull);
    vlSelf->rev_regtb__DOT__dut__DOT__start_pend = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13688696340320746503ull);
    vlSelf->rev_regtb__DOT__dut__DOT__start_q = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 6508366423655639147ull);
    vlSelf->rev_regtb__DOT__dut__DOT__q_last = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 3321343656524782454ull);
    vlSelf->rev_regtb__DOT__dut__DOT__done_op = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 793162702410611253ull);
    vlSelf->rev_regtb__DOT__dut__DOT____Vcellinp__u_sram_job__csb0 = 0;
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb0_reg = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 9150475968624597482ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_res__DOT__web0_reg = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 3121023327915001694ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_res__DOT__wmask0_reg = VL_SCOPED_RAND_RESET_I(4, __VscopeHash, 17092621761295010977ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg = VL_SCOPED_RAND_RESET_I(8, __VscopeHash, 1916758667839791983ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_res__DOT__din0_reg = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 8433311007731673784ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb1_reg = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 5424664883456888276ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr1_reg = VL_SCOPED_RAND_RESET_I(8, __VscopeHash, 13312718457833504763ull);
    for (int __Vi0 = 0; __Vi0 < 256; ++__Vi0) {
        vlSelf->rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem[__Vi0] = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 12392358667806436708ull);
    }
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb0_reg = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 6398523276736034965ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_job__DOT__web0_reg = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 14722094617084521419ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_job__DOT__wmask0_reg = VL_SCOPED_RAND_RESET_I(4, __VscopeHash, 15246563869608022700ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg = VL_SCOPED_RAND_RESET_I(8, __VscopeHash, 11665233037453656245ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_job__DOT__din0_reg = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 18440850234326331612ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb1_reg = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 17550906166479615937ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr1_reg = VL_SCOPED_RAND_RESET_I(8, __VscopeHash, 5966605904205876089ull);
    for (int __Vi0 = 0; __Vi0 < 256; ++__Vi0) {
        vlSelf->rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem[__Vi0] = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 15396272529046991153ull);
    }
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 3975434221260477088ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 11484047469074796603ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr = VL_SCOPED_RAND_RESET_I(6, __VscopeHash, 937835387017513397ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 4382991843990490552ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 7760719022777280598ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 4745769977366301984ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 10726171230100147297ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 9123326868442379057ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__CTRL = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7158728777987232589ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__STATUS = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7158728777987232589ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__RESULT = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7158728777987232589ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__OPCOUNT = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7158728777987232589ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__JOB_DATA = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7158728777987232589ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__JOB_COUNT = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7158728777987232589ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__RES_ADDR = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7158728777987232589ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__RES_DATA = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7158728777987232589ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb.__PVT__RES_COUNT = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 7158728777987232589ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__irq_en.__PVT__next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__irq_en.__PVT__load_next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__cnt_clr.__PVT__next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__cnt_clr.__PVT__load_next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__start.__PVT__next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__start.__PVT__load_next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__q_clr.__PVT__next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__CTRL.__PVT__q_clr.__PVT__load_next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__STATUS.__PVT__irq.__PVT__next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__STATUS.__PVT__irq.__PVT__load_next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__JOB_DATA.__PVT__data.__PVT__next = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__JOB_DATA.__PVT__data.__PVT__load_next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__RES_ADDR.__PVT__addr.__PVT__next = VL_SCOPED_RAND_RESET_I(8, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo.__PVT__RES_ADDR.__PVT__addr.__PVT__load_next = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 13187357539241874194ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__irq_en.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 18109261076448652964ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__cnt_clr.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 18109261076448652964ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__start.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 18109261076448652964ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__q_clr.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 18109261076448652964ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__STATUS.__PVT__irq.__PVT__value = VL_SCOPED_RAND_RESET_I(1, __VscopeHash, 18109261076448652964ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__JOB_DATA.__PVT__data.__PVT__value = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 18109261076448652964ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__RES_ADDR.__PVT__addr.__PVT__value = VL_SCOPED_RAND_RESET_I(8, __VscopeHash, 18109261076448652964ull);
    vlSelf->rev_regtb__DOT__dut__DOT__u_regs__DOT__readback_data = VL_SCOPED_RAND_RESET_I(32, __VscopeHash, 18209835698944485262ull);
    vlSelf->__Vintraval_hea2fa273__0 = 0;
    vlSelf->__Vintraval_hbaad104c__0 = 0;
    vlSelf->__Vintraval_hd90f5570__0 = 0;
    vlSelf->__Vintraval_hfaadcdc4__0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwrite__v0 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__s_apb_paddr__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_paddr__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v1 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v2 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwrite__v1 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__s_apb_paddr__v1 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_paddr__v1 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__s_apb_pwdata__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwdata__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pstrb__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v3 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwrite__v2 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v4 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwrite__v3 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__s_apb_paddr__v2 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_paddr__v2 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v5 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v6 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwrite__v4 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__s_apb_paddr__v3 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_paddr__v3 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v7 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v8 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwrite__v5 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__s_apb_paddr__v4 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_paddr__v4 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v9 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v10 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwrite__v6 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__s_apb_paddr__v5 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_paddr__v5 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__s_apb_pwdata__v1 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwdata__v1 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pstrb__v1 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v11 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwrite__v7 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v12 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_pwrite__v8 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__s_apb_paddr__v6 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_paddr__v6 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__s_apb_psel__v13 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__dut__DOT__job_rd_data__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__dut__DOT__job_rd_data__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__dut__DOT__u_sram_job__DOT__dout0__v0 = 0;
    vlSelf->__VdlyVal__rev_regtb__DOT__dut__DOT__res_rd_data__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__dut__DOT__res_rd_data__v0 = 0;
    vlSelf->__VdlySet__rev_regtb__DOT__dut__DOT__u_sram_res__DOT__dout0__v0 = 0;
    for (int __Vi0 = 0; __Vi0 < 1; ++__Vi0) {
        vlSelf->__VstlTriggered[__Vi0] = 0;
    }
    for (int __Vi0 = 0; __Vi0 < 1; ++__Vi0) {
        vlSelf->__VicoTriggered[__Vi0] = 0;
    }
    for (int __Vi0 = 0; __Vi0 < 1; ++__Vi0) {
        vlSelf->__VactTriggered[__Vi0] = 0;
    }
    for (int __Vi0 = 0; __Vi0 < 1; ++__Vi0) {
        vlSelf->__VactTriggeredAcc[__Vi0] = 0;
    }
    vlSelf->__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0 = 0;
    for (int __Vi0 = 0; __Vi0 < 1; ++__Vi0) {
        vlSelf->__VnbaTriggered[__Vi0] = 0;
    }
    vlSelf->__Vi = 0;
}
