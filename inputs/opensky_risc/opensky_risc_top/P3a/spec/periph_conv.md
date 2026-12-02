# SR-E1 peripheral blocks — common conventions

Each peripheral is its own small block with its own CBflow block spec, SystemRDL
register file and generated register block, built with the spec2rtl skill
(`/Users/vmerugu/projects/CBflow_clone/.claude/skills/spec2rtl/SKILL.md` and
`reference.md`). The register maps and behaviour are in `uarch.md` section 7
(CLINT, PLIC) and section 9 (the others); the source document is the design
specification PDF, section 5 and 6.

## Directory per block
`<B>/periph/<name>/` with `spec/<name>.spec.yaml`, `spec/<name>_regs.rdl`,
`rtl/<name>.sv` (+ helper modules `<name>_*.sv` if needed), `work/` (ctx.md,
gate.json, logs), `tb/` (written by a different engineer: do not write tests
there if you are the RTL author).

## Interface (identical for every block)
| Port | Dir | Width | |
|---|---|---|---|
| `clk` | in | 1 | 50 MHz system clock (spec clock name `clk_core`, period 20.0 ns, uncertainty 0.25) |
| `rst` | in | 1 | synchronous, active high |
| `s_apb_psel, s_apb_penable, s_apb_pwrite` | in | 1 | APB4 slave, interface name `csr`, prefix `s_apb_` |
| `s_apb_pprot` | in | 3 | |
| `s_apb_paddr` | in | 12 (CLINT 16, PLIC 22) | byte address inside the block |
| `s_apb_pwdata` | in | 32 | |
| `s_apb_pstrb` | in | 4 | |
| `s_apb_pready, s_apb_pslverr` | out | 1 | |
| `s_apb_prdata` | out | 32 | |
| `irq` | out | 1 | level interrupt to the PLIC (blocks that have one) |
| block pins | | | named in the table below |

- Module name = block name = `sr_<x>`. One clock, one reset. No latches, no
  tri-states (bidirectional pads are `_i` / `_o` / `_oe` triples).
- Every input that comes from a pad is asynchronous: pass it through a 2-flop
  synchroniser inside the block before any use.
- Registers only through the generated register block. Use SystemRDL properties
  for side effects (`woclr`, `singlepulse`, `swacc`, `swmod`, `hwset`, counters,
  external regs when a read / write has a side effect such as a FIFO pop).
  `littleendian = true;` and `default regwidth = 32;` as in
  `/Users/vmerugu/projects/CBflow_clone/inputs/opensky/gcd/P3/spec/gcd_regs.rdl`.
- Unmapped offsets read 0, ignore writes, no `pslverr`.
- `s_apb_paddr[1:0]` are ignored. The system AHB-to-APB bridge always presents a word-aligned
  `paddr` and puts the byte lanes on `pstrb` (a byte or halfword load of a register returns that
  register's bits; a read side effect, e.g. a FIFO pop or a PLIC claim, happens on any byte
  of the register). A write with `pstrb` = 0 changes nothing and has no side effect.
- Power section of the spec: one always-on domain `PD_<NAME>`, supply VPWR / VGND,
  `switchable: false`. No memories. `io_timing` 40 / 40 / 0.033 as the top spec.
- Features in the spec: one per behaviour group, each with test names
  (`<name>_<what>_test`), milestone M2.

## Blocks and pins
| Block | Pins (besides clk / rst / APB / irq) | Notes |
|---|---|---|
| `sr_uart` | `tx` out, `rx` in | uarch 9 UART0. DLAB-banked DLL / DLM. Reset divisor 1 |
| `sr_spi` | `sck` out, `mosi` out, `miso` in, `csn[3:0]` out | uarch 9 SPI0 |
| `sr_i2c` | `scl_i` in, `scl_oe` out, `sda_i` in, `sda_oe` out | open drain: the pad is driven low when `*_oe` = 1 |
| `sr_gpio` | `gpio_i[15:0]` in, `gpio_o[15:0]`, `gpio_oe[15:0]`, `gpio_pu[15:0]`, `gpio_pd[15:0]` out, `pwm_i[1:0]` in, `irq[7:0]` out | `irq` is 8 bits (pins 0-7, PLIC sources 4-11). With PINMUX[n] = 1 pin 14+n is driven by `pwm_i[n]` with output enable forced on |
| `sr_timer` | `pwm_o[1:0]` out, `irq[1:0]` out | two identical timers; `irq[n]` = IP & enable of timer n |
| `sr_wdt` | `wdt_rst` out, `por` in | `por` = the pin reset only: STATUS[0] (reset cause) is cleared by `por`, not by `rst`. `rst` = system reset (includes the watchdog's own reset). `wdt_rst` high for 16 cycles on expiry |
| `sr_clint` | `irq_msi` out, `irq_mti` out, `mtime[63:0]` out (no `irq` port) | uarch 7. paddr 16 bits |
| `sr_plic` | `src[16:1]` in (level, already synchronous), `irq_mei` out (no `irq` port) | uarch 7. paddr 22 bits. One context |

## Gates the RTL author must pass before reporting
`s2r.py gate --only lint,synth,ports` (all PASS), plus a short smoke simulation of
your own kept under `work/` (not `tb/`) showing register read-back and one basic
function. The independent testbench and the formal gate are run afterwards.
