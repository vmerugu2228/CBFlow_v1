// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Design implementation internals
// See Vrev_regtb.h for the primary calling header

#include "Vrev_regtb__pch.h"

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__0(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__1(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__2(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__3(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__4(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__5(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__6(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__7(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__8(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__9(Vrev_regtb___024root* vlSelf);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__10(Vrev_regtb___024root* vlSelf);

void Vrev_regtb___024root___eval_initial(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    {
        // Inlined CFunc: _eval_initial__TOP
        vlSelfRef.rev_regtb__DOT__clk = 0U;
    }
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__0(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__1(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__2(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__3(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__4(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__5(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__6(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__7(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__8(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__9(vlSelf);
    Vrev_regtb___024root___eval_initial__TOP__Vtiming__10(vlSelf);
}

void Vrev_regtb___024root___eval_sample(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_sample\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
}

#ifdef VL_DEBUG
VL_ATTR_COLD void Vrev_regtb___024root___dump_triggers__ico(const VlUnpacked<QData/*63:0*/, 1> &triggers, const std::string &tag);
#endif  // VL_DEBUG

bool Vrev_regtb___024root___eval_ico(Vrev_regtb___024root* vlSelf, CData/*0:0*/ firstIteration) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_ico\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    vlSelfRef.__VicoTriggered[0U] = ((0xfffffffffffffffeULL 
                                      & vlSelfRef.__VicoTriggered[0U]) 
                                     | (IData)((IData)(firstIteration)));
#ifdef VL_DEBUG
    if (VL_UNLIKELY(vlSymsp->_vm_contextp__->debug())) {
        Vrev_regtb___024root___dump_triggers__ico(vlSelfRef.__VicoTriggered, "ico"s);
    }
#endif
    return (0U);
}

void Vrev_regtb___024root___timing_ready(Vrev_regtb___024root* vlSelf);
void Vrev_regtb___024root___trigger_orInto__act_vec_vec(VlUnpacked<QData/*63:0*/, 1> &out, const VlUnpacked<QData/*63:0*/, 1> &in);
#ifdef VL_DEBUG
VL_ATTR_COLD void Vrev_regtb___024root___dump_triggers__act(const VlUnpacked<QData/*63:0*/, 1> &triggers, const std::string &tag);
#endif  // VL_DEBUG
bool Vrev_regtb___024root___trigger_anySet__act(const VlUnpacked<QData/*63:0*/, 1> &in);
void Vrev_regtb___024root___timing_resume(Vrev_regtb___024root* vlSelf);
void Vrev_regtb___024root___act_comb__TOP__1(Vrev_regtb___024root* vlSelf);

bool Vrev_regtb___024root___eval_act(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_act\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    CData/*0:0*/ __VactExecute;
    // Body
    {
        // Inlined CFunc: _eval_triggers_vec__act
        vlSelfRef.__VactTriggered[0U] = (QData)((IData)(
                                                        ((vlSelfRef.__VdlySched.awaitingCurrentTime() 
                                                          << 2U) 
                                                         | ((((~ (IData)(vlSelfRef.rev_regtb__DOT__clk)) 
                                                              & (IData)(vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0)) 
                                                             << 1U) 
                                                            | ((IData)(vlSelfRef.rev_regtb__DOT__clk) 
                                                               & (~ (IData)(vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0)))))));
        vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0 
            = vlSelfRef.rev_regtb__DOT__clk;
    }
    Vrev_regtb___024root___timing_ready(vlSelf);
    Vrev_regtb___024root___trigger_orInto__act_vec_vec(vlSelfRef.__VactTriggered, vlSelfRef.__VactTriggeredAcc);
#ifdef VL_DEBUG
    if (VL_UNLIKELY(vlSymsp->_vm_contextp__->debug())) {
        Vrev_regtb___024root___dump_triggers__act(vlSelfRef.__VactTriggered, "act"s);
    }
#endif
    Vrev_regtb___024root___trigger_orInto__act_vec_vec(vlSelfRef.__VnbaTriggered, vlSelfRef.__VactTriggered);
    __VactExecute = Vrev_regtb___024root___trigger_anySet__act(vlSelfRef.__VactTriggered);
    if (__VactExecute) {
        vlSelfRef.__VactTriggeredAcc.fill(0ULL);
        Vrev_regtb___024root___timing_resume(vlSelf);
        {
            // Inlined CFunc: _eval_body__act
            if ((5ULL & vlSelfRef.__VactTriggered[0U])) {
                {
                    // Inlined CFunc: _act_comb__TOP__0
                    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RES_DATA.__PVT__data.__PVT__next 
                        = (0x0000ffffU & vlSelfRef.rev_regtb__DOT__dut__DOT__res_rd_data);
                }
            }
            if ((1ULL & vlSelfRef.__VactTriggered[0U])) {
                {
                    // Inlined CFunc: _act_sequent__TOP__0
                    CData/*0:0*/ __Vinline_0__eval_body__act___Vinline_0__act_sequent__TOP__0_rev_regtb__DOT__dut__DOT__resp_fire;
                    __Vinline_0__eval_body__act___Vinline_0__act_sequent__TOP__0_rev_regtb__DOT__dut__DOT__resp_fire = 0;
                    __Vinline_0__eval_body__act___Vinline_0__act_sequent__TOP__0_rev_regtb__DOT__dut__DOT__resp_fire 
                        = ((IData)(vlSelfRef.rev_regtb__DOT__resp_rdy) 
                           & (4U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)));
                    vlSelfRef.rev_regtb__DOT__dut__DOT__done_op 
                        = ((5U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)) 
                           | __Vinline_0__eval_body__act___Vinline_0__act_sequent__TOP__0_rev_regtb__DOT__dut__DOT__resp_fire);
                    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__irq.__PVT__hwset 
                        = (__Vinline_0__eval_body__act___Vinline_0__act_sequent__TOP__0_rev_regtb__DOT__dut__DOT__resp_fire 
                           | ((5U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)) 
                              & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__q_last)));
                }
            }
            if ((5ULL & vlSelfRef.__VactTriggered[0U])) {
                Vrev_regtb___024root___act_comb__TOP__1(vlSelf);
            }
        }
    }
    return (__VactExecute);
}

bool Vrev_regtb___024root___eval_inact(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_inact\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    CData/*0:0*/ __VinactExecute;
    // Body
    __VinactExecute = vlSelfRef.__VdlySched.awaitingZeroDelay();
    if (__VinactExecute) {
        VL_FATAL_MT("/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 2, "", "ZERODLY: Design Verilated with '--no-sched-zero-delay', but #0 delay executed at runtime");
    }
    return (__VinactExecute);
}

void Vrev_regtb___024root___eval_body__nba(Vrev_regtb___024root* vlSelf);
void Vrev_regtb___024root___trigger_clear__act(VlUnpacked<QData/*63:0*/, 1> &out);

bool Vrev_regtb___024root___eval_nba(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_nba\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    CData/*0:0*/ __VnbaExecute;
    // Body
    __VnbaExecute = Vrev_regtb___024root___trigger_anySet__act(vlSelfRef.__VnbaTriggered);
    if (__VnbaExecute) {
        Vrev_regtb___024root___eval_body__nba(vlSelf);
        Vrev_regtb___024root___trigger_clear__act(vlSelfRef.__VnbaTriggered);
    }
    return (__VnbaExecute);
}

bool Vrev_regtb___024root___eval_obs(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_obs\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    return (0U);
}

bool Vrev_regtb___024root___eval_react(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_react\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    return (0U);
}

void Vrev_regtb___024root___eval_postponed(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_postponed\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
}

void Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(Vrev_regtb___024root* vlSelf, const char* __VeventDescription);

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__0(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__0\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    IData/*31:0*/ rev_regtb__DOT__rd;
    rev_regtb__DOT__rd = 0;
    IData/*31:0*/ rev_regtb__DOT__unnamedblk1_1__DOT____Vrepeat0;
    rev_regtb__DOT__unnamedblk1_1__DOT____Vrepeat0 = 0;
    IData/*31:0*/ rev_regtb__DOT__unnamedblk1_2__DOT____Vrepeat1;
    rev_regtb__DOT__unnamedblk1_2__DOT____Vrepeat1 = 0;
    CData/*5:0*/ __Vtask_rev_regtb__DOT__apb_rd__0__a;
    __Vtask_rev_regtb__DOT__apb_rd__0__a = 0;
    IData/*31:0*/ __Vtask_rev_regtb__DOT__apb_rd__0__d;
    __Vtask_rev_regtb__DOT__apb_rd__0__d = 0;
    CData/*5:0*/ __Vtask_rev_regtb__DOT__apb_wr__1__a;
    __Vtask_rev_regtb__DOT__apb_wr__1__a = 0;
    IData/*31:0*/ __Vtask_rev_regtb__DOT__apb_wr__1__d;
    __Vtask_rev_regtb__DOT__apb_wr__1__d = 0;
    CData/*5:0*/ __Vtask_rev_regtb__DOT__apb_rd__2__a;
    __Vtask_rev_regtb__DOT__apb_rd__2__a = 0;
    IData/*31:0*/ __Vtask_rev_regtb__DOT__apb_rd__2__d;
    __Vtask_rev_regtb__DOT__apb_rd__2__d = 0;
    CData/*5:0*/ __Vtask_rev_regtb__DOT__apb_rd__3__a;
    __Vtask_rev_regtb__DOT__apb_rd__3__a = 0;
    IData/*31:0*/ __Vtask_rev_regtb__DOT__apb_rd__3__d;
    __Vtask_rev_regtb__DOT__apb_rd__3__d = 0;
    CData/*5:0*/ __Vtask_rev_regtb__DOT__apb_rd__4__a;
    __Vtask_rev_regtb__DOT__apb_rd__4__a = 0;
    IData/*31:0*/ __Vtask_rev_regtb__DOT__apb_rd__4__d;
    __Vtask_rev_regtb__DOT__apb_rd__4__d = 0;
    CData/*5:0*/ __Vtask_rev_regtb__DOT__apb_wr__5__a;
    __Vtask_rev_regtb__DOT__apb_wr__5__a = 0;
    IData/*31:0*/ __Vtask_rev_regtb__DOT__apb_wr__5__d;
    __Vtask_rev_regtb__DOT__apb_wr__5__d = 0;
    CData/*5:0*/ __Vtask_rev_regtb__DOT__apb_rd__6__a;
    __Vtask_rev_regtb__DOT__apb_rd__6__a = 0;
    IData/*31:0*/ __Vtask_rev_regtb__DOT__apb_rd__6__d;
    __Vtask_rev_regtb__DOT__apb_rd__6__d = 0;
    // Body
    vlSelfRef.rev_regtb__DOT__req_val = 0U;
    vlSelfRef.rev_regtb__DOT__req_msg = 0U;
    vlSelfRef.rev_regtb__DOT__resp_rdy = 0U;
    vlSelfRef.rev_regtb__DOT__s_apb_psel = 0U;
    vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 0U;
    vlSelfRef.rev_regtb__DOT__s_apb_paddr = 0U;
    vlSelfRef.rev_regtb__DOT__s_apb_pwdata = 0U;
    vlSelfRef.rev_regtb__DOT__s_apb_pstrb = 0U;
    vlSelfRef.rev_regtb__DOT__reset = 1U;
    rev_regtb__DOT__unnamedblk1_1__DOT____Vrepeat0 = 8U;
    while (VL_LTS_III(32, 0U, rev_regtb__DOT__unnamedblk1_1__DOT____Vrepeat0)) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                             45);
        rev_regtb__DOT__unnamedblk1_1__DOT____Vrepeat0 
            = (rev_regtb__DOT__unnamedblk1_1__DOT____Vrepeat0 
               - (IData)(1U));
    }
    vlSelfRef.rev_regtb__DOT__reset = 0U;
    rev_regtb__DOT__unnamedblk1_2__DOT____Vrepeat1 = 4U;
    while (VL_LTS_III(32, 0U, rev_regtb__DOT__unnamedblk1_2__DOT____Vrepeat1)) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                             45);
        rev_regtb__DOT__unnamedblk1_2__DOT____Vrepeat1 
            = (rev_regtb__DOT__unnamedblk1_2__DOT____Vrepeat1 
               - (IData)(1U));
    }
    __Vtask_rev_regtb__DOT__apb_rd__0__a = 0U;
    __Vtask_rev_regtb__DOT__apb_rd__0__d = 0;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         30);
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v0 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v0 = 1U;
    vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v0 
        = __Vtask_rev_regtb__DOT__apb_rd__0__a;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v0 = 1U;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         31);
    do {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                             31);
    } while ((1U & (~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack) 
                       | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack)))));
    __Vtask_rev_regtb__DOT__apb_rd__0__d = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__readback_data;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v1 = 1U;
    rev_regtb__DOT__rd = __Vtask_rev_regtb__DOT__apb_rd__0__d;
    vlSelfRef.rev_regtb__DOT__checks = ((IData)(1U) 
                                        + vlSelfRef.rev_regtb__DOT__checks);
    if ((0U != (1U & rev_regtb__DOT__rd))) {
        vlSelfRef.rev_regtb__DOT__errs = ((IData)(1U) 
                                          + vlSelfRef.rev_regtb__DOT__errs);
        VL_WRITEF_NX("REGFAIL reset gcd_regs.CTRL @0x0: read %h expected 0 (mask 1)\n",1
                     , '#',32,rev_regtb__DOT__rd);
    } else {
        VL_WRITEF_NX("REGPASS reset gcd_regs.CTRL @0x0\n",0);
    }
    __Vtask_rev_regtb__DOT__apb_wr__1__d = 1U;
    __Vtask_rev_regtb__DOT__apb_wr__1__a = 0U;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         26);
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v2 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v1 = 1U;
    vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v1 
        = __Vtask_rev_regtb__DOT__apb_wr__1__a;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v1 = 1U;
    vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_pwdata__v0 
        = __Vtask_rev_regtb__DOT__apb_wr__1__d;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwdata__v0 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pstrb__v0 = 1U;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         27);
    do {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                             27);
    } while ((1U & (~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack) 
                       | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack)))));
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v3 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v2 = 1U;
    __Vtask_rev_regtb__DOT__apb_rd__2__a = 0U;
    __Vtask_rev_regtb__DOT__apb_rd__2__d = 0;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         30);
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v4 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v3 = 1U;
    vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v2 
        = __Vtask_rev_regtb__DOT__apb_rd__2__a;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v2 = 1U;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         31);
    do {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                             31);
    } while ((1U & (~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack) 
                       | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack)))));
    __Vtask_rev_regtb__DOT__apb_rd__2__d = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__readback_data;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v5 = 1U;
    rev_regtb__DOT__rd = __Vtask_rev_regtb__DOT__apb_rd__2__d;
    vlSelfRef.rev_regtb__DOT__checks = ((IData)(1U) 
                                        + vlSelfRef.rev_regtb__DOT__checks);
    if ((1U != (1U & rev_regtb__DOT__rd))) {
        vlSelfRef.rev_regtb__DOT__errs = ((IData)(1U) 
                                          + vlSelfRef.rev_regtb__DOT__errs);
        VL_WRITEF_NX("REGFAIL rw gcd_regs.CTRL @0x0: read %h wrote 1 (mask 1)\n",1
                     , '#',32,rev_regtb__DOT__rd);
    } else {
        VL_WRITEF_NX("REGPASS rw gcd_regs.CTRL @0x0\n",0);
    }
    __Vtask_rev_regtb__DOT__apb_rd__3__a = 4U;
    __Vtask_rev_regtb__DOT__apb_rd__3__d = 0;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         30);
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v6 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v4 = 1U;
    vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v3 
        = __Vtask_rev_regtb__DOT__apb_rd__3__a;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v3 = 1U;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         31);
    do {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                             31);
    } while ((1U & (~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack) 
                       | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack)))));
    __Vtask_rev_regtb__DOT__apb_rd__3__d = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__readback_data;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v7 = 1U;
    rev_regtb__DOT__rd = __Vtask_rev_regtb__DOT__apb_rd__3__d;
    vlSelfRef.rev_regtb__DOT__checks = ((IData)(1U) 
                                        + vlSelfRef.rev_regtb__DOT__checks);
    if ((0U != (4U & rev_regtb__DOT__rd))) {
        vlSelfRef.rev_regtb__DOT__errs = ((IData)(1U) 
                                          + vlSelfRef.rev_regtb__DOT__errs);
        VL_WRITEF_NX("REGFAIL reset gcd_regs.STATUS @0x4: read %h expected 0 (mask 4)\n",1
                     , '#',32,rev_regtb__DOT__rd);
    } else {
        VL_WRITEF_NX("REGPASS reset gcd_regs.STATUS @0x4\n",0);
    }
    __Vtask_rev_regtb__DOT__apb_rd__4__a = 0x18U;
    __Vtask_rev_regtb__DOT__apb_rd__4__d = 0;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         30);
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v8 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v5 = 1U;
    vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v4 
        = __Vtask_rev_regtb__DOT__apb_rd__4__a;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v4 = 1U;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         31);
    do {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                             31);
    } while ((1U & (~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack) 
                       | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack)))));
    __Vtask_rev_regtb__DOT__apb_rd__4__d = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__readback_data;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v9 = 1U;
    rev_regtb__DOT__rd = __Vtask_rev_regtb__DOT__apb_rd__4__d;
    vlSelfRef.rev_regtb__DOT__checks = ((IData)(1U) 
                                        + vlSelfRef.rev_regtb__DOT__checks);
    if ((0U != (0x000000ffU & rev_regtb__DOT__rd))) {
        vlSelfRef.rev_regtb__DOT__errs = ((IData)(1U) 
                                          + vlSelfRef.rev_regtb__DOT__errs);
        VL_WRITEF_NX("REGFAIL reset gcd_regs.RES_ADDR @0x18: read %h expected 0 (mask ff)\n",1
                     , '#',32,rev_regtb__DOT__rd);
    } else {
        VL_WRITEF_NX("REGPASS reset gcd_regs.RES_ADDR @0x18\n",0);
    }
    __Vtask_rev_regtb__DOT__apb_wr__5__d = 0x000000a5U;
    __Vtask_rev_regtb__DOT__apb_wr__5__a = 0x18U;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         26);
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v10 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v6 = 1U;
    vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v5 
        = __Vtask_rev_regtb__DOT__apb_wr__5__a;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v5 = 1U;
    vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_pwdata__v1 
        = __Vtask_rev_regtb__DOT__apb_wr__5__d;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwdata__v1 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pstrb__v1 = 1U;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         27);
    do {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                             27);
    } while ((1U & (~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack) 
                       | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack)))));
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v11 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v7 = 1U;
    __Vtask_rev_regtb__DOT__apb_rd__6__a = 0x18U;
    __Vtask_rev_regtb__DOT__apb_rd__6__d = 0;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         30);
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v12 = 1U;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v8 = 1U;
    vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v6 
        = __Vtask_rev_regtb__DOT__apb_rd__6__a;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v6 = 1U;
    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                     "@(posedge rev_regtb.clk)");
    co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                         nullptr, 
                                                         "@(posedge rev_regtb.clk)", 
                                                         "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                         31);
    do {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                                             31);
    } while ((1U & (~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack) 
                       | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack)))));
    __Vtask_rev_regtb__DOT__apb_rd__6__d = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__readback_data;
    vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v13 = 1U;
    rev_regtb__DOT__rd = __Vtask_rev_regtb__DOT__apb_rd__6__d;
    vlSelfRef.rev_regtb__DOT__checks = ((IData)(1U) 
                                        + vlSelfRef.rev_regtb__DOT__checks);
    if ((0x000000a5U != (0x000000ffU & rev_regtb__DOT__rd))) {
        vlSelfRef.rev_regtb__DOT__errs = ((IData)(1U) 
                                          + vlSelfRef.rev_regtb__DOT__errs);
        VL_WRITEF_NX("REGFAIL rw gcd_regs.RES_ADDR @0x18: read %h wrote a5 (mask ff)\n",1
                     , '#',32,rev_regtb__DOT__rd);
    } else {
        VL_WRITEF_NX("REGPASS rw gcd_regs.RES_ADDR @0x18\n",0);
    }
    VL_WRITEF_NX("REGTB checks=%0d errors=%0d\n",2, '~',32,vlSelfRef.rev_regtb__DOT__checks
                 , '~',32,vlSelfRef.rev_regtb__DOT__errs);
    VL_FINISH_MT("/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 51, "");
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__1(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__1\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    co_await vlSelfRef.__VdlySched.delay(0x000000012a05f200ULL, 
                                         nullptr, "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                         52);
    VL_WRITEF_NX("REGTB timeout\n",0);
    VL_FINISH_MT("/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 52, "");
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__2(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__2\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    while (VL_LIKELY(!vlSymsp->_vm_contextp__->gotFinish())) {
        co_await vlSelfRef.__VdlySched.delay(0x0000000000001388ULL, 
                                             nullptr, 
                                             "/Users/vmerugu/projects/CBflow_clone/workarea/gcd/reverse_blind/rev_regtb.sv", 
                                             24);
        vlSelfRef.rev_regtb__DOT__clk = (1U & (~ (IData)(vlSelfRef.rev_regtb__DOT__clk)));
    }
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__3(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__3\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    while (VL_LIKELY(!vlSymsp->_vm_contextp__->gotFinish())) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                                             69);
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb1_reg 
            = (1U != (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state));
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr1_reg 
            = vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx;
        if (VL_UNLIKELY(((((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT____Vcellinp__u_sram_job__csb0)) 
                           & (1U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state))) 
                          & ((0x000000ffU & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt)) 
                             == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx)))))) {
            VL_WRITEF_NX("%d WARNING: Writing and reading addr0=%b and addr1=%b simultaneously!\n",3
                         , '#',64,VL_TIME_UNITED_Q(1000)
                         , '#',8,(0x000000ffU & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt))
                         , '#',8,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx));
        }
        co_await vlSelfRef.__VdlySched.delay(0x00000000000003e8ULL, 
                                             nullptr, 
                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                             75);
        vlSelfRef.rev_regtb__DOT__dut__DOT__job_rd_data = 0U;
        if (VL_UNLIKELY(((1U & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb1_reg)))))) {
            VL_WRITEF_NX("%d Reading %m addr1=%b dout1=%b\n",4, 'M',vlSymsp->name(),"rev_regtb.dut.u_sram_job"
                         , '#',64,VL_TIME_UNITED_Q(1000)
                         , '#',8,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr1_reg)
                         , '#',32,vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem
                         [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr1_reg]);
        }
    }
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__4(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__4\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    while (VL_LIKELY(!vlSymsp->_vm_contextp__->gotFinish())) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                                             50);
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb0_reg 
            = vlSelfRef.rev_regtb__DOT__dut__DOT____Vcellinp__u_sram_job__csb0;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__web0_reg = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__wmask0_reg = 0x0fU;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg 
            = (0x000000ffU & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt));
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__din0_reg 
            = vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
            .__PVT__JOB_DATA.__PVT__data.__PVT__value;
        co_await vlSelfRef.__VdlySched.delay(0x00000000000003e8ULL, 
                                             nullptr, 
                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                             57);
        if (VL_UNLIKELY((((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb0_reg)) 
                          & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__web0_reg))))) {
            VL_WRITEF_NX("%d Reading %m addr0=%b dout0=%b\n",4, 'M',vlSymsp->name(),"rev_regtb.dut.u_sram_job"
                         , '#',64,VL_TIME_UNITED_Q(1000)
                         , '#',8,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg)
                         , '#',32,vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem
                         [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg]);
        }
        if (VL_UNLIKELY(((1U & ((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb0_reg)) 
                                & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__web0_reg))))))) {
            VL_WRITEF_NX("%d Writing %m addr0=%b din0=%b wmask0=%b\n",5, 'M',vlSymsp->name(),"rev_regtb.dut.u_sram_job"
                         , '#',64,VL_TIME_UNITED_Q(1000)
                         , '#',8,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg)
                         , '#',32,vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__din0_reg
                         , '#',4,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__wmask0_reg));
        }
    }
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__5(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__5\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    while (VL_LIKELY(!vlSymsp->_vm_contextp__->gotFinish())) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                                             69);
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb1_reg = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr1_reg 
            = vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
            .__PVT__RES_ADDR.__PVT__addr.__PVT__value;
        if (VL_UNLIKELY((((5U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)) 
                          & ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx) 
                             == vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
                             .__PVT__RES_ADDR.__PVT__addr
                             .__PVT__value))))) {
            VL_WRITEF_NX("%d WARNING: Writing and reading addr0=%b and addr1=%b simultaneously!\n",3
                         , '#',64,VL_TIME_UNITED_Q(1000)
                         , '#',8,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx)
                         , '#',8,vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
                         .__PVT__RES_ADDR.__PVT__addr
                         .__PVT__value);
        }
        co_await vlSelfRef.__VdlySched.delay(0x00000000000003e8ULL, 
                                             nullptr, 
                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                             75);
        vlSelfRef.rev_regtb__DOT__dut__DOT__res_rd_data = 0U;
        if (VL_UNLIKELY(((1U & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb1_reg)))))) {
            VL_WRITEF_NX("%d Reading %m addr1=%b dout1=%b\n",4, 'M',vlSymsp->name(),"rev_regtb.dut.u_sram_res"
                         , '#',64,VL_TIME_UNITED_Q(1000)
                         , '#',8,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr1_reg)
                         , '#',32,vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem
                         [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr1_reg]);
        }
    }
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__6(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__6\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    while (VL_LIKELY(!vlSymsp->_vm_contextp__->gotFinish())) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(vlSelf, 
                                                         "@(posedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3f0__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(posedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                                             50);
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb0_reg 
            = (5U != (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state));
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__web0_reg = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__wmask0_reg = 0x0fU;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg 
            = vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__din0_reg 
            = vlSelfRef.rev_regtb__DOT__dut__DOT__a;
        co_await vlSelfRef.__VdlySched.delay(0x00000000000003e8ULL, 
                                             nullptr, 
                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                             57);
        if (VL_UNLIKELY((((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb0_reg)) 
                          & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__web0_reg))))) {
            VL_WRITEF_NX("%d Reading %m addr0=%b dout0=%b\n",4, 'M',vlSymsp->name(),"rev_regtb.dut.u_sram_res"
                         , '#',64,VL_TIME_UNITED_Q(1000)
                         , '#',8,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg)
                         , '#',32,vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem
                         [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg]);
        }
        if (VL_UNLIKELY(((1U & ((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb0_reg)) 
                                & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__web0_reg))))))) {
            VL_WRITEF_NX("%d Writing %m addr0=%b din0=%b wmask0=%b\n",5, 'M',vlSymsp->name(),"rev_regtb.dut.u_sram_res"
                         , '#',64,VL_TIME_UNITED_Q(1000)
                         , '#',8,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg)
                         , '#',32,vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__din0_reg
                         , '#',4,(IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__wmask0_reg));
        }
    }
    co_return;
}

