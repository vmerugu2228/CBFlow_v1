#!/bin/bash
# mac_array PNR main trunk only (branch nodes are left alone)
cd "$(dirname "$0")/P0_run_PNR_oss_r1"
for s in route1 pro1 signoff1 export_data1 release_data1; do
  ../../../bin/cbflow run stage --name $s > ../trunk_$s.log 2>&1
  if grep -qE "result=FAIL|FAILED" ../trunk_$s.log; then echo "TRUNK FAIL at $s"; exit 1; fi
  echo "$(date +%H:%M) $s done"
done
echo "TRUNK PASS"
