#!/bin/bash
# Refresh gcd/ctrl_subsys SmartGrid entries with the new metrics/timing/images, then signoff.
cd "$(dirname "$0")"
pub() { (cd $1 && ../../bin/cbflow run release --from-run $2 --publish --override 2>&1 | grep -E "Published:|Not published|ERROR" | sed "s|^|$1 $2: |"); }
pub gcd P0_run_FP_gcd_oss_u10; pub gcd P0_run_PNR_gcd_oss_u10
./run_signoff.sh gcd &
(cd ctrl_subsys/P0_run_FP_ctrl_subsys_oss_u10 && ../../../bin/cbflow run retrace --from export_data1 >/dev/null 2>&1 && ../../../bin/cbflow run all > ../fp_retrace2.log 2>&1)
(cd ctrl_subsys/P0_run_PNR_ctrl_subsys_oss_u10 && ../../../bin/cbflow run retrace --from cts1 >/dev/null 2>&1 && ../../../bin/cbflow run all > ../pnr_retrace2.log 2>&1)
grep -h result= ctrl_subsys/fp_retrace2.log ctrl_subsys/pnr_retrace2.log
pub ctrl_subsys P0_run_FP_ctrl_subsys_oss_u10; pub ctrl_subsys P0_run_PNR_ctrl_subsys_oss_u10
./run_signoff.sh ctrl_subsys
wait
