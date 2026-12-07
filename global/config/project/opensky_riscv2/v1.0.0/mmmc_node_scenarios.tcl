#!/usr/bin/env tclsh
# Per-node MMMC scenarios — opensky_riscv2 (project-kickoff from opensky_risc;
# re-targeted by role; review with: cbflow flow mmmc-manager list-scenarios / set-node)
array set mmmc {
    cts {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
    cts_opt {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
    eco {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
    extraction {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
    init_atpg {
        setup {
            func_tt_1p80v_rc_typ_25c
        }
        hold  {
            func_tt_1p80v_rc_typ_25c
        }
    }
    init_design {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
    init_scan {
        setup {
            func_tt_1p80v_rc_typ_25c
        }
        hold  {
            func_tt_1p80v_rc_typ_25c
        }
    }
    init_sim {
        setup {
            func_tt_1p80v_rc_typ_25c
        }
        hold  {
            func_tt_1p80v_rc_typ_25c
        }
    }
    place {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
    pro {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
    route {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
    signoff {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
    synthesis {
        setup {
            func_tt_1p80v_rc_typ_25c
        }
        hold  {
            func_tt_1p80v_rc_typ_25c
        }
    }
    timing {
        setup {
            func_ss_1p60v_rc_max_100c
            func_ss_1p60v_rc_max_m40c
        }
        hold  {
            func_ff_1p95v_rc_min_m40c
            func_ff_1p95v_rc_min_100c
        }
    }
}
