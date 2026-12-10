# gcd — micro-architecture (recovered)

Every structural statement cites file:line of the original RTL (`rtl/gcd.sv`, `rtl/gcd_regs.sv`).

## 1 Deviations from documents
No documents were supplied; the header comment of gcd.sv:1-19 was taken as the design intent and matches the RTL.

## 2 Parameters
None — fixed 16-bit operands, 256-entry queues (gcd.sv:72-80).

## 3 Module tree
- `gcd` — engine FSM, job / result queue control, SRAM hookup (gcd.sv:21-220).
- `u_regs` (gcd_regs) — PeakRDL-style APB4 register block, 9 registers (gcd_regs.sv:113-121); generated, to be regenerated from gcd_regs.rdl.
- `u_sram_job`, `u_sram_res` — sky130_sram_1kbyte_1rw1r_32x256_8 hard macros (gcd.sv:206-218).

## 4 Clocks and resets
Single clock `clk`, all flops rising edge, SRAM clk0 / clk1 tied to `clk`. `reset` synchronous, active high (gcd.sv:97, 156, 168).

## 5 Interfaces and cycle contracts
- req (valid/ready slave): accepted when `req_val && req_rdy`; `req_rdy = (state == S_IDLE) && !start_q` (gcd.sv:162); req_msg = {a[31:16], b[15:0]}.
- resp (valid/ready master): `resp_val = (state == S_RESP)`, resp_msg = a, held until resp_rdy (gcd.sv:136, 163-164).
- s_apb (APB4 slave): registers per gcd_regs.rdl; no wait states, pslverr always 0 (gcd_regs.sv:430-436).

## 6 Datapath / pipeline
Two 16-bit operand registers a, b; comparator a < b and zero test on b (gcd.sv:89-90). Each S_CALC cycle either swaps (a < b) or subtracts a - b, until b == 0; the result is a (gcd.sv:126-135). Latency = number of swap + subtract steps + 1.

## 7 FSMs (state, transitions, outputs)
state_t, 3 bits (gcd.sv:62-69):

| state | next | condition |
|---|---|---|
| S_IDLE | S_FETCH | start_q (queue wins) (gcd.sv:107) |
| S_IDLE | S_CALC | req_fire (gcd.sv:112) |
| S_FETCH | S_LOAD | always — job SRAM read issued (gcd.sv:119) |
| S_LOAD | S_CALC | operands from job_rd_data (gcd.sv:120-124) |
| S_CALC | S_WRITE / S_RESP | b == 0, by q_mode (gcd.sv:133) |
| S_RESP | S_IDLE | resp_rdy (gcd.sv:136) |
| S_WRITE | S_FETCH / S_IDLE | q_last (gcd.sv:137-145) |

start_pend holds a CTRL.start pulse seen outside S_IDLE (gcd.sv:155-160).

## 8 Memory system (port use per cycle)
- u_sram_job: port 0 write `job_wr_en = push_d && !job_cnt[8]` at job_cnt (gcd.sv:176-180); port 1 read at job_idx in S_FETCH, data used in S_LOAD (one-cycle latency).
- u_sram_res: port 0 write of a at job_idx in S_WRITE; port 1 read at RES_ADDR for RES_DATA (gcd.sv:218).

## 9 Registers / CSRs
CTRL 0x00 (irq_en RW; cnt_clr / start / q_clr single-pulse), STATUS 0x04 (busy, done, irq W1C + hwset, q_busy), RESULT 0x08, OPCOUNT 0x0C, JOB_DATA 0x10 (WO, swmod push), JOB_COUNT 0x14, RES_ADDR 0x18 (RW), RES_DATA 0x1C, RES_COUNT 0x20 — gcd_regs.rdl.

## 10 Interrupts
irq = STATUS.irq & CTRL.irq_en (gcd.sv:204); STATUS.irq set by resp_fire or q_done (gcd.sv:197), cleared by writing 1.

## 11 Reset values
All state, counters and registers 0; state S_IDLE (gcd.sv:97-104, 168-171, 186-188).

## 12 Assertions
- req_rdy implies state == S_IDLE.
- job_cnt <= 256; no job SRAM write when job_cnt[8].
- resp_val stable until resp_rdy.

## 13 Verification plan
Features F1-F6 in gcd.spec.yaml; the read-back gate already checks the register reset / RW values on the original RTL.
