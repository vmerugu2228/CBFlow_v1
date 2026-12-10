// Verilated -*- C++ -*-
// DESCRIPTION: Verilator output: Design internal header
// See Vrev_regtb.h for the primary calling header

#ifndef VERILATED_VREV_REGTB_GCD_REGS_PKG_H_
#define VERILATED_VREV_REGTB_GCD_REGS_PKG_H_  // guard

#include "verilated.h"
#include "verilated_timing.h"
#include "Vrev_regtb_gcd_regs_pkg.h"


class Vrev_regtb__Syms;
struct Vrev_regtb_gcd_regs___05FSTATUS___05Fbusy___05Fin_t__struct__0 {
    CData/*0:0*/ __PVT__next;

    bool operator==(const Vrev_regtb_gcd_regs___05FSTATUS___05Fbusy___05Fin_t__struct__0& rhs) const {
        return __PVT__next == rhs.__PVT__next;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FSTATUS___05Fbusy___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FSTATUS___05Fbusy___05Fin_t__struct__0& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FSTATUS___05Fbusy___05Fin_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FSTATUS___05Fdone___05Fin_t__struct__0 {
    CData/*0:0*/ __PVT__next;

    bool operator==(const Vrev_regtb_gcd_regs___05FSTATUS___05Fdone___05Fin_t__struct__0& rhs) const {
        return __PVT__next == rhs.__PVT__next;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FSTATUS___05Fdone___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FSTATUS___05Fdone___05Fin_t__struct__0& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FSTATUS___05Fdone___05Fin_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fin_t__struct__0 {
    CData/*0:0*/ __PVT__hwset;

    bool operator==(const Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fin_t__struct__0& rhs) const {
        return __PVT__hwset == rhs.__PVT__hwset;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fin_t__struct__0& rhs) const {
        if (__PVT__hwset < rhs.__PVT__hwset) return true;
        if (rhs.__PVT__hwset < __PVT__hwset) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fin_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FSTATUS___05Fq_busy___05Fin_t__struct__0 {
    CData/*0:0*/ __PVT__next;

    bool operator==(const Vrev_regtb_gcd_regs___05FSTATUS___05Fq_busy___05Fin_t__struct__0& rhs) const {
        return __PVT__next == rhs.__PVT__next;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FSTATUS___05Fq_busy___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FSTATUS___05Fq_busy___05Fin_t__struct__0& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FSTATUS___05Fq_busy___05Fin_t__struct__0> : public std::true_type {};




struct Vrev_regtb_gcd_regs___05FSTATUS___05Fin_t__struct__0 {
    Vrev_regtb_gcd_regs___05FSTATUS___05Fbusy___05Fin_t__struct__0 __PVT__busy;
    Vrev_regtb_gcd_regs___05FSTATUS___05Fdone___05Fin_t__struct__0 __PVT__done;
    Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fin_t__struct__0 __PVT__irq;
    Vrev_regtb_gcd_regs___05FSTATUS___05Fq_busy___05Fin_t__struct__0 __PVT__q_busy;

    bool operator==(const Vrev_regtb_gcd_regs___05FSTATUS___05Fin_t__struct__0& rhs) const {
        return __PVT__busy == rhs.__PVT__busy
            && __PVT__done == rhs.__PVT__done
            && __PVT__irq == rhs.__PVT__irq
            && __PVT__q_busy == rhs.__PVT__q_busy;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FSTATUS___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FSTATUS___05Fin_t__struct__0& rhs) const {
        if (__PVT__busy < rhs.__PVT__busy) return true;
        if (rhs.__PVT__busy < __PVT__busy) return false;
        if (__PVT__done < rhs.__PVT__done) return true;
        if (rhs.__PVT__done < __PVT__done) return false;
        if (__PVT__irq < rhs.__PVT__irq) return true;
        if (rhs.__PVT__irq < __PVT__irq) return false;
        if (__PVT__q_busy < rhs.__PVT__q_busy) return true;
        if (rhs.__PVT__q_busy < __PVT__q_busy) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FSTATUS___05Fin_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FRESULT___05Fvalue___05Fin_t__struct__0 {
    SData/*15:0*/ __PVT__next;

    bool operator==(const Vrev_regtb_gcd_regs___05FRESULT___05Fvalue___05Fin_t__struct__0& rhs) const {
        return __PVT__next == rhs.__PVT__next;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FRESULT___05Fvalue___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FRESULT___05Fvalue___05Fin_t__struct__0& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FRESULT___05Fvalue___05Fin_t__struct__0> : public std::true_type {};

struct Vrev_regtb_gcd_regs___05FRESULT___05Fin_t__struct__0 {
    Vrev_regtb_gcd_regs___05FRESULT___05Fvalue___05Fin_t__struct__0 __PVT__value;

    bool operator==(const Vrev_regtb_gcd_regs___05FRESULT___05Fin_t__struct__0& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FRESULT___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FRESULT___05Fin_t__struct__0& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FRESULT___05Fin_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FOPCOUNT___05Fcount___05Fin_t__struct__0 {
    SData/*15:0*/ __PVT__next;

    bool operator==(const Vrev_regtb_gcd_regs___05FOPCOUNT___05Fcount___05Fin_t__struct__0& rhs) const {
        return __PVT__next == rhs.__PVT__next;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FOPCOUNT___05Fcount___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FOPCOUNT___05Fcount___05Fin_t__struct__0& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FOPCOUNT___05Fcount___05Fin_t__struct__0> : public std::true_type {};

struct Vrev_regtb_gcd_regs___05FOPCOUNT___05Fin_t__struct__0 {
    Vrev_regtb_gcd_regs___05FOPCOUNT___05Fcount___05Fin_t__struct__0 __PVT__count;

    bool operator==(const Vrev_regtb_gcd_regs___05FOPCOUNT___05Fin_t__struct__0& rhs) const {
        return __PVT__count == rhs.__PVT__count;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FOPCOUNT___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FOPCOUNT___05Fin_t__struct__0& rhs) const {
        if (__PVT__count < rhs.__PVT__count) return true;
        if (rhs.__PVT__count < __PVT__count) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FOPCOUNT___05Fin_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fcount___05Fin_t__struct__0 {
    SData/*8:0*/ __PVT__next;

    bool operator==(const Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fcount___05Fin_t__struct__0& rhs) const {
        return __PVT__next == rhs.__PVT__next;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fcount___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fcount___05Fin_t__struct__0& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fcount___05Fin_t__struct__0> : public std::true_type {};

struct Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fin_t__struct__0 {
    Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fcount___05Fin_t__struct__0 __PVT__count;

    bool operator==(const Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fin_t__struct__0& rhs) const {
        return __PVT__count == rhs.__PVT__count;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fin_t__struct__0& rhs) const {
        if (__PVT__count < rhs.__PVT__count) return true;
        if (rhs.__PVT__count < __PVT__count) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fin_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FRES_DATA___05Fdata___05Fin_t__struct__0 {
    SData/*15:0*/ __PVT__next;

    bool operator==(const Vrev_regtb_gcd_regs___05FRES_DATA___05Fdata___05Fin_t__struct__0& rhs) const {
        return __PVT__next == rhs.__PVT__next;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FRES_DATA___05Fdata___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FRES_DATA___05Fdata___05Fin_t__struct__0& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FRES_DATA___05Fdata___05Fin_t__struct__0> : public std::true_type {};

struct Vrev_regtb_gcd_regs___05FRES_DATA___05Fin_t__struct__0 {
    Vrev_regtb_gcd_regs___05FRES_DATA___05Fdata___05Fin_t__struct__0 __PVT__data;

    bool operator==(const Vrev_regtb_gcd_regs___05FRES_DATA___05Fin_t__struct__0& rhs) const {
        return __PVT__data == rhs.__PVT__data;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FRES_DATA___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FRES_DATA___05Fin_t__struct__0& rhs) const {
        if (__PVT__data < rhs.__PVT__data) return true;
        if (rhs.__PVT__data < __PVT__data) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FRES_DATA___05Fin_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FRES_COUNT___05Fcount___05Fin_t__struct__0 {
    SData/*8:0*/ __PVT__next;

    bool operator==(const Vrev_regtb_gcd_regs___05FRES_COUNT___05Fcount___05Fin_t__struct__0& rhs) const {
        return __PVT__next == rhs.__PVT__next;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FRES_COUNT___05Fcount___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FRES_COUNT___05Fcount___05Fin_t__struct__0& rhs) const {
        if (__PVT__next < rhs.__PVT__next) return true;
        if (rhs.__PVT__next < __PVT__next) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FRES_COUNT___05Fcount___05Fin_t__struct__0> : public std::true_type {};

struct Vrev_regtb_gcd_regs___05FRES_COUNT___05Fin_t__struct__0 {
    Vrev_regtb_gcd_regs___05FRES_COUNT___05Fcount___05Fin_t__struct__0 __PVT__count;

    bool operator==(const Vrev_regtb_gcd_regs___05FRES_COUNT___05Fin_t__struct__0& rhs) const {
        return __PVT__count == rhs.__PVT__count;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FRES_COUNT___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FRES_COUNT___05Fin_t__struct__0& rhs) const {
        if (__PVT__count < rhs.__PVT__count) return true;
        if (rhs.__PVT__count < __PVT__count) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FRES_COUNT___05Fin_t__struct__0> : public std::true_type {};






struct Vrev_regtb_gcd_regs___05Fin_t__struct__0 {
    Vrev_regtb_gcd_regs___05FSTATUS___05Fin_t__struct__0 __PVT__STATUS;
    Vrev_regtb_gcd_regs___05FRESULT___05Fin_t__struct__0 __PVT__RESULT;
    Vrev_regtb_gcd_regs___05FOPCOUNT___05Fin_t__struct__0 __PVT__OPCOUNT;
    Vrev_regtb_gcd_regs___05FJOB_COUNT___05Fin_t__struct__0 __PVT__JOB_COUNT;
    Vrev_regtb_gcd_regs___05FRES_DATA___05Fin_t__struct__0 __PVT__RES_DATA;
    Vrev_regtb_gcd_regs___05FRES_COUNT___05Fin_t__struct__0 __PVT__RES_COUNT;

    bool operator==(const Vrev_regtb_gcd_regs___05Fin_t__struct__0& rhs) const {
        return __PVT__STATUS == rhs.__PVT__STATUS
            && __PVT__RESULT == rhs.__PVT__RESULT
            && __PVT__OPCOUNT == rhs.__PVT__OPCOUNT
            && __PVT__JOB_COUNT == rhs.__PVT__JOB_COUNT
            && __PVT__RES_DATA == rhs.__PVT__RES_DATA
            && __PVT__RES_COUNT == rhs.__PVT__RES_COUNT;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05Fin_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05Fin_t__struct__0& rhs) const {
        if (__PVT__STATUS < rhs.__PVT__STATUS) return true;
        if (rhs.__PVT__STATUS < __PVT__STATUS) return false;
        if (__PVT__RESULT < rhs.__PVT__RESULT) return true;
        if (rhs.__PVT__RESULT < __PVT__RESULT) return false;
        if (__PVT__OPCOUNT < rhs.__PVT__OPCOUNT) return true;
        if (rhs.__PVT__OPCOUNT < __PVT__OPCOUNT) return false;
        if (__PVT__JOB_COUNT < rhs.__PVT__JOB_COUNT) return true;
        if (rhs.__PVT__JOB_COUNT < __PVT__JOB_COUNT) return false;
        if (__PVT__RES_DATA < rhs.__PVT__RES_DATA) return true;
        if (rhs.__PVT__RES_DATA < __PVT__RES_DATA) return false;
        if (__PVT__RES_COUNT < rhs.__PVT__RES_COUNT) return true;
        if (rhs.__PVT__RES_COUNT < __PVT__RES_COUNT) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05Fin_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FCTRL___05Firq_en___05Fout_t__struct__0 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb_gcd_regs___05FCTRL___05Firq_en___05Fout_t__struct__0& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FCTRL___05Firq_en___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FCTRL___05Firq_en___05Fout_t__struct__0& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FCTRL___05Firq_en___05Fout_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FCTRL___05Fcnt_clr___05Fout_t__struct__0 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb_gcd_regs___05FCTRL___05Fcnt_clr___05Fout_t__struct__0& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FCTRL___05Fcnt_clr___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FCTRL___05Fcnt_clr___05Fout_t__struct__0& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FCTRL___05Fcnt_clr___05Fout_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FCTRL___05Fstart___05Fout_t__struct__0 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb_gcd_regs___05FCTRL___05Fstart___05Fout_t__struct__0& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FCTRL___05Fstart___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FCTRL___05Fstart___05Fout_t__struct__0& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FCTRL___05Fstart___05Fout_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FCTRL___05Fq_clr___05Fout_t__struct__0 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb_gcd_regs___05FCTRL___05Fq_clr___05Fout_t__struct__0& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FCTRL___05Fq_clr___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FCTRL___05Fq_clr___05Fout_t__struct__0& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FCTRL___05Fq_clr___05Fout_t__struct__0> : public std::true_type {};




struct Vrev_regtb_gcd_regs___05FCTRL___05Fout_t__struct__0 {
    Vrev_regtb_gcd_regs___05FCTRL___05Firq_en___05Fout_t__struct__0 __PVT__irq_en;
    Vrev_regtb_gcd_regs___05FCTRL___05Fcnt_clr___05Fout_t__struct__0 __PVT__cnt_clr;
    Vrev_regtb_gcd_regs___05FCTRL___05Fstart___05Fout_t__struct__0 __PVT__start;
    Vrev_regtb_gcd_regs___05FCTRL___05Fq_clr___05Fout_t__struct__0 __PVT__q_clr;

    bool operator==(const Vrev_regtb_gcd_regs___05FCTRL___05Fout_t__struct__0& rhs) const {
        return __PVT__irq_en == rhs.__PVT__irq_en
            && __PVT__cnt_clr == rhs.__PVT__cnt_clr
            && __PVT__start == rhs.__PVT__start
            && __PVT__q_clr == rhs.__PVT__q_clr;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FCTRL___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FCTRL___05Fout_t__struct__0& rhs) const {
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
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FCTRL___05Fout_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fout_t__struct__0 {
    CData/*0:0*/ __PVT__value;

    bool operator==(const Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fout_t__struct__0& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fout_t__struct__0& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fout_t__struct__0> : public std::true_type {};

struct Vrev_regtb_gcd_regs___05FSTATUS___05Fout_t__struct__0 {
    Vrev_regtb_gcd_regs___05FSTATUS___05Firq___05Fout_t__struct__0 __PVT__irq;

    bool operator==(const Vrev_regtb_gcd_regs___05FSTATUS___05Fout_t__struct__0& rhs) const {
        return __PVT__irq == rhs.__PVT__irq;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FSTATUS___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FSTATUS___05Fout_t__struct__0& rhs) const {
        if (__PVT__irq < rhs.__PVT__irq) return true;
        if (rhs.__PVT__irq < __PVT__irq) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FSTATUS___05Fout_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FJOB_DATA___05Fdata___05Fout_t__struct__0 {
    IData/*31:0*/ __PVT__value;
    CData/*0:0*/ __PVT__swmod;

    bool operator==(const Vrev_regtb_gcd_regs___05FJOB_DATA___05Fdata___05Fout_t__struct__0& rhs) const {
        return __PVT__value == rhs.__PVT__value
            && __PVT__swmod == rhs.__PVT__swmod;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FJOB_DATA___05Fdata___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FJOB_DATA___05Fdata___05Fout_t__struct__0& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        if (__PVT__swmod < rhs.__PVT__swmod) return true;
        if (rhs.__PVT__swmod < __PVT__swmod) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FJOB_DATA___05Fdata___05Fout_t__struct__0> : public std::true_type {};

struct Vrev_regtb_gcd_regs___05FJOB_DATA___05Fout_t__struct__0 {
    Vrev_regtb_gcd_regs___05FJOB_DATA___05Fdata___05Fout_t__struct__0 __PVT__data;

    bool operator==(const Vrev_regtb_gcd_regs___05FJOB_DATA___05Fout_t__struct__0& rhs) const {
        return __PVT__data == rhs.__PVT__data;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FJOB_DATA___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FJOB_DATA___05Fout_t__struct__0& rhs) const {
        if (__PVT__data < rhs.__PVT__data) return true;
        if (rhs.__PVT__data < __PVT__data) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FJOB_DATA___05Fout_t__struct__0> : public std::true_type {};
struct Vrev_regtb_gcd_regs___05FRES_ADDR___05Faddr___05Fout_t__struct__0 {
    CData/*7:0*/ __PVT__value;

    bool operator==(const Vrev_regtb_gcd_regs___05FRES_ADDR___05Faddr___05Fout_t__struct__0& rhs) const {
        return __PVT__value == rhs.__PVT__value;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FRES_ADDR___05Faddr___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FRES_ADDR___05Faddr___05Fout_t__struct__0& rhs) const {
        if (__PVT__value < rhs.__PVT__value) return true;
        if (rhs.__PVT__value < __PVT__value) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FRES_ADDR___05Faddr___05Fout_t__struct__0> : public std::true_type {};

struct Vrev_regtb_gcd_regs___05FRES_ADDR___05Fout_t__struct__0 {
    Vrev_regtb_gcd_regs___05FRES_ADDR___05Faddr___05Fout_t__struct__0 __PVT__addr;

    bool operator==(const Vrev_regtb_gcd_regs___05FRES_ADDR___05Fout_t__struct__0& rhs) const {
        return __PVT__addr == rhs.__PVT__addr;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05FRES_ADDR___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05FRES_ADDR___05Fout_t__struct__0& rhs) const {
        if (__PVT__addr < rhs.__PVT__addr) return true;
        if (rhs.__PVT__addr < __PVT__addr) return false;
        return false;
    }
};
template <>
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05FRES_ADDR___05Fout_t__struct__0> : public std::true_type {};




struct Vrev_regtb_gcd_regs___05Fout_t__struct__0 {
    Vrev_regtb_gcd_regs___05FCTRL___05Fout_t__struct__0 __PVT__CTRL;
    Vrev_regtb_gcd_regs___05FSTATUS___05Fout_t__struct__0 __PVT__STATUS;
    Vrev_regtb_gcd_regs___05FJOB_DATA___05Fout_t__struct__0 __PVT__JOB_DATA;
    Vrev_regtb_gcd_regs___05FRES_ADDR___05Fout_t__struct__0 __PVT__RES_ADDR;

    bool operator==(const Vrev_regtb_gcd_regs___05Fout_t__struct__0& rhs) const {
        return __PVT__CTRL == rhs.__PVT__CTRL
            && __PVT__STATUS == rhs.__PVT__STATUS
            && __PVT__JOB_DATA == rhs.__PVT__JOB_DATA
            && __PVT__RES_ADDR == rhs.__PVT__RES_ADDR;
    }
    bool operator!=(const Vrev_regtb_gcd_regs___05Fout_t__struct__0& rhs) const {
        return !(*this == rhs);
    }

    bool operator<(const Vrev_regtb_gcd_regs___05Fout_t__struct__0& rhs) const {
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
struct VlIsCustomStruct<Vrev_regtb_gcd_regs___05Fout_t__struct__0> : public std::true_type {};

class alignas(VL_CACHE_LINE_BYTES) Vrev_regtb_gcd_regs_pkg final {
  public:

    // INTERNAL VARIABLES
    Vrev_regtb__Syms* vlSymsp;
    const char* vlNamep;

    // CONSTRUCTORS
    Vrev_regtb_gcd_regs_pkg();
    ~Vrev_regtb_gcd_regs_pkg();
    void ctor(Vrev_regtb__Syms* symsp, const char* namep);
    void dtor();
    VL_UNCOPYABLE(Vrev_regtb_gcd_regs_pkg);

    // INTERNAL METHODS
    void __Vconfigure(bool first);
};


#endif  // guard