void Vrev_regtb___024root____VbeforeTrig_h23d1c3af__0(Vrev_regtb___024root* vlSelf, const char* __VeventDescription);
VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__7____Vfork_4__0(Vrev_regtb___024root* vlSelf);

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__7(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__7\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    while (VL_LIKELY(!vlSymsp->_vm_contextp__->gotFinish())) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3af__0(vlSelf, 
                                                         "@(negedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3af__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(negedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                                             108);
        if ((1U & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb1_reg)))) {
            vlSelfRef.__Vintraval_hfaadcdc4__0 = vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem
                [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr1_reg];
            Vrev_regtb___024root___eval_initial__TOP__Vtiming__7____Vfork_4__0(vlSelf);
        }
    }
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__7____Vfork_4__0(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__7____Vfork_4__0\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    co_await vlSelfRef.__VdlySched.delay(0x0000000000000bb8ULL, 
                                         nullptr, "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                         111);
    vlSelfRef.__VdlyVal__rev_regtb__DOT__dut__DOT__job_rd_data__v0 
        = vlSelfRef.__Vintraval_hfaadcdc4__0;
    vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__job_rd_data__v0 = 1U;
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__8____Vfork_3__0(Vrev_regtb___024root* vlSelf);

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__8(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__8\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    while (VL_LIKELY(!vlSymsp->_vm_contextp__->gotFinish())) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3af__0(vlSelf, 
                                                         "@(negedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3af__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(negedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                                             100);
        if (((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb0_reg)) 
             & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__web0_reg))) {
            vlSelfRef.__Vintraval_hd90f5570__0 = vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem
                [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg];
            Vrev_regtb___024root___eval_initial__TOP__Vtiming__8____Vfork_3__0(vlSelf);
        }
    }
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__8____Vfork_3__0(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__8____Vfork_3__0\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    IData/*31:0*/ __VdlyVal__rev_regtb__DOT__dut__DOT__u_sram_job__DOT__dout0__v0;
    __VdlyVal__rev_regtb__DOT__dut__DOT__u_sram_job__DOT__dout0__v0 = 0;
    // Body
    co_await vlSelfRef.__VdlySched.delay(0x0000000000000bb8ULL, 
                                         nullptr, "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                         103);
    __VdlyVal__rev_regtb__DOT__dut__DOT__u_sram_job__DOT__dout0__v0 
        = vlSelfRef.__Vintraval_hd90f5570__0;
    vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__u_sram_job__DOT__dout0__v0 = 1U;
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__9____Vfork_2__0(Vrev_regtb___024root* vlSelf);

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__9(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__9\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    while (VL_LIKELY(!vlSymsp->_vm_contextp__->gotFinish())) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3af__0(vlSelf, 
                                                         "@(negedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3af__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(negedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                                             108);
        if ((1U & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb1_reg)))) {
            vlSelfRef.__Vintraval_hbaad104c__0 = vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem
                [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr1_reg];
            Vrev_regtb___024root___eval_initial__TOP__Vtiming__9____Vfork_2__0(vlSelf);
        }
    }
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__9____Vfork_2__0(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__9____Vfork_2__0\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    co_await vlSelfRef.__VdlySched.delay(0x0000000000000bb8ULL, 
                                         nullptr, "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                         111);
    vlSelfRef.__VdlyVal__rev_regtb__DOT__dut__DOT__res_rd_data__v0 
        = vlSelfRef.__Vintraval_hbaad104c__0;
    vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__res_rd_data__v0 = 1U;
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__10____Vfork_1__0(Vrev_regtb___024root* vlSelf);

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__10(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__10\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    while (VL_LIKELY(!vlSymsp->_vm_contextp__->gotFinish())) {
        Vrev_regtb___024root____VbeforeTrig_h23d1c3af__0(vlSelf, 
                                                         "@(negedge rev_regtb.clk)");
        co_await vlSelfRef.__VtrigSched_h23d1c3af__0.trigger(0U, 
                                                             nullptr, 
                                                             "@(negedge rev_regtb.clk)", 
                                                             "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                                             100);
        if (((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb0_reg)) 
             & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__web0_reg))) {
            vlSelfRef.__Vintraval_hea2fa273__0 = vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem
                [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg];
            Vrev_regtb___024root___eval_initial__TOP__Vtiming__10____Vfork_1__0(vlSelf);
        }
    }
    co_return;
}

VlCoroutine Vrev_regtb___024root___eval_initial__TOP__Vtiming__10____Vfork_1__0(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_initial__TOP__Vtiming__10____Vfork_1__0\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    IData/*31:0*/ __VdlyVal__rev_regtb__DOT__dut__DOT__u_sram_res__DOT__dout0__v0;
    __VdlyVal__rev_regtb__DOT__dut__DOT__u_sram_res__DOT__dout0__v0 = 0;
    // Body
    co_await vlSelfRef.__VdlySched.delay(0x0000000000000bb8ULL, 
                                         nullptr, "/Users/vmerugu/eda/lib_tags/skywater_130nm/OSS4/memory/verilog/sky130_sram_1kbyte_1rw1r_32x256_8.v", 
                                         103);
    __VdlyVal__rev_regtb__DOT__dut__DOT__u_sram_res__DOT__dout0__v0 
        = vlSelfRef.__Vintraval_hea2fa273__0;
    vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__u_sram_res__DOT__dout0__v0 = 1U;
    co_return;
}

bool Vrev_regtb___024root___trigger_anySet__ico(const VlUnpacked<QData/*63:0*/, 1> &in) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___trigger_anySet__ico\n"); );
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

bool Vrev_regtb___024root___trigger_anySet__act(const VlUnpacked<QData/*63:0*/, 1> &in) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___trigger_anySet__act\n"); );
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

void Vrev_regtb___024root___act_comb__TOP__1(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___act_comb__TOP__1\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c = 0;
    IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var = 0;
    // Body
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
}

void Vrev_regtb___024root___nba_sequent__TOP__0(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___nba_sequent__TOP__0\n"); );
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
    IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk8__DOT__load_next_c = 0;
    CData/*7:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk9__DOT__load_next_c = 0;
    CData/*2:0*/ __Vdly__rev_regtb__DOT__dut__DOT__state;
    __Vdly__rev_regtb__DOT__dut__DOT__state = 0;
    CData/*0:0*/ __Vdly__rev_regtb__DOT__dut__DOT__q_mode;
    __Vdly__rev_regtb__DOT__dut__DOT__q_mode = 0;
    SData/*15:0*/ __Vdly__rev_regtb__DOT__dut__DOT__a;
    __Vdly__rev_regtb__DOT__dut__DOT__a = 0;
    SData/*15:0*/ __Vdly__rev_regtb__DOT__dut__DOT__b;
    __Vdly__rev_regtb__DOT__dut__DOT__b = 0;
    CData/*7:0*/ __Vdly__rev_regtb__DOT__dut__DOT__job_idx;
    __Vdly__rev_regtb__DOT__dut__DOT__job_idx = 0;
    SData/*8:0*/ __Vdly__rev_regtb__DOT__dut__DOT__res_cnt;
    __Vdly__rev_regtb__DOT__dut__DOT__res_cnt = 0;
    SData/*8:0*/ __Vdly__rev_regtb__DOT__dut__DOT__job_cnt;
    __Vdly__rev_regtb__DOT__dut__DOT__job_cnt = 0;
    SData/*15:0*/ __Vdly__rev_regtb__DOT__dut__DOT__op_count;
    __Vdly__rev_regtb__DOT__dut__DOT__op_count = 0;
    CData/*0:0*/ __Vdly__rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active;
    __Vdly__rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active = 0;
    // Body
    __Vdly__rev_regtb__DOT__dut__DOT__op_count = vlSelfRef.rev_regtb__DOT__dut__DOT__op_count;
    __Vdly__rev_regtb__DOT__dut__DOT__job_cnt = vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt;
    __Vdly__rev_regtb__DOT__dut__DOT__a = vlSelfRef.rev_regtb__DOT__dut__DOT__a;
    __Vdly__rev_regtb__DOT__dut__DOT__b = vlSelfRef.rev_regtb__DOT__dut__DOT__b;
    __Vdly__rev_regtb__DOT__dut__DOT__q_mode = vlSelfRef.rev_regtb__DOT__dut__DOT__q_mode;
    __Vdly__rev_regtb__DOT__dut__DOT__res_cnt = vlSelfRef.rev_regtb__DOT__dut__DOT__res_cnt;
    __Vdly__rev_regtb__DOT__dut__DOT__job_idx = vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx;
    __Vdly__rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active;
    __Vdly__rev_regtb__DOT__dut__DOT__state = vlSelfRef.rev_regtb__DOT__dut__DOT__state;
    if (vlSelfRef.rev_regtb__DOT__reset) {
        __Vdly__rev_regtb__DOT__dut__DOT__op_count = 0U;
        __Vdly__rev_regtb__DOT__dut__DOT__job_cnt = 0U;
        __Vdly__rev_regtb__DOT__dut__DOT__state = 0U;
        __Vdly__rev_regtb__DOT__dut__DOT__q_mode = 0U;
        __Vdly__rev_regtb__DOT__dut__DOT__a = 0U;
        __Vdly__rev_regtb__DOT__dut__DOT__b = 0U;
        __Vdly__rev_regtb__DOT__dut__DOT__job_idx = 0U;
        __Vdly__rev_regtb__DOT__dut__DOT__res_cnt = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__last_result = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__start_pend = 0U;
        __Vdly__rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__irq_en.__PVT__value = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__cnt_clr.__PVT__value = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__start.__PVT__value = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__q_clr.__PVT__value = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__STATUS.__PVT__irq.__PVT__value = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__JOB_DATA.__PVT__data.__PVT__value = 0U;
        vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__RES_ADDR.__PVT__addr.__PVT__value = 0U;
    } else {
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
            .__PVT__CTRL.__PVT__cnt_clr.__PVT__value) {
            __Vdly__rev_regtb__DOT__dut__DOT__op_count = 0U;
        } else if (vlSelfRef.rev_regtb__DOT__dut__DOT__done_op) {
            __Vdly__rev_regtb__DOT__dut__DOT__op_count 
                = (0x0000ffffU & ((IData)(1U) + (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__op_count)));
        }
        if ((4U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state))) {
            if ((2U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state))) {
                __Vdly__rev_regtb__DOT__dut__DOT__state = 0U;
            } else if ((1U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state))) {
                __Vdly__rev_regtb__DOT__dut__DOT__res_cnt 
                    = (0x000001ffU & ((IData)(1U) + (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__res_cnt)));
                if (vlSelfRef.rev_regtb__DOT__dut__DOT__q_last) {
                    __Vdly__rev_regtb__DOT__dut__DOT__q_mode = 0U;
                    __Vdly__rev_regtb__DOT__dut__DOT__state = 0U;
                } else {
                    __Vdly__rev_regtb__DOT__dut__DOT__job_idx 
                        = (0x000000ffU & ((IData)(1U) 
                                          + (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx)));
                    __Vdly__rev_regtb__DOT__dut__DOT__state = 1U;
                }
            } else if (vlSelfRef.rev_regtb__DOT__resp_rdy) {
                __Vdly__rev_regtb__DOT__dut__DOT__state = 0U;
            }
        } else if ((2U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state))) {
            if ((1U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state))) {
                if (((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__a) 
                     < (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__b))) {
                    __Vdly__rev_regtb__DOT__dut__DOT__b 
                        = vlSelfRef.rev_regtb__DOT__dut__DOT__a;
                    __Vdly__rev_regtb__DOT__dut__DOT__a 
                        = vlSelfRef.rev_regtb__DOT__dut__DOT__b;
                } else if ((0U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__b))) {
                    __Vdly__rev_regtb__DOT__dut__DOT__state 
                        = ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__q_mode)
                            ? 5U : 4U);
                } else {
                    __Vdly__rev_regtb__DOT__dut__DOT__a 
                        = (0x0000ffffU & ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__a) 
                                          - (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__b)));
                }
            } else {
                __Vdly__rev_regtb__DOT__dut__DOT__a 
                    = (vlSelfRef.rev_regtb__DOT__dut__DOT__job_rd_data 
                       >> 0x10U);
                __Vdly__rev_regtb__DOT__dut__DOT__b 
                    = (0x0000ffffU & vlSelfRef.rev_regtb__DOT__dut__DOT__job_rd_data);
                __Vdly__rev_regtb__DOT__dut__DOT__state = 3U;
            }
        } else if ((1U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state))) {
            __Vdly__rev_regtb__DOT__dut__DOT__state = 2U;
        } else if (vlSelfRef.rev_regtb__DOT__dut__DOT__start_q) {
            __Vdly__rev_regtb__DOT__dut__DOT__q_mode = 1U;
            __Vdly__rev_regtb__DOT__dut__DOT__job_idx = 0U;
            __Vdly__rev_regtb__DOT__dut__DOT__res_cnt = 0U;
            __Vdly__rev_regtb__DOT__dut__DOT__state = 1U;
        } else if (((IData)(vlSelfRef.rev_regtb__DOT__req_val) 
                    & ((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__start_q)) 
                       & (0U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state))))) {
            __Vdly__rev_regtb__DOT__dut__DOT__q_mode = 0U;
            __Vdly__rev_regtb__DOT__dut__DOT__a = (vlSelfRef.rev_regtb__DOT__req_msg 
                                                   >> 0x10U);
            __Vdly__rev_regtb__DOT__dut__DOT__b = (0x0000ffffU 
                                                   & vlSelfRef.rev_regtb__DOT__req_msg);
            __Vdly__rev_regtb__DOT__dut__DOT__state = 3U;
        }
        if ((vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
             .__PVT__CTRL.__PVT__q_clr.__PVT__value 
             & (0U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)))) {
            __Vdly__rev_regtb__DOT__dut__DOT__job_cnt = 0U;
            __Vdly__rev_regtb__DOT__dut__DOT__res_cnt = 0U;
        } else if (((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__push_d) 
                    & (~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt) 
                          >> 8U)))) {
            __Vdly__rev_regtb__DOT__dut__DOT__job_cnt 
                = (0x000001ffU & ((IData)(1U) + (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt)));
        }
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__done_op) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__last_result 
                = vlSelfRef.rev_regtb__DOT__dut__DOT__a;
        }
        if ((0U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state))) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__start_pend = 0U;
        } else if (vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
                   .__PVT__CTRL.__PVT__start.__PVT__value) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__start_pend = 1U;
        }
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req = 0U;
            if (((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack) 
                 | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack))) {
                __Vdly__rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active = 0U;
            }
        } else if (vlSelfRef.rev_regtb__DOT__s_apb_psel) {
            __Vdly__rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active = 1U;
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req = 1U;
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr 
                = vlSelfRef.rev_regtb__DOT__s_apb_pwrite;
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr 
                = (0x0000003cU & (IData)(vlSelfRef.rev_regtb__DOT__s_apb_paddr));
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data 
                = vlSelfRef.rev_regtb__DOT__s_apb_pwdata;
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten 
                = ((0xffff0000U & vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten) 
                   | ((0x0000ff00U & ((- (IData)((1U 
                                                  & ((IData)(vlSelfRef.rev_regtb__DOT__s_apb_pstrb) 
                                                     >> 1U)))) 
                                      << 8U)) | (0x000000ffU 
                                                 & (- (IData)(
                                                              (1U 
                                                               & (IData)(vlSelfRef.rev_regtb__DOT__s_apb_pstrb)))))));
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten 
                = ((0x0000ffffU & vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten) 
                   | (((0x0000ff00U & ((- (IData)((1U 
                                                   & ((IData)(vlSelfRef.rev_regtb__DOT__s_apb_pstrb) 
                                                      >> 3U)))) 
                                       << 8U)) | (0x000000ffU 
                                                  & (- (IData)(
                                                               (1U 
                                                                & ((IData)(vlSelfRef.rev_regtb__DOT__s_apb_pstrb) 
                                                                   >> 2U)))))) 
                      << 0x00000010U));
        }
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
            .__PVT__CTRL.__PVT__irq_en.__PVT__load_next) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__irq_en.__PVT__value 
                = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
                .__PVT__CTRL.__PVT__irq_en.__PVT__next;
        }
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
            .__PVT__CTRL.__PVT__cnt_clr.__PVT__load_next) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__cnt_clr.__PVT__value 
                = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
                .__PVT__CTRL.__PVT__cnt_clr.__PVT__next;
        }
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
            .__PVT__CTRL.__PVT__start.__PVT__load_next) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__start.__PVT__value 
                = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
                .__PVT__CTRL.__PVT__start.__PVT__next;
        }
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
            .__PVT__CTRL.__PVT__q_clr.__PVT__load_next) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__CTRL.__PVT__q_clr.__PVT__value 
                = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
                .__PVT__CTRL.__PVT__q_clr.__PVT__next;
        }
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
            .__PVT__STATUS.__PVT__irq.__PVT__load_next) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__STATUS.__PVT__irq.__PVT__value 
                = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
                .__PVT__STATUS.__PVT__irq.__PVT__next;
        }
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
            .__PVT__JOB_DATA.__PVT__data.__PVT__load_next) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__JOB_DATA.__PVT__data.__PVT__value 
                = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
                .__PVT__JOB_DATA.__PVT__data.__PVT__next;
        }
        if (vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
            .__PVT__RES_ADDR.__PVT__addr.__PVT__load_next) {
            vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage.__PVT__RES_ADDR.__PVT__addr.__PVT__value 
                = vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo
                .__PVT__RES_ADDR.__PVT__addr.__PVT__next;
        }
    }
    vlSelfRef.rev_regtb__DOT__dut__DOT__op_count = __Vdly__rev_regtb__DOT__dut__DOT__op_count;
    vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt = __Vdly__rev_regtb__DOT__dut__DOT__job_cnt;
    vlSelfRef.rev_regtb__DOT__dut__DOT__b = __Vdly__rev_regtb__DOT__dut__DOT__b;
    vlSelfRef.rev_regtb__DOT__dut__DOT__q_mode = __Vdly__rev_regtb__DOT__dut__DOT__q_mode;
    vlSelfRef.rev_regtb__DOT__dut__DOT__res_cnt = __Vdly__rev_regtb__DOT__dut__DOT__res_cnt;
    vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx = __Vdly__rev_regtb__DOT__dut__DOT__job_idx;
    vlSelfRef.rev_regtb__DOT__dut__DOT__a = __Vdly__rev_regtb__DOT__dut__DOT__a;
    vlSelfRef.rev_regtb__DOT__dut__DOT__state = __Vdly__rev_regtb__DOT__dut__DOT__state;
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active 
        = __Vdly__rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active;
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pstrb__v0) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pstrb__v0 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pstrb = 0x0fU;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pstrb__v1) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pstrb__v1 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pstrb = 0x0fU;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwdata__v0) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwdata__v0 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwdata = vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_pwdata__v0;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwdata__v1) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwdata__v1 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwdata = vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_pwdata__v1;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v0) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v0 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v1) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v1 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 1U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v2) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v2 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v3) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v3 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v4) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v4 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v5) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v5 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v6) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v6 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 1U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v7) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v7 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v8) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_pwrite__v8 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_pwrite = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v0) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v0 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_paddr = vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v0;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v1) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v1 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_paddr = vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v1;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v2) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v2 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_paddr = vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v2;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v3) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v3 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_paddr = vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v3;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v4) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v4 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_paddr = vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v4;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v5) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v5 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_paddr = vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v5;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v6) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_paddr__v6 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_paddr = vlSelfRef.__VdlyVal__rev_regtb__DOT__s_apb_paddr__v6;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v0) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v0 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 1U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v1) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v1 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v2) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v2 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 1U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v3) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v3 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v4) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v4 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 1U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v5) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v5 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v6) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v6 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 1U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v7) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v7 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v8) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v8 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 1U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v9) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v9 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v10) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v10 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 1U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v11) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v11 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 0U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v12) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v12 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 1U;
    }
    if (vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v13) {
        vlSelfRef.__VdlySet__rev_regtb__DOT__s_apb_psel__v13 = 0U;
        vlSelfRef.rev_regtb__DOT__s_apb_psel = 0U;
    }
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__OPCOUNT.__PVT__count.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__op_count;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__JOB_COUNT.__PVT__count.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt;
    vlSelfRef.rev_regtb__DOT__dut__DOT__push_d = ((1U 
                                                   & (~ (IData)(vlSelfRef.rev_regtb__DOT__reset))) 
                                                  && vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
                                                  .__PVT__JOB_DATA
                                                  .__PVT__data
                                                  .__PVT__swmod);
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__q_busy.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__q_mode;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RES_COUNT.__PVT__count.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__res_cnt;
    vlSelfRef.rev_regtb__DOT__dut__DOT__q_last = ((0x000001ffU 
                                                   & ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt) 
                                                      - (IData)(1U))) 
                                                  == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_idx));
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RESULT.__PVT__value.__PVT__next 
        = vlSelfRef.rev_regtb__DOT__dut__DOT__last_result;
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__busy.__PVT__next 
        = ((0U != (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)) 
           & (4U != (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__STATUS.__PVT__done.__PVT__next 
        = (4U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state));
    rev_regtb__DOT__dut__DOT__resp_fire = ((IData)(vlSelfRef.rev_regtb__DOT__resp_rdy) 
                                           & (4U == (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__state)));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack 
        = ((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr)) 
           & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req));
    vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack 
        = ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req) 
           & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr));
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
    vlSelfRef.rev_regtb__DOT__dut__DOT____Vcellinp__u_sram_job__csb0 
        = (1U & (~ ((~ ((IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt) 
                        >> 8U)) & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__push_d))));
    vlSelfRef.rev_regtb__DOT__dut__DOT__start_q = (
                                                   (vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_out
                                                    .__PVT__CTRL
                                                    .__PVT__start
                                                    .__PVT__value 
                                                    | (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__start_pend)) 
                                                   & (0U 
                                                      != (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__job_cnt)));
}

