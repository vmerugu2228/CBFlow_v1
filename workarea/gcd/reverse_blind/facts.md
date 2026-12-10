# facts — gcd (top gcd)

ports: 19 (137 bits)  modules: 2  flops: 214

## clocks (flop clock nets)
- clk posedge, 214 flops

## resets
- reset sync active-high, 214 flops

## memories
- u_sram_job: sky130_sram_1kbyte_1rw1r_32x256_8
- u_sram_res: sky130_sram_1kbyte_1rw1r_32x256_8

## interface candidates
- apb4 s_apb_ (slave)
- valid_ready req (slave)
- valid_ready resp (master)

## FSM candidates
- gcd.sv:71 ['state'] state_t 6 states

## module tree
- gcd (gcd) flops 96
- u_regs (gcd_regs) flops 118

## SDC: 1 clock(s), 0 generated, 1 input / 1 output delays, 0 false paths
- core_clock 20.0 ns on clk

## UPF: 1 domain(s), 0 isolation, 0 level shifters, 0 switches
- PD_GCD ['.'] {'power': 'VPWR', 'ground': 'VGND'}

## documents
