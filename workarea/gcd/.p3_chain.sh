#!/bin/bash
# gcd P3 spec-to-GDS re-run after an RTL change (scratch driver)
WA=/Users/vmerugu/projects/CBflow_clone/workarea/gcd; C=/Users/vmerugu/projects/CBflow_clone/bin/cbflow
say() { echo "[$(date +%H:%M:%S)] $*"; }
rerun() {   # rerun <run dir> [from]  — retrace from the first input, run all
    local d=$1 from=${2:-}
    cd "$WA/$d" || { say "$d: missing"; return 1; }
    if [ -n "$from" ]; then $C run retrace --from "$from" >/dev/null 2>&1; fi
    $C run all > "$WA/$d/rerun.log" 2>&1
    if grep -q "result=PASS" "$WA/$d/rerun.log"; then say "$d: PASS"; else say "$d: FAIL ($(grep -m1 FAILED: $WA/$d/rerun.log))"; return 1; fi
}
create_run() {  # create_run <uc> <run dir>
    [ -d "$WA/$2" ] || (cd "$WA" && $C workspace create --config "$1" > "$WA/$2.create.log" 2>&1)
    rerun "$2"
}
rerun P3_run_RTL_SPEC_gcd_p3_spec spec1 || exit 1
rerun P3_run_RTL_LINT_gcd_p3_lint rtl1 || exit 1
( rerun P3_run_RTL_CDC_gcd_p3_cdc rtl1; rerun P3_run_UPF_CHECK_gcd_p3_upf rtl1 ) &
( rerun P3_run_SYNTH_gcd_p3_synth rtl1 && rerun P3_run_FP_gcd_p3_b1 netlist1 && rerun P3_run_PNR_gcd_p3_b1 netlist1 ) > "$WA/.p3_pd_chain.log" 2>&1 &
rerun P3_run_TB_SETUP_gcd_p3_tb spec1 || { wait; exit 1; }
for M in M1 M2 M3 M4; do m=$(echo $M | tr A-Z a-z); create_run uc_${M}_EXEC_P3.tcl P3_run_${M}_EXEC_gcd_p3_$m || break; done
create_run uc_DV_SIGNOFF_P3.tcl P3_run_DV_SIGNOFF_gcd_p3_dv
wait
say "PD chain:"; cat "$WA/.p3_pd_chain.log"
