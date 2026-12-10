// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Design implementation internals
// See Vrev_regtb.h for the primary calling header

#include "Vrev_regtb__pch.h"


Vrev_regtb_gcd_regs_pkg::Vrev_regtb_gcd_regs_pkg() = default;
Vrev_regtb_gcd_regs_pkg::~Vrev_regtb_gcd_regs_pkg() = default;

void Vrev_regtb_gcd_regs_pkg::ctor(Vrev_regtb__Syms* symsp, const char* namep) {
    vlSymsp = symsp;
    vlNamep = strdup(Verilated::catName(vlSymsp->name(), namep));
    // Reset structure values
}

void Vrev_regtb_gcd_regs_pkg::__Vconfigure(bool first) {
    (void)first;  // Prevent unused variable warning
}

void Vrev_regtb_gcd_regs_pkg::dtor() {
    VL_DO_DANGLING(std::free(const_cast<char*>(vlNamep)), vlNamep);
}
