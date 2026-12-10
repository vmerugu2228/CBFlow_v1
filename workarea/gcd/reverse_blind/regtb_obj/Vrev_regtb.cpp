// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Model implementation (design independent parts)

#include "Vrev_regtb__pch.h"

//============================================================
// Constructors

Vrev_regtb::Vrev_regtb(VerilatedContext* _vcontextp__, const char* _vcname__)
    : VerilatedModel{*_vcontextp__}
    , vlSymsp{new Vrev_regtb__Syms(contextp(), _vcname__, this)}
    , m_evalLoop{*this, /*convergeLimit:*/ 10000}
    , __PVT__gcd_regs_pkg{vlSymsp->TOP.__PVT__gcd_regs_pkg}
    , rootp{&(vlSymsp->TOP)}
{
    // Register model with the context
    contextp()->addModel(this);
}

Vrev_regtb::Vrev_regtb(const char* _vcname__)
    : Vrev_regtb(Verilated::threadContextp(), _vcname__)
{
}

//============================================================
// Destructor

Vrev_regtb::~Vrev_regtb() {
    delete vlSymsp;
}

//============================================================
// Evaluation function

#ifdef VL_DEBUG
void Vrev_regtb___024root___eval_debug_assertions(Vrev_regtb___024root* vlSelf);
#endif  // VL_DEBUG
VL_ATTR_COLD void Vrev_regtb___024root___eval_static(Vrev_regtb___024root* vlSelf);
void Vrev_regtb___024root___eval_initial(Vrev_regtb___024root* vlSelf);
VL_ATTR_COLD bool Vrev_regtb___024root___eval_stl(Vrev_regtb___024root* vlSelf, CData/*0:0*/ firstIteration);
void Vrev_regtb___024root___eval_sample(Vrev_regtb___024root* vlSelf);
bool Vrev_regtb___024root___eval_ico(Vrev_regtb___024root* vlSelf, CData/*0:0*/ firstIteration);
bool Vrev_regtb___024root___eval_act(Vrev_regtb___024root* vlSelf);
bool Vrev_regtb___024root___eval_inact(Vrev_regtb___024root* vlSelf);
bool Vrev_regtb___024root___eval_nba(Vrev_regtb___024root* vlSelf);
bool Vrev_regtb___024root___eval_obs(Vrev_regtb___024root* vlSelf);
bool Vrev_regtb___024root___eval_react(Vrev_regtb___024root* vlSelf);
void Vrev_regtb___024root___eval_postponed(Vrev_regtb___024root* vlSelf);
VL_ATTR_COLD void Vrev_regtb___024root___eval_final(Vrev_regtb___024root* vlSelf);
VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__stl(Vrev_regtb___024root* vlSelf);
VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__ico(Vrev_regtb___024root* vlSelf);
VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__act(Vrev_regtb___024root* vlSelf);
VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__nba(Vrev_regtb___024root* vlSelf);
VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__obs(Vrev_regtb___024root* vlSelf);
VL_ATTR_COLD void Vrev_regtb___024root___eval_dump_triggers__react(Vrev_regtb___024root* vlSelf);

void Vrev_regtb::eval_step() {
    VL_DEBUG_IF(VL_DBG_MSGF("+++++TOP Evaluate Vrev_regtb::eval_step\n"); );
    m_evalLoop.eval();
}

void Vrev_regtb::evalBegin() {
#ifdef VL_DEBUG
    // Debug assertions
    Vrev_regtb___024root___eval_debug_assertions(&(vlSymsp->TOP));
#endif  // VL_DEBUG
    vlSymsp->__Vm_deleter.deleteAll();
}

void Vrev_regtb::evalEnd() {
    // Evaluate cleanup
    Verilated::endOfEval(vlSymsp->__Vm_evalMsgQp);
    vlSymsp->TOP.__VdlySched.cleanupForevered();
}