void Vrev_regtb___024root___nba_comb__TOP__0(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___nba_comb__TOP__0\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__next_c = 0;
    CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk7__DOT__load_next_c = 0;
    IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var;
    rev_regtb__DOT__dut__DOT__u_regs__DOT__unnamedblk10__DOT__readback_data_var = 0;
    // Body
    vlSelfRef.rev_regtb__DOT__dut__DOT__hwif_in.__PVT__RES_DATA.__PVT__data.__PVT__next 
        = (0x0000ffffU & vlSelfRef.rev_regtb__DOT__dut__DOT__res_rd_data);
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
}

void Vrev_regtb___024root___eval_body__nba(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_body__nba\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    if ((1ULL & vlSelfRef.__VnbaTriggered[0U])) {
        Vrev_regtb___024root___nba_sequent__TOP__0(vlSelf);
    }
    if ((6ULL & vlSelfRef.__VnbaTriggered[0U])) {
        {
            // Inlined CFunc: _nba_sequent__TOP__1
            if (vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__u_sram_job__DOT__dout0__v0) {
                vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__u_sram_job__DOT__dout0__v0 = 0U;
            }
            if (vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__u_sram_res__DOT__dout0__v0) {
                vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__u_sram_res__DOT__dout0__v0 = 0U;
            }
            if (vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__res_rd_data__v0) {
                vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__res_rd_data__v0 = 0U;
                vlSelfRef.rev_regtb__DOT__dut__DOT__res_rd_data 
                    = vlSelfRef.__VdlyVal__rev_regtb__DOT__dut__DOT__res_rd_data__v0;
            }
            if (vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__job_rd_data__v0) {
                vlSelfRef.__VdlySet__rev_regtb__DOT__dut__DOT__job_rd_data__v0 = 0U;
                vlSelfRef.rev_regtb__DOT__dut__DOT__job_rd_data 
                    = vlSelfRef.__VdlyVal__rev_regtb__DOT__dut__DOT__job_rd_data__v0;
            }
        }
    }
    if ((2ULL & vlSelfRef.__VnbaTriggered[0U])) {
        {
            // Inlined CFunc: _nba_sequent__TOP__2
            if ((1U & ((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb0_reg)) 
                       & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__web0_reg))))) {
                if ((1U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__wmask0_reg))) {
                    vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem[vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg] 
                        = ((0xffffff00U & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem
                            [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg]) 
                           | (0x000000ffU & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__din0_reg));
                }
                if ((2U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__wmask0_reg))) {
                    vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem[vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg] 
                        = ((0xffff00ffU & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem
                            [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg]) 
                           | (0x0000ff00U & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__din0_reg));
                }
                if ((4U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__wmask0_reg))) {
                    vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem[vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg] 
                        = ((0xff00ffffU & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem
                            [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg]) 
                           | (0x00ff0000U & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__din0_reg));
                }
                if ((8U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__wmask0_reg))) {
                    vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem[vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg] 
                        = ((0x00ffffffU & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem
                            [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg]) 
                           | (0xff000000U & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_res__DOT__din0_reg));
                }
            }
            if ((1U & ((~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb0_reg)) 
                       & (~ (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__web0_reg))))) {
                if ((1U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__wmask0_reg))) {
                    vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem[vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg] 
                        = ((0xffffff00U & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem
                            [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg]) 
                           | (0x000000ffU & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__din0_reg));
                }
                if ((2U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__wmask0_reg))) {
                    vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem[vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg] 
                        = ((0xffff00ffU & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem
                            [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg]) 
                           | (0x0000ff00U & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__din0_reg));
                }
                if ((4U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__wmask0_reg))) {
                    vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem[vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg] 
                        = ((0xff00ffffU & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem
                            [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg]) 
                           | (0x00ff0000U & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__din0_reg));
                }
                if ((8U & (IData)(vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__wmask0_reg))) {
                    vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem[vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg] 
                        = ((0x00ffffffU & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem
                            [vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg]) 
                           | (0xff000000U & vlSelfRef.rev_regtb__DOT__dut__DOT__u_sram_job__DOT__din0_reg));
                }
            }
        }
    }
    if ((7ULL & vlSelfRef.__VnbaTriggered[0U])) {
        Vrev_regtb___024root___nba_comb__TOP__0(vlSelf);
    }
}

