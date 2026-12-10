// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Design internal header
// See Vrev_regtb.h for the primary calling header

#ifndef VERILATED_VREV_REGTB___024ROOT_H_
#define VERILATED_VREV_REGTB___024ROOT_H_  // guard

#include "verilated.h"
#include "verilated_timing.h"
#include "Vrev_regtb___024root.h"
#include "Vrev_regtb_gcd_regs_pkg.h"


class Vrev_regtb__Syms;
struct Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb_t__struct__0 {
    CData/*0:0*/ __PVT__CTRL;
    CData/*0:0*/ __PVT__STATUS;
    CData/*0:0*/ __PVT__RESULT;
    CData/*0:0*/ __PVT__OPCOUNT;
    CData/*0:0*/ __PVT__JOB_DATA;
    CData/*0:0*/ __PVT__JOB_COUNT;
    CData/*0:0*/ __PVT__RES_ADDR;
    CData/*0:0*/ __PVT__RES_DATA;
    CData/*0:0*/ __PVT__RES_COUNT;

    bool operator==(const Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb_t__struct__0& rhs) const {
        return __PVT__CTRL == rhs.__PVT__CTRL
            && __PVT__STATUS == rhs.__PVT__STATUS
            && __PVT__RESULT == rhs.__PVT__RESULT
            && __PVT__OPCOUNT == rhs.__PVT__OPCOUNT
            && __PVT__JOB_DATA == rhs.__PVT__JOB_DATA
            && __PVT__JOB_COUNT == rhs.__PVT__JOB_COUNT
            && __PVT__RES_ADDR == rhs.__PVT__RES_ADDR
            && __PVT__RES_DATA == rhs.__PVT__RES_DATA
            && __PVT__RES_COUNT == rhs.__PVT__RES_COUNT;
    }
    bool operator!=(const Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb_t__struct__0& rhs) const {
        if (__PVT__CTRL < rhs.__PVT__CTRL) return true;
        if (rhs.__PVT__CTRL < __PVT__CTRL) return false;
        if (__PVT__STATUS < rhs.__PVT__STATUS) return true;
        if (rhs.__PVT__STATUS < __PVT__STATUS) return false;
        if (__PVT__RESULT < rhs.__PVT__RESULT) return true;
        if (rhs.__PVT__RESULT < __PVT__RESULT) return false;
        if (__PVT__OPCOUNT < rhs.__PVT__OPCOUNT) return true;
        if (rhs.__PVT__OPCOUNT < __PVT__OPCOUNT) return false;
        if (__PVT__JOB_DATA < rhs.__PVT__JOB_DATA) return true;
        if (rhs.__PVT__JOB_DATA < __PVT__JOB_DATA) return false;
        if (__PVT__JOB_COUNT < rhs.__PVT__JOB_COUNT) return true;
        if (rhs.__PVT__JOB_COUNT < __PVT__JOB_COUNT) return false;
        if (__PVT__RES_ADDR < rhs.__PVT__RES_ADDR) return true;
        if (rhs.__PVT__RES_ADDR < __PVT__RES_ADDR) return false;
        if (__PVT__RES_DATA < rhs.__PVT__RES_DATA) return true;
        if (rhs.__PVT__RES_DATA < __PVT__RES_DATA) return false;
        if (__PVT__RES_COUNT < rhs.__PVT__RES_COUNT) return true;
        if (rhs.__PVT__RES_COUNT < __PVT__RES_COUNT) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb_t__struct__0> : public std::true_type {};
struct Vrev_regtb___struct__1 {
    CData/*0:0*/ __PVT__next;
    CData/*0:0*/ __PVT__load_next;

    bool operator==(const Vrev_regtb___struct__1& rhs) const {
        return __PVT__next == rhs.__PVT__next
            && __PVT__load_next == rhs.__PVT__load_next;
    }
    bool operator!=(const Vrev_regtb___struct__1& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__1& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        if (__PVT__load_next < rhs.__PVT__load_next) return true;
        if (rhs.__PVT__load_next < __PVT__load_next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__1> : public std::true_type {};

struct Vrev_regtb___struct__2 {
    CData/*0:0*/ __PVT__next;
    CData/*0:0*/ __PVT__load_next;

    bool operator==(const Vrev_regtb___struct__2& rhs) const {
        return __PVT__next == rhs.__PVT__next
            && __PVT__load_next == rhs.__PVT__load_next;
    }
    bool operator!=(const Vrev_regtb___struct__2& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__2& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        if (__PVT__load_next < rhs.__PVT__load_next) return true;
        if (rhs.__PVT__load_next < __PVT__load_next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__2> : public std::true_type {};

struct Vrev_regtb___struct__3 {
    CData/*0:0*/ __PVT__next;
    CData/*0:0*/ __PVT__load_next;

    bool operator==(const Vrev_regtb___struct__3& rhs) const {
        return __PVT__next == rhs.__PVT__next
            && __PVT__load_next == rhs.__PVT__load_next;
    }
    bool operator!=(const Vrev_regtb___struct__3& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__3& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        if (__PVT__load_next < rhs.__PVT__load_next) return true;
        if (rhs.__PVT__load_next < __PVT__load_next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__3> : public std::true_type {};

struct Vrev_regtb___struct__4 {
    CData/*0:0*/ __PVT__next;
    CData/*0:0*/ __PVT__load_next;

    bool operator==(const Vrev_regtb___struct__4& rhs) const {
        return __PVT__next == rhs.__PVT__next
            && __PVT__load_next == rhs.__PVT__load_next;
    }
    bool operator!=(const Vrev_regtb___struct__4& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__4& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        if (__PVT__load_next < rhs.__PVT__load_next) return true;
        if (rhs.__PVT__load_next < __PVT__load_next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__4> : public std::true_type {};

struct Vrev_regtb___struct__0 {
    Vrev_regtb___struct__1 __PVT__irq_en;
    Vrev_regtb___struct__2 __PVT__cnt_clr;
    Vrev_regtb___struct__3 __PVT__start;
    Vrev_regtb___struct__4 __PVT__q_clr;

    bool operator==(const Vrev_regtb___struct__0& rhs) const {
        return __PVT__irq_en == rhs.__PVT__irq_en
            && __PVT__cnt_clr == rhs.__PVT__cnt_clr
            && __PVT__start == rhs.__PVT__start
            && __PVT__q_clr == rhs.__PVT__q_clr;
    }
    bool operator!=(const Vrev_regtb___struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__0& rhs) const {
        if (__PVT__irq_en < rhs.__PVT__irq_en) return true;
        if (rhs.__PVT__irq_en < __PVT__irq_en) return false;
        if (__PVT__cnt_clr < rhs.__PVT__cnt_clr) return true;
        if (rhs.__PVT__cnt_clr < __PVT__cnt_clr) return false;
        if (__PVT__start < rhs.__PVT__start) return true;
        if (rhs.__PVT__start < __PVT__start) return false;
        if (__PVT__q_clr < rhs.__PVT__q_clr) return true;
        if (rhs.__PVT__q_clr < __PVT__q_clr) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__0> : public std::true_type {};

struct Vrev_regtb___struct__6 {
    CData/*0:0*/ __PVT__next;
    CData/*0:0*/ __PVT__load_next;

    bool operator==(const Vrev_regtb___struct__6& rhs) const {
        return __PVT__next == rhs.__PVT__next
            && __PVT__load_next == rhs.__PVT__load_next;
    }
    bool operator!=(const Vrev_regtb___struct__6& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__6& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        if (__PVT__load_next < rhs.__PVT__load_next) return true;
        if (rhs.__PVT__load_next < __PVT__load_next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__6> : public std::true_type {};

struct Vrev_regtb___struct__5 {
    Vrev_regtb___struct__6 __PVT__irq;

    bool operator==(const Vrev_regtb___struct__5& rhs) const {
        return __PVT__irq == rhs.__PVT__irq;
    }
    bool operator!=(const Vrev_regtb___struct__5& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__5& rhs) const {
        if (__PVT__irq < rhs.__PVT__irq) return true;
        if (rhs.__PVT__irq < __PVT__irq) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__5> : public std::true_type {};

struct Vrev_regtb___struct__8 {
    IData/*31:0*/ __PVT__next;
    CData/*0:0*/ __PVT__load_next;

    bool operator==(const Vrev_regtb___struct__8& rhs) const {
        return __PVT__next == rhs.__PVT__next
            && __PVT__load_next == rhs.__PVT__load_next;
    }
    bool operator!=(const Vrev_regtb___struct__8& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__8& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        if (__PVT__load_next < rhs.__PVT__load_next) return true;
        if (rhs.__PVT__load_next < __PVT__load_next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__8> : public std::true_type {};

struct Vrev_regtb___struct__7 {
    Vrev_regtb___struct__8 __PVT__data;

    bool operator==(const Vrev_regtb___struct__7& rhs) const {
        return __PVT__data == rhs.__PVT__data;
    }
    bool operator!=(const Vrev_regtb___struct__7& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__7& rhs) const {
        if (__PVT__data < rhs.__PVT__data) return true;
        if (rhs.__PVT__data < __PVT__data) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__7> : public std::true_type {};

struct Vrev_regtb___struct__10 {
    CData/*7:0*/ __PVT__next;
    CData/*0:0*/ __PVT__load_next;

    bool operator==(const Vrev_regtb___struct__10& rhs) const {
        return __PVT__next == rhs.__PVT__next
            && __PVT__load_next == rhs.__PVT__load_next;
    }
    bool operator!=(const Vrev_regtb___struct__10& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__10& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        if (__PVT__load_next < rhs.__PVT__load_next) return true;
        if (rhs.__PVT__load_next < __PVT__load_next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__10> : public std::true_type {};

struct Vrev_regtb___struct__9 {
    Vrev_regtb___struct__10 __PVT__addr;

    bool operator==(const Vrev_regtb___struct__9& rhs) const {
        return __PVT__addr == rhs.__PVT__addr;
    }
    bool operator!=(const Vrev_regtb___struct__9& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__9& rhs) const {
        if (__PVT__addr < rhs.__PVT__addr) return true;
        if (rhs.__PVT__addr < __PVT__addr) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__9> : public std::true_type {};

struct Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo_t__struct__0 {
    Vrev_regtb___struct__0 __PVT__CTRL;
    Vrev_regtb___struct__5 __PVT__STATUS;
    Vrev_regtb___struct__7 __PVT__JOB_DATA;
    Vrev_regtb___struct__9 __PVT__RES_ADDR;

    bool operator==(const Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo_t__struct__0& rhs) const {
        return __PVT__CTRL == rhs.__PVT__CTRL
            && __PVT__STATUS == rhs.__PVT__STATUS
            && __PVT__JOB_DATA == rhs.__PVT__JOB_DATA
            && __PVT__RES_ADDR == rhs.__PVT__RES_ADDR;
    }
    bool operator!=(const Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo_t__struct__0& rhs) const {
        if (__PVT__CTRL < rhs.__PVT__CTRL) return true;
        if (rhs.__PVT__CTRL < __PVT__CTRL) return false;
        if (__PVT__STATUS < rhs.__PVT__STATUS) return true;
        if (rhs.__PVT__STATUS < __PVT__STATUS) return false;
        if (__PVT__JOB_DATA < rhs.__PVT__JOB_DATA) return true;
        if (rhs.__PVT__JOB_DATA < __PVT__JOB_DATA) return false;
        if (__PVT__RES_ADDR < rhs.__PVT__RES_ADDR) return true;
        if (rhs.__PVT__RES_ADDR < __PVT__RES_ADDR) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo_t__struct__0> : public std::true_type {};
struct Vrev_regtb___struct__12 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb___struct__12& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb___struct__12& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__12& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__12> : public std::true_type {};

struct Vrev_regtb___struct__13 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb___struct__13& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb___struct__13& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__13& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__13> : public std::true_type {};

struct Vrev_regtb___struct__14 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb___struct__14& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb___struct__14& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__14& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__14> : public std::true_type {};

struct Vrev_regtb___struct__15 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb___struct__15& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb___struct__15& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__15& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__15> : public std::true_type {};

struct Vrev_regtb___struct__11 {
    Vrev_regtb___struct__12 __PVT__irq_en;
    Vrev_regtb___struct__13 __PVT__cnt_clr;
    Vrev_regtb___struct__14 __PVT__start;
    Vrev_regtb___struct__15 __PVT__q_clr;

    bool operator==(const Vrev_regtb___struct__11& rhs) const {
        return __PVT__irq_en == rhs.__PVT__irq_en
            && __PVT__cnt_clr == rhs.__PVT__cnt_clr
            && __PVT__start == rhs.__PVT__start
            && __PVT__q_clr == rhs.__PVT__q_clr;
    }
    bool operator!=(const Vrev_regtb___struct__11& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__11& rhs) const {
        if (__PVT__irq_en < rhs.__PVT__irq_en) return true;
        if (rhs.__PVT__irq_en < __PVT__irq_en) return false;
        if (__PVT__cnt_clr < rhs.__PVT__cnt_clr) return true;
        if (rhs.__PVT__cnt_clr < __PVT__cnt_clr) return false;
        if (__PVT__start < rhs.__PVT__start) return true;
        if (rhs.__PVT__start < __PVT__start) return false;
        if (__PVT__q_clr < rhs.__PVT__q_clr) return true;
        if (rhs.__PVT__q_clr < __PVT__q_clr) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__11> : public std::true_type {};

struct Vrev_regtb___struct__17 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb___struct__17& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb___struct__17& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__17& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__17> : public std::true_type {};

struct Vrev_regtb___struct__16 {
    Vrev_regtb___struct__17 __PVT__irq;

    bool operator==(const Vrev_regtb___struct__16& rhs) const {
        return __PVT__irq == rhs.__PVT__irq;
    }
    bool operator!=(const Vrev_regtb___struct__16& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__16& rhs) const {
        if (__PVT__irq < rhs.__PVT__irq) return true;
        if (rhs.__PVT__irq < __PVT__irq) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__16> : public std::true_type {};

struct Vrev_regtb___struct__19 {
    IData/*31:0*/ __PVT__value;

    bool operator==(const Vrev_regtb___struct__19& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb___struct__19& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__19& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__19> : public std::true_type {};

struct Vrev_regtb___struct__18 {
    Vrev_regtb___struct__19 __PVT__data;

    bool operator==(const Vrev_regtb___struct__18& rhs) const {
        return __PVT__data == rhs.__PVT__data;
    }
    bool operator!=(const Vrev_regtb___struct__18& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__18& rhs) const {
        if (__PVT__data < rhs.__PVT__data) return true;
        if (rhs.__PVT__data < __PVT__data) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__18> : public std::true_type {};

struct Vrev_regtb___struct__21 {
    CData/*7:0*/ __PVT__value;

    bool operator==(const Vrev_regtb___struct__21& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb___struct__21& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__21& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__21> : public std::true_type {};

struct Vrev_regtb___struct__20 {
    Vrev_regtb___struct__21 __PVT__addr;

    bool operator==(const Vrev_regtb___struct__20& rhs) const {
        return __PVT__addr == rhs.__PVT__addr;
    }
    bool operator!=(const Vrev_regtb___struct__20& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb___struct__20& rhs) const {
        if (__PVT__addr < rhs.__PVT__addr) return true;
        if (rhs.__PVT__addr < __PVT__addr) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb___struct__20> : public std::true_type {};

struct Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage_t__struct__0 {
    Vrev_regtb___struct__11 __PVT__CTRL;
    Vrev_regtb___struct__16 __PVT__STATUS;
    Vrev_regtb___struct__18 __PVT__JOB_DATA;
    Vrev_regtb___struct__20 __PVT__RES_ADDR;

    bool operator==(const Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage_t__struct__0& rhs) const {
        return __PVT__CTRL == rhs.__PVT__CTRL
            && __PVT__STATUS == rhs.__PVT__STATUS
            && __PVT__JOB_DATA == rhs.__PVT__JOB_DATA
            && __PVT__RES_ADDR == rhs.__PVT__RES_ADDR;
    }
    bool operator!=(const Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage_t__struct__0& rhs) const {
        if (__PVT__CTRL < rhs.__PVT__CTRL) return true;
        if (rhs.__PVT__CTRL < __PVT__CTRL) return false;
        if (__PVT__STATUS < rhs.__PVT__STATUS) return true;
        if (rhs.__PVT__STATUS < __PVT__STATUS) return false;
        if (__PVT__JOB_DATA < rhs.__PVT__JOB_DATA) return true;
        if (rhs.__PVT__JOB_DATA < __PVT__JOB_DATA) return false;
        if (__PVT__RES_ADDR < rhs.__PVT__RES_ADDR) return true;
        if (rhs.__PVT__RES_ADDR < __PVT__RES_ADDR) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage_t__struct__0> : public std::true_type {};

class alignas(VL_CACHE_LINE_BYTES) Vrev_regtb___024root final {
  public:
    // CELLS
    Vrev_regtb_gcd_regs_pkg* __PVT__gcd_regs_pkg;

    // DESIGN SPECIFIC STATE
    // Anonymous structures to workaround compiler member-count bugs
    struct {
        CData/*0:0*/ rev_regtb__DOT__clk;
        CData/*0:0*/ rev_regtb__DOT__reset;
        CData/*0:0*/ rev_regtb__DOT__req_val;
        CData/*0:0*/ rev_regtb__DOT__resp_rdy;
        CData/*0:0*/ rev_regtb__DOT__s_apb_psel;
        CData/*0:0*/ rev_regtb__DOT__s_apb_pwrite;
        CData/*5:0*/ rev_regtb__DOT__s_apb_paddr;
        CData/*3:0*/ rev_regtb__DOT__s_apb_pstrb;
        CData/*2:0*/ rev_regtb__DOT__dut__DOT__state;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__q_mode;
        CData/*7:0*/ rev_regtb__DOT__dut__DOT__job_idx;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__push_d;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__start_pend;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__start_q;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__q_last;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__done_op;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT____Vcellinp__u_sram_job__csb0;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb0_reg;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_sram_res__DOT__web0_reg;
        CData/*3:0*/ rev_regtb__DOT__dut__DOT__u_sram_res__DOT__wmask0_reg;
        CData/*7:0*/ rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr0_reg;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_sram_res__DOT__csb1_reg;
        CData/*7:0*/ rev_regtb__DOT__dut__DOT__u_sram_res__DOT__addr1_reg;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb0_reg;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_sram_job__DOT__web0_reg;
        CData/*3:0*/ rev_regtb__DOT__dut__DOT__u_sram_job__DOT__wmask0_reg;
        CData/*7:0*/ rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr0_reg;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_sram_job__DOT__csb1_reg;
        CData/*7:0*/ rev_regtb__DOT__dut__DOT__u_sram_job__DOT__addr1_reg;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_req_is_wr;
        CData/*5:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_addr;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_rd_ack;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_ack;
        CData/*0:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__is_active;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v0;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwrite__v0;
        CData/*5:0*/ __VdlyVal__rev_regtb__DOT__s_apb_paddr__v0;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_paddr__v0;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v1;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v2;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwrite__v1;
        CData/*5:0*/ __VdlyVal__rev_regtb__DOT__s_apb_paddr__v1;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_paddr__v1;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwdata__v0;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pstrb__v0;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v3;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwrite__v2;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v4;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwrite__v3;
        CData/*5:0*/ __VdlyVal__rev_regtb__DOT__s_apb_paddr__v2;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_paddr__v2;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v5;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v6;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwrite__v4;
        CData/*5:0*/ __VdlyVal__rev_regtb__DOT__s_apb_paddr__v3;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_paddr__v3;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v7;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v8;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwrite__v5;
        CData/*5:0*/ __VdlyVal__rev_regtb__DOT__s_apb_paddr__v4;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_paddr__v4;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v9;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v10;
    };
    struct {
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwrite__v6;
        CData/*5:0*/ __VdlyVal__rev_regtb__DOT__s_apb_paddr__v5;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_paddr__v5;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwdata__v1;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pstrb__v1;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v11;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwrite__v7;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v12;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_pwrite__v8;
        CData/*5:0*/ __VdlyVal__rev_regtb__DOT__s_apb_paddr__v6;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_paddr__v6;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__s_apb_psel__v13;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__dut__DOT__job_rd_data__v0;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__dut__DOT__u_sram_job__DOT__dout0__v0;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__dut__DOT__res_rd_data__v0;
        CData/*0:0*/ __VdlySet__rev_regtb__DOT__dut__DOT__u_sram_res__DOT__dout0__v0;
        CData/*0:0*/ __Vtrigprevexpr___TOP__rev_regtb__DOT__clk__0;
        SData/*15:0*/ rev_regtb__DOT__dut__DOT__a;
        SData/*15:0*/ rev_regtb__DOT__dut__DOT__b;
        SData/*8:0*/ rev_regtb__DOT__dut__DOT__job_cnt;
        SData/*8:0*/ rev_regtb__DOT__dut__DOT__res_cnt;
        SData/*15:0*/ rev_regtb__DOT__dut__DOT__last_result;
        SData/*15:0*/ rev_regtb__DOT__dut__DOT__op_count;
        IData/*31:0*/ rev_regtb__DOT__req_msg;
        IData/*31:0*/ rev_regtb__DOT__s_apb_pwdata;
        IData/*31:0*/ rev_regtb__DOT__errs;
        IData/*31:0*/ rev_regtb__DOT__checks;
        IData/*31:0*/ rev_regtb__DOT__dut__DOT__job_rd_data;
        IData/*31:0*/ rev_regtb__DOT__dut__DOT__res_rd_data;
        IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_sram_res__DOT__din0_reg;
        IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_sram_job__DOT__din0_reg;
        IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_data;
        IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__cpuif_wr_biten;
        IData/*31:0*/ rev_regtb__DOT__dut__DOT__u_regs__DOT__readback_data;
        IData/*31:0*/ __Vintraval_hea2fa273__0;
        IData/*31:0*/ __Vintraval_hbaad104c__0;
        IData/*31:0*/ __Vintraval_hd90f5570__0;
        IData/*31:0*/ __Vintraval_hfaadcdc4__0;
        IData/*31:0*/ __VdlyVal__rev_regtb__DOT__s_apb_pwdata__v0;
        IData/*31:0*/ __VdlyVal__rev_regtb__DOT__s_apb_pwdata__v1;
        IData/*31:0*/ __VdlyVal__rev_regtb__DOT__dut__DOT__job_rd_data__v0;
        IData/*31:0*/ __VdlyVal__rev_regtb__DOT__dut__DOT__res_rd_data__v0;
        IData/*31:0*/ __Vi;
        VlUnpacked<IData/*31:0*/, 256> rev_regtb__DOT__dut__DOT__u_sram_res__DOT__mem;
        VlUnpacked<IData/*31:0*/, 256> rev_regtb__DOT__dut__DOT__u_sram_job__DOT__mem;
        VlUnpacked<QData/*63:0*/, 1> __VstlTriggered;
        VlUnpacked<QData/*63:0*/, 1> __VicoTriggered;
        VlUnpacked<QData/*63:0*/, 1> __VactTriggered;
        VlUnpacked<QData/*63:0*/, 1> __VactTriggeredAcc;
        VlUnpacked<QData/*63:0*/, 1> __VnbaTriggered;
    };
    Vrev_regtb_gcd_regs___05Fin_t__struct__0 rev_regtb__DOT__dut__DOT__hwif_in;
    Vrev_regtb_gcd_regs___05Fout_t__struct__0 rev_regtb__DOT__dut__DOT__hwif_out;
    Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb_t__struct__0 rev_regtb__DOT__dut__DOT__u_regs__DOT__decoded_reg_strb;
    Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo_t__struct__0 rev_regtb__DOT__dut__DOT__u_regs__DOT__field_combo;
    Vrev_regtb_rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage_t__struct__0 rev_regtb__DOT__dut__DOT__u_regs__DOT__field_storage;
    VlDelayScheduler __VdlySched;
    VlTriggerScheduler __VtrigSched_h23d1c3f0__0;
    VlTriggerScheduler __VtrigSched_h23d1c3af__0;

    // INTERNAL VARIABLES
    Vrev_regtb__Syms* vlSymsp;
    const char* vlNamep;

    // CONSTRUCTORS
    Vrev_regtb___024root(Vrev_regtb__Syms* symsp, const char* namep);
    ~Vrev_regtb___024root();
    VL_UNCOPYABLE(Vrev_regtb___024root);

    // INTERNAL METHODS
    void __Vconfigure(bool first);
};


#endif  // guard
