#!/usr/bin/env bash
# opensky_chip P1 PV: hierarchical (released as PRO_EXIT_HIER, not published),
# then flat (PRO_EXIT, published) — one after the other (memory).
cd "$(dirname "$0")"
export PHASE=P1 LIB_TAG=OSS1 FLOWS=PV MAX_PARALLEL=1
PV_MODE=hier RUN=p1_pvhier PUBLISH=0 ./run_signoff.sh opensky_chip PRO_EXIT
PV_MODE=flat RUN=p1_pvflat PUBLISH=1 ./run_signoff.sh opensky_chip PRO_EXIT
