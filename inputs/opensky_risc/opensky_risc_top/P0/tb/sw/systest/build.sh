#!/bin/bash
# build.sh <name>  (inside the tool container): <name>.c + crt0.S -> <name>.hex
set -e
cd "$(dirname "$0")"
riscv64-unknown-elf-gcc -march=rv32imac_zicsr_zifencei -mabi=ilp32 -O2 -ffreestanding -nostdlib -nostartfiles -T ${LD:-link.ld} -o $1.elf ${CRT:-crt0.S} $1.c -lgcc
riscv64-unknown-elf-objcopy -O binary $1.elf $1.bin
riscv64-unknown-elf-objdump -d $1.elf > $1.dis
python3 -c "
import struct,sys;d=open('$1.bin','rb').read();d+=b'\0'*(-len(d)%4)
open('$1.hex','w').write('\n'.join('%08x'%w for w in struct.unpack('<%dI'%(len(d)//4),d))+'\n')"
