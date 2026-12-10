# Partition of opensky_chip — declared hierarchy vs TritonPart

Source: `P1_run_FCFP_opensky_chip_p1_fcfp/work/FCFP/commit_blocks1/outputs/partition.json` (FCFP commit_blocks); TritonPart balance 10 %, seed 1; top glue cells 3.

| partition | part | child | cells | std um2 | macro um2 | req core um2 | LEF um2 | req/LEF |
|---|---|---|---|---|---|---|---|---|
| declared (cut 75) | ai_subsys | ai_subsys | 2262 | 28534 | 13981130 | 14416432 | 16104412 | 0.895 |
| declared (cut 75) | ctrl_subsys | ctrl_subsys | 880 | 8634 | 31864 | 125750 | 122696 | 1.025 |
| tritonpart (cut 447) | 1 | ctrl_subsys | 2009 | 29028 | 31864 | 329683 | 122696 | 2.687 |
| tritonpart (cut 447) | 0 | ai_subsys | 1133 | 8140 | 13981130 | 14212499 | 16104412 | 0.883 |

Similarity (share of each declared child TritonPart keeps together): ai_subsys 0.999, ctrl_subsys 1.0

**Recommendation: declared** (fcfp(oss,partition,commit) `declared`)
- TritonPart saves -496 % of the cut (447 vs 75 nets; < 20 %): no reason to re-harden
- a TritonPart part does not fit the matched child's LEF at its target utilization
- declared child(ren) over their LEF at the target utilization: ctrl_subsys (resize is the user's)
