#!/usr/bin/env tclsh
# ═══════════════════════════════════════════════════════════════════════════════
# CBflow AL_GEN — generate (opensource / glayout)
# Layout generation: the generator script (input generator) runs with the
# analog Python packages (PYTHONPATH = CBFLOW_OSS_PYTHON_ANALOG: glayout,
# gdsfactory 7): python3 <script> --design <d> --out <outputs> --pdk <PDK>
# [al_gen(oss,args)]. al_gen(oss,requires) are import-checked first — a missing
# install fails with the install command. -> outputs/<d>.gds (+ <d>.spice).
# ═══════════════════════════════════════════════════════════════════════════════

set run_dir $::env(CBFLOW_RUN_DIR)
source "$run_dir/.run.cbflow.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/utils.tcl"

set FLOW_TYPE "AL_GEN"
set STAGE_NAME "generate"
set NODE_NAME [cbflow_node_name]

source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/config.tcl"
source "$run_dir/work/$FLOW_TYPE/$NODE_NAME/run/setup.tcl"
setup_dirs $run_dir $FLOW_TYPE $NODE_NAME
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_utils.tcl"
source "$::env(FLOW_DIR)/global/utils/utilities/$::env(UTILITIES_VERSION)/oss_flow_utils.tcl"

set design_name [oss_get flow design_name]
source "$::env(CBFLOW_AL_DIR)/utils/utilities/$::env(UTILITIES_VERSION)/oss_al_utils.tcl"

if {![namespace exists ::flow]} { namespace eval ::flow { variable exec_mode "auto"; variable start_time [clock seconds]; variable flow_errors {} } }
set ::flow::exec_mode "auto"

flow_proc load_design {
    set ::gen_script [oss_input generator]
    set ::gen_out "$::WORK_DIR/outputs"
    file mkdir $::gen_out
    set ::gen_py ""
    if {[info exists ::env(CBFLOW_OSS_PYTHON_ANALOG)]} { set ::gen_py $::env(CBFLOW_OSS_PYTHON_ANALOG) }
}

# The analog Python packages must be installed (tool dir python_analog/)
flow_proc check_env {
    set _req [oss_get al_gen oss,requires]
    if {$::gen_py eq "" || ![file isdirectory $::gen_py]} {
        error "glayout is not installed: CBFLOW_OSS_PYTHON_ANALOG ([expr {$::gen_py eq {} ? {unset} : $::gen_py}]) does not exist — install it with global/utils/oss/install_analog_tools.sh, then check with `cbflow-oss check` (needs: $_req)"
    }
    if {[catch {oss_run "$::REPORTS_DIR/requires.log" env PYTHONPATH=$::gen_py python3 -c "import [join $_req {, }]"} _e]} {
        error "generator modules not importable ($_req) from $::gen_py — reinstall with global/utils/oss/install_analog_tools.sh (see $::REPORTS_DIR/requires.log)"
    }
}

# Run the generator
flow_proc generate {
    global design_name
    set _pdk [expr {[info exists ::env(PDK)] ? $::env(PDK) : [file tail [al_pdk]]}]
    oss_run "$::REPORTS_DIR/generator.log" env PYTHONPATH=$::gen_py PDK_ROOT=[file dirname [al_pdk]] PDK=$_pdk \
        python3 $::gen_script --design $design_name --out $::gen_out --pdk $_pdk {*}[oss_get_opt al_gen oss,args]
    if {![file exists "$::gen_out/${design_name}.gds"]} {
        error "the generator wrote no $::gen_out/${design_name}.gds (see $::REPORTS_DIR/generator.log)"
    }
    oss_write_file [oss_stage_out generate.status] \
        "generator $::gen_script\ngds $::gen_out/${design_name}.gds\nnetlist [expr {[file exists $::gen_out/${design_name}.spice] ? "$::gen_out/${design_name}.spice" : "none"}]\n"
    handle_info "generated ${design_name}.gds ([file size $::gen_out/${design_name}.gds] bytes)"
}

oss_exec_all
exit