void Vrev_regtb___024root___timing_ready(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___timing_ready\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    if ((1ULL & vlSelfRef.__VactTriggered[0U])) {
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready("@(posedge rev_regtb.clk)");
    }
    if ((2ULL & vlSelfRef.__VactTriggered[0U])) {
        vlSelfRef.__VtrigSched_h23d1c3af__0.ready("@(negedge rev_regtb.clk)");
    }
}

void Vrev_regtb___024root___timing_resume(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___timing_resume\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Body
    vlSelfRef.__VtrigSched_h23d1c3f0__0.moveToResumeQueue(
                                                          "@(posedge rev_regtb.clk)");
    vlSelfRef.__VtrigSched_h23d1c3af__0.moveToResumeQueue(
                                                          "@(negedge rev_regtb.clk)");
    vlSelfRef.__VtrigSched_h23d1c3f0__0.resume("@(posedge rev_regtb.clk)");
    vlSelfRef.__VtrigSched_h23d1c3af__0.resume("@(negedge rev_regtb.clk)");
    if ((4ULL & vlSelfRef.__VactTriggered[0U])) {
        vlSelfRef.__VdlySched.resume();
    }
}

void Vrev_regtb___024root___trigger_orInto__act_vec_vec(VlUnpacked<QData/*63:0*/, 1> &out, const VlUnpacked<QData/*63:0*/, 1> &in) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___trigger_orInto__act_vec_vec\n"); );
    // Locals
    IData/*31:0*/ n;
    // Body
    n = 0U;
    do {
        out[n] = (out[n] | in[n]);
        n = ((IData)(1U) + n);
    } while ((0U >= n));
}

