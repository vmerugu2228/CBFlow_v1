v {xschem version=3.4.5 file_version=1.2
}
G {}
K {}
V {}
S {}
E {}
T {CBflow AD example CACE testbench: oscillation frequency of dout} 0 -120 0 0 0.3 0.3 {}
C {devices/code.sym} 0 0 0 0 {name=TB only_toplevel=false value="
.lib CACE\{PDK_ROOT\}/CACE\{PDK\}/libs.tech/ngspice/sky130.lib.spice CACE\{corner\}
.include CACE\{DUT_path\}
.option TEMP=CACE\{temperature\}
Vavdd avdd 0 dc CACE\{Vavdd\}
Vdvdd dvdd 0 dc CACE\{Vdvdd\}
Vena ena 0 pwl(0 0 100n 0 110n CACE\{Vdvdd\})
X1 ena dvdd avdd 0 0 dout sky130_ef_ip__rc_osc_500k
C1 dout 0 50f
.control
tran 10n 20u
meas tran t1 when v(dout)=CACE[CACE\{Vdvdd\}/2] rise=4
meas tran t2 when v(dout)=CACE[CACE\{Vdvdd\}/2] rise=8
let freq = 4/(t2-t1)
echo $&freq > CACE\{simpath\}/CACE\{filename\}_CACE\{N\}.data
quit
.endc
"}
