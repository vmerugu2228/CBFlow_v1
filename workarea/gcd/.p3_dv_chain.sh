#!/bin/bash
# gcd P3 DV chain: TB_SETUP (from compile) -> M1..M4 -> DV_SIGNOFF (scratch driver)
WA=/Users/vmerugu/projects/CBflow_clone/workarea/gcd; C=/Users/vmerugu/projects/CBflow_clone/bin/cbflow
say() { echo "[$(date +%H:%M:%S)] $*"; }
rerun() { local d=$1 from=${2:-}; cd "$WA/$d" || return 1
    [ -n "$from" ] && $C run retrace --from "$from" >/dev/null 2>&1
    $C run all > "$WA/$d/rerun.log" 2>&1
    if grep -q "result=PASS" "$WA/$d/rerun.log"; then say "$d: PASS"; else say "$d: FAIL ($(grep -m1 FAILED: $WA/$d/rerun.log))"; return 1; fi; }
create_run() { [ -d "$WA/$2" ] || (cd "$WA" && $C workspace create --config "$1" > "$WA/$2.create.log" 2>&1); rerun "$2"; }
rerun P3_run_TB_SETUP_gcd_p3_tb compile1 || exit 1
for M in M1 M2 M3 M4; do m=$(echo $M | tr A-Z a-z); create_run uc_${M}_EXEC_P3.tcl P3_run_${M}_EXEC_gcd_p3_$m || exit 1; done
create_run uc_DV_SIGNOFF_P3.tcl P3_run_DV_SIGNOFF_gcd_p3_dv