void Vrev_regtb___024root___trigger_clear__act(VlUnpacked<QData/*63:0*/, 1> &out) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___trigger_clear__act\n"); );
    // Locals
    IData/*31:0*/ n;
    // Body
    n = 0U;
    do {
        out[n] = 0ULL;
        n = ((IData)(1U) + n);
    } while ((1U > n));
}

void Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0(Vrev_regtb___024root* vlSelf, const char* __VeventDescription) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root____VbeforeTrig_h23d1c3f0__0\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    VlUnpacked<QData/*63:0*/, 1> __VTmp;
    // Body
    __VTmp[0U] = (QData)((IData)(((((~ (IData)(vlSelfRef.rev_regtb__DOT__clk)) 
                                    & (IData)(vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0)) 
                                   << 1U) | ((IData)(vlSelfRef.rev_regtb__DOT__clk) 
                                             & (~ (IData)(vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0))))));
    vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0 
        = vlSelfRef.rev_regtb__DOT__clk;
    if ((1ULL & __VTmp[0U])) {
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
    }
    if ((2ULL & __VTmp[0U])) {
        vlSelfRef.__VtrigSched_h23d1c3af__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3af__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3af__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3af__0.ready(__VeventDescription);
    }
    vlSelfRef.__VactTriggeredAcc[0U] = (vlSelfRef.__VactTriggeredAcc[0U] 
                                        | __VTmp[0U]);
}

