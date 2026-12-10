// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Design implementation internals
// See Vrev_regtb.h for the primary calling header

#include "Vrev_regtb__pch.h"

void Vrev_regtb___024root___ctor_var_reset(Vrev_regtb___024root* vlSelf);

Vrev_regtb___024root::Vrev_regtb___024root(Vrev_regtb__Syms* symsp, const char* namep)
    : __VdlySched{*symsp->_vm_contextp__}
 {
    vlSymsp = symsp;
    vlNamep = strdup(namep);
    // Reset structure values
    Vrev_regtb___024root___ctor_var_reset(this);
}

void Vrev_regtb___024root::__Vconfigure(bool first) {
    (void)first;  // Prevent unused variable warning
}

Vrev_regtb___024root::~Vrev_regtb___024root() {
    VL_DO_DANGLING(std::free(const_cast<char*>(vlNamep)), vlNamep);
}
