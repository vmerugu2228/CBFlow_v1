#!/bin/bash
# Re-release finished signoff runs under <FLOW>/<exit> (+ metrics.rpt), refresh
# the block library paths, then republish each block's PRO_EXIT (all flows).
cd "$(dirname "$0")"; C=../bin/cbflow
for b in gcd ctrl_subsys mac_array; do
    $C flow library-manager add --tech skywater_130nm --tag OSS0 --category block \
        --project opensky --path ../test_releases/P0/$b/PNR/PRO_EXIT 2>&1 | grep -E "block $b|ERROR"
done
for r in gcd/P0_run_STA_gcd_oss_u10 gcd/P0_run_PV_gcd_oss_u10 gcd/P0_run_LEC_gcd_oss_u10 \
         ctrl_subsys/P0_run_STA_ctrl_subsys_oss_u10 ctrl_subsys/P0_run_PV_ctrl_subsys_oss_u10 \
         ctrl_subsys/P0_run_LEC_ctrl_subsys_oss_u10 mac_array/P0_run_STA_mac_array_oss_u10; do
    sed -i '' '/^set project(release,tag)/d' $r/setup/user_config.tcl
    (cd $r && ../../$C run retrace --from release_data1 >/dev/null 2>&1 && ../../$C run all > rerelease.log 2>&1
     echo "$r: $(grep -o 'result=[A-Z]*' rerelease.log | tail -1) $(awk '/^release_dir/{print $2}' work/*/release_data1/outputs/release.manifest | sed 's|.*/P0/||')")
done
for b in gcd ctrl_subsys mac_array; do
    (cd $b && ../$C run release --from-run P0_run_PNR_${b}_oss_u10 --publish --override 2>&1 | grep -E "Published:|Not published|ERROR" | sed "s|^|$b: |")
done