void Vrev_regtb___024root____VbeforeTrig_h23d1c3af__0(Vrev_regtb___024root* vlSelf, const char* __VeventDescription) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root____VbeforeTrig_h23d1c3af__0\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
    // Locals
    VlUnpacked<QData/*63:0*/, 1> __VTmp;
    // Body
    __VTmp[0U] = (QData)((IData)(((((~ (IData)(vlSelfRef.rev_regtb__DOT__clk)) 
                                    & (IData)(vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0)) 
                                   << 1U) | ((IData)(vlSelfRef.rev_regtb__DOT__clk) 
                                             & (~ (IData)(vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0))))));
    vlSelfRef.__Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0 
        = vlSelfRef.rev_regtb__DOT__clk;
    if ((1ULL & __VTmp[0U])) {
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3f0__0.ready(__VeventDescription);
    }
    if ((2ULL & __VTmp[0U])) {
        vlSelfRef.__VtrigSched_h23d1c3af__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3af__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3af__0.ready(__VeventDescription);
        vlSelfRef.__VtrigSched_h23d1c3af__0.ready(__VeventDescription);
    }
    vlSelfRef.__VactTriggeredAcc[0U] = (vlSelfRef.__VactTriggeredAcc[0U] 
                                        | __VTmp[0U]);
}

#ifdef VL_DEBUG
void Vrev_regtb___024root___eval_debug_assertions(Vrev_regtb___024root* vlSelf) {
    VL_DEBUG_IF(VL_DBG_MSGF("+    Vrev_regtb___024root___eval_debug_assertions\n"); );
    Vrev_regtb__Syms* const __restrict vlSymsp VL_ATTR_UNUSED = vlSelf->vlSymsp;
    auto& vlSelfRef = std::ref(*vlSelf).get();
}
#endif  // VL_DEBUG
