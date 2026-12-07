#!/bin/bash
# run_dv.sh [build|setup|m1|m2|m3|m4|all] — opensky_riscv2_top P1 DV, the CBflow way:
#   build   firmware images for every test: tb/sw/soc/build_soc.py build --suite everything
#           -> $WA/dv/sw_p1 (manifest.txt + per-test flash.hex / itcm.hex / Spike references;
#           the default OSR2_SW_DIR of tb/uvm/osr2_soc_env.svh)
#   setup   copies tb/workarea/uc_*_P1.tcl into the workarea (missing ones only), then a
#           TB_SETUP run (workspace create + run all) -> TB_SETUP_EXIT
#   m<n>    an M<n>_EXEC run (regression of the vPlan tests of milestone M<n>) on TB_SETUP_EXIT
# Needs the RTL released at LINT_SIGNOFF and the spec at SPEC_EXIT (RTL_SPEC / RTL_LINT runs).
set -e
ROOT=${CBFLOW_ROOT:-/Users/vmerugu/projects/CBflow_clone}
TB=$ROOT/inputs/opensky_riscv2/opensky_riscv2_top/P1/tb
WA=/Users/vmerugu/projects/opensky_riscv2/workarea/opensky_riscv2_top
export CBFLOW_OSS_TOOLS=${CBFLOW_OSS_TOOLS:-$HOME/eda/tools/oss}
step=${1:-all}
build() { python3 $TB/sw/soc/build_soc.py build --suite everything --out $WA/dv/sw_p1 </dev/null; }
uc() { for f in $TB/workarea/uc_*_P1.tcl; do [ -e $WA/$(basename $f) ] || cp $f $WA/; done; }
flow() {   # flow uc run_name
    cd $WA
    if [ -d "P1_run_$1_opensky_riscv2_top_$3" ]; then
        cd "P1_run_$1_opensky_riscv2_top_$3"; $ROOT/bin/cbflow run retrace --from compile1 || true
    else
        $ROOT/bin/cbflow workspace create --config $2; cd "P1_run_$1_opensky_riscv2_top_$3"
    fi
    $ROOT/bin/cbflow run all
}
case $step in
    build) build ;;
    setup) uc; flow TB_SETUP uc_TB_SETUP_P1.tcl p1_tb ;;
    m[1-4]) uc; n=${step#m}; flow M${n}_EXEC uc_M${n}_EXEC_P1.tcl p1_m${n} ;;
    all) build; uc; flow TB_SETUP uc_TB_SETUP_P1.tcl p1_tb; for n in 1 2 3; do flow M${n}_EXEC uc_M${n}_EXEC_P1.tcl p1_m${n}; done ;;
    *) echo "usage: $0 [build|setup|m1|m2|m3|m4|all]"; exit 2 ;;
esac
