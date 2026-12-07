# CBflow open-source IP pool

Permissively licensed, industry-standard digital IP (RTL) that CBflow designs reuse instead of
re-writing: bus / interconnect, peripherals, RISC-V cores + debug, interfaces / DSP / crypto.
Managed with `RTL/utils/oss/ip_pool.py` and the **openip** skill (`.claude/skills/openip/`).

```
ip_pool/
  policy.yaml                 licence policy (allow / deny SPDX, text fingerprints, size cap)
  schema/ip.schema.json       ip.yaml schema       schema/recipe.schema.json   recipe schema
  recipes/<family>.yaml       how to import one upstream family (+ recipes/<family>/ smoke TBs,
                              qual wrappers — CBflow-authored)
  catalog.json                generated (ip_pool.py catalog --rebuild); never hand-edited
  <category>/<family>/<version>/
      ip.yaml                 metadata: upstream commit, licence, filelist, provides (functions),
                              silicon tier + evidence, status, qualification results
      LICENSE* NOTICE*        upstream licence files, verbatim
      rtl/                    vendored subset, upstream relative paths
      qual/                   qualification evidence (log tails, synthesis stats)
  .work/                      scratch (git-ignored)
```

## Rules
- **Licences**: only `policy.yaml` `allow` (Apache-2.0, BSD-2/3, MIT, ISC, SHL-0.51/2.0/2.1,
  CERN-OHL-P-2.0). Detected at import from LICENSE texts and every file's SPDX header / banner;
  denied, unknown or ambiguous -> `rejected`. Never assumed from a recipe.
- **Status**: `candidate` after import; `qualified` when every function passes lint, sky130
  synthesis (area / Fmax) and its test — all CBflow runs in the `ippool` project (`qualify`
  launches them, `record` writes the results); `deprecated` / `rejected` otherwise.
- **Silicon tier** (`silicon.tier`): `proven` (cited working silicon), `gray` (taped out without
  per-block results, or a closely related variant proven), `fpga` (widely used, no ASIC
  evidence), `none`. proven / gray need evidence entries with a source.
- **Versions**: pinned to an upstream commit; a qualified version directory is immutable — a
  change is a new version; old versions are retired only when no design uses them.
- **Size**: vendor the RTL subset only; files over 2 MB are refused.

## Commands
```bash
P=RTL/utils/oss/ip_pool.py
python3 $P catalog --rebuild                         # list + regenerate catalog.json
python3 $P search uart --tier proven                 # find (terms, --category, --protocol, --role, --status)
python3 $P show common_cells                         # metadata of one family / function
python3 $P import <family> [--ref <tag|sha>]         # fetch + vendor + licence check (recipes/<family>.yaml)
python3 $P qualify <family> [--dry-run]              # CBflow runs in the ippool project (RTL_SPEC/LINT, SYNTH/STA; AL_PV)
python3 $P record <family> [--dry-run]               # run reports -> ip.yaml qualification
python3 $P resolve fifo_v3 cdc_fifo_gray -o ips.f    # dependency closure -> filelist (+incdir / +define)
python3 $P update --check-only                       # newer upstream tags than the pool's
python3 $P audit --filelist <f> --bom bom.json       # licence / status BOM of a design
python3 $P lint-meta                                 # schema, licence files, sizes
```
