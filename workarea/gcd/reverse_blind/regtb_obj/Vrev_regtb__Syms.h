// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Symbol table internal header
//
// Internal details; most calling programs do not need this header,
// unless using verilator public meta comments.

#ifndef VERILATED_VREV_REGTB__SYMS_H_
#define VERILATED_VREV_REGTB__SYMS_H_  // guard

#include "verilated.h"

// INCLUDE MODEL CLASS

#include "Vrev_regtb.h"

// INCLUDE MODULE CLASSES
#include "Vrev_regtb___024root.h"
#include "Vrev_regtb_gcd_regs_pkg.h"

// SYMS CLASS (contains all model state)
class alignas(VL_CACHE_LINE_BYTES) Vrev_regtb__Syms final : public VerilatedSyms {
  public:
    // INTERNAL STATE
    Vrev_regtb* const __Vm_modelp;
    VlDeleter __Vm_deleter;
    bool& __Vm_didInit;

    // MODULE INSTANCE STATE
    Vrev_regtb___024root           TOP;

    // CONSTRUCTORS
    Vrev_regtb__Syms(VerilatedContext* contextp, const char* namep, Vrev_regtb* modelp);
    ~Vrev_regtb__Syms();

    // METHODS
    const char* name() const { return TOP.vlNamep; }
};

#endif  // guard
