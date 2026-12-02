#!/bin/bash
# opensky_risc_top system test (inside the CBflow open-source tool container):
#   run.sh <out_dir> <sram_model.v> <program.hex> [+plusargs ...]
# <out_dir>: in the project workarea (e.g. <workarea>/opensky_risc_top/spec2rtl/sys);
# <sram_model.v>: the library tag's memory/verilog model; the RTL comes from the
# block's filelist (../../opensky_risc_top.f). Prints one PASS line or FAIL lines.
set -e
[ $# -ge 3 ] || { echo "usage: run.sh <out_dir> <sram_model.v> <program.hex> [+plusargs]"; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd)
P0=$(cd "$HERE/../.." && pwd)
OUT=$1; MODEL=$2; HEX=$(cd "$(dirname "$3")" && pwd)/$(basename "$3"); shift 3
mkdir -p "$OUT"; cd "$OUT"
sed 's/parameter VERBOSE = 1/parameter VERBOSE = 0/' "$MODEL" > sram_model.v
cp "$HEX" prog.hex
verilator --binary --timing --assert -Wno-fatal -Wno-lint -Wno-style --timescale 1ns/1ps -O2 -j 8 \
    --top-module opensky_risc_top_tb -o sim sram_model.v $(cat "$P0/opensky_risc_top.f") \
    "$HERE/opensky_risc_top_tb.sv" > build.log 2>&1 || { tail -30 build.log; exit 1; }
./obj_dir/sim +nwords=$(wc -l < prog.hex) "$@" | tee sim.log
