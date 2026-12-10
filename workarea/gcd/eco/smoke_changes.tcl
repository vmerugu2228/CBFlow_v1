# ECO engine smoke test (gcd P2 BTO): 3 resizes on the worst setup path + 1 buffer
replace_cell _483_ sky130_fd_sc_hd__maj3_2
replace_cell _505_ sky130_fd_sc_hd__maj3_2
replace_cell _516_ sky130_fd_sc_hd__maj3_2
eco_insert_buffer sky130_fd_sc_hd__buf_4 _288_
