#!/bin/bash
# debug helper: spike_log.sh <elf> [lines]  -> last lines of the Spike execution log (run inside the tool container)
spike --isa=rv32imac_zicsr_zifencei_zicntr_zihpm --priv=mu --pmpregions=8 --pmpgranularity=4 -m0x80000000:0x400000 -l --log-commits "$1" 2>&1 | tail -${2:-40}
