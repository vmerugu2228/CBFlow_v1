#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow RTL_CDC — cdc_setup (opensource / container tclsh)
# CDC set-up: the clocks from the staged SDC (cdc.sdc — opencdc reads SDC
# create_clock / groups) and the RTL as Verilog through sv2v or yosys-slang
# (<arr>(oss,cdc,converter); opencdc does not read SystemVerilog unpacked structs / packages)
# -> design_sv2v.v. CBFLOW_CDC is defined (RTL can select CDC-traceable models, e.g. a behavioural ICG).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "RTL_CDC"
set STAGE_NAME "cdc_setup"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_flow_utils.tcl"

set design_name [oss_get flow design_name]
source "$::env(CBFLOW_RTL_DIR)/utils/utilities/$::env(UTILITIES_VERSION)/oss_rtl_utils.tcl"

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

flow_proc setup {
    file copy -force [oss_input sdc] [oss_stage_out cdc.sdc]
    # converter <arr>(oss,cdc,converter): sv2v (unset) or yosys_slang (the lint / synthesis front end:
    # elaborated, proc'd, written as Verilog-2005 — for IP code sv2v cannot convert)
    set _conv [oss_get_opt [oss_flow_arr] oss,cdc,converter]
    if {$_conv eq "yosys_slang"} {
        oss_run "$::REPORTS_DIR/convert.log" yosys -q -p "plugin -i slang; read_slang --ignore-initial -D CBFLOW_CDC --top [rtl_top] [join [rtl_init_fl_args yosys_slang]] [rtl_init_out stubs.v] [join [rtl_init_sources]]; hierarchy -top [rtl_top]; proc -norom; memory; bwmuxmap; bmuxmap; demuxmap; opt_clean; write_verilog -noattr [oss_stage_out design_sv2v.v]"
    } elseif {$_conv in {"" sv2v}} {
        # sv2v rejects empty named overrides (.dtype ()) some IPs use (staged copies without them) and
        # converts every module it reads (files not reachable from the top are left out)
        rtl_py "$::REPORTS_DIR/sv2v_prep.log" sv2v-prep --top [rtl_top] --out [oss_stage_out sv2v_src] --list [oss_stage_out sv2v_sources.f] {*}[rtl_init_sources]
        set _fh [open [oss_stage_out sv2v_sources.f]]; set _srcs [split [string trim [read $_fh]] \n]; close $_fh
        oss_run "$::REPORTS_DIR/sv2v.log" sh -c "sv2v --define=SYNTHESIS --define=CBFLOW_CDC [join [lmap _a [rtl_init_fl_args yosys_verilog] {string map {-I --incdir= -D --define=} $_a}]] [join $_srcs] > [oss_stage_out design_sv2v.v]"
    } else {
        error "[oss_flow_arr](oss,cdc,converter) '$_conv': expected sv2v or yosys_slang"
    }
    set _fh [open [oss_stage_out cdc.sdc]]; set _t [read $_fh]; close $_fh
    handle_info "CDC clocks: [llength [regexp -all -inline {create_clock} $_t]] (from [file tail [oss_input sdc]])"
}

oss_exec_all
exit