void Vrev_regtb::evalStatic() {
    Vrev_regtb___024root___eval_static(&(vlSymsp->TOP));
}

void Vrev_regtb::evalInitial() {
    Vrev_regtb___024root___eval_initial(&(vlSymsp->TOP));
}

bool Vrev_regtb::evalStl(bool firstIteration) {
    return Vrev_regtb___024root___eval_stl(&(vlSymsp->TOP), firstIteration);
}

void Vrev_regtb::evalSample() {
    Vrev_regtb___024root___eval_sample(&(vlSymsp->TOP));
}

bool Vrev_regtb::evalIco(bool firstIteration) {
    return Vrev_regtb___024root___eval_ico(&(vlSymsp->TOP), firstIteration);
}

bool Vrev_regtb::evalAct() {
    return Vrev_regtb___024root___eval_act(&(vlSymsp->TOP));
}

bool Vrev_regtb::evalInact() {
    return Vrev_regtb___024root___eval_inact(&(vlSymsp->TOP));
}

bool Vrev_regtb::evalNba() {
    return Vrev_regtb___024root___eval_nba(&(vlSymsp->TOP));
}

bool Vrev_regtb::evalObs() {
    return Vrev_regtb___024root___eval_obs(&(vlSymsp->TOP));
}

bool Vrev_regtb::evalReact() {
    return Vrev_regtb___024root___eval_react(&(vlSymsp->TOP));
}

void Vrev_regtb::evalPostponed() {
    Vrev_regtb___024root___eval_postponed(&(vlSymsp->TOP));
}

void Vrev_regtb::evalFinal() {
    Vrev_regtb___024root___eval_final(&(vlSymsp->TOP));
}

VL_ATTR_COLD void Vrev_regtb::dumpTriggersStl() {
    Vrev_regtb___024root___eval_dump_triggers__stl(&(vlSymsp->TOP));
}

VL_ATTR_COLD void Vrev_regtb::dumpTriggersIco() {
    Vrev_regtb___024root___eval_dump_triggers__ico(&(vlSymsp->TOP));
}

VL_ATTR_COLD void Vrev_regtb::dumpTriggersAct() {
    Vrev_regtb___024root___eval_dump_triggers__act(&(vlSymsp->TOP));
}

VL_ATTR_COLD void Vrev_regtb::dumpTriggersNba() {
    Vrev_regtb___024root___eval_dump_triggers__nba(&(vlSymsp->TOP));
}

VL_ATTR_COLD void Vrev_regtb::dumpTriggersObs() {
    Vrev_regtb___024root___eval_dump_triggers__obs(&(vlSymsp->TOP));
}

VL_ATTR_COLD void Vrev_regtb::dumpTriggersReact() {
    Vrev_regtb___024root___eval_dump_triggers__react(&(vlSymsp->TOP));
}

//============================================================
// Events and timing
bool Vrev_regtb::eventsPending() { return !vlSymsp->TOP.__VdlySched.empty() && !contextp()->gotFinish(); }

uint64_t Vrev_regtb::nextTimeSlot() { return vlSymsp->TOP.__VdlySched.nextTimeSlot(); }

//============================================================
// Utilities

const char* Vrev_regtb::name() const {
    return vlSymsp->name();
}

//============================================================
// Invoke final blocks

VL_ATTR_COLD void Vrev_regtb::final() {
    contextp()->executingFinal(true);
    evalFinal();
    contextp()->executingFinal(false);
}

//============================================================
// Implementations of abstract methods from VerilatedModel

const char* Vrev_regtb::hierName() const { return vlSymsp->name(); }
const char* Vrev_regtb::modelName() const { return "Vrev_regtb"; }
unsigned Vrev_regtb::threads() const { return 1; }
void Vrev_regtb::prepareClone() const { contextp()->prepareClone(); }
void Vrev_regtb::atClone() const {
    contextp()->threadPoolpOnClone();
}
