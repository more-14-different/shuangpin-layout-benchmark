# CKT research workspace

CKT layout research, including historical v4/v5.1/v5.2 searches and later v7
reviews, lives in this repository. These versions retain different scoring
contracts; the [current README](../README.md#current-research) identifies the
latest research and production evidence. The historical
`rime-snow-pinyin/scripts/research` files remain where their frozen R11 imports,
Snow Pinyin dictionaries and replay reports live; they are not copied wholesale
because such a copy cannot run independently and would immediately diverge.

The chronological map of post-R11 method development and production searches is
[`../docs/POST_R11_EXPLORATION.md`](../docs/POST_R11_EXPLORATION.md). It separates
mathematical lower bounds, empirically saturated frontiers and finite-search
negative results, and points to the evidence retained on each pushed branch.

The final 21×21 and 21×26 same-column research snapshots are retained in `main`:
see [the integration and reproduction guide](../docs/research-history/samecol-2026-12-integration.md)
for source commits, reports, compact result fixtures, historical dependencies,
and the boundary with newer v7 publications. Run `just samecol-research-test`
for the retained-result regression checks without starting a search.

The migration boundary is API-based:

- `ckt-v4-core/` owns compact competition, motor-cost and incremental-update code;
- `../tools/` owns corpus/HTML adapters and JS reference exporters;
- `../docs/CKT_v4_BINARY_FORMAT.md` specifies the phase-2 streamed row fixture;
- `../docs/CKT_v4_NATIVE_CORPUS.md` specifies the phase-3 shared corpus and
  fixed-topology scheme update boundary;
- `../docs/CKT_v4_ANNEALING.md` specifies the phase-4 constrained state,
  hybrid incremental/full annealer and resumable checkpoint contract;
- `../docs/CKT_v4_SEARCH_NEIGHBORHOOD.md` specifies the phase-5 expanded
  neighborhood, optional M/D/V guards and topology capability boundary;
- `../docs/CKT_v4_CUDA_BATCH.md` specifies the optional multi-chain CUDA
  backend, persistent cross-generation session and per-generation diagnostics;
- `notes/2026-10-16-ckt-v4-phase6-regular-frontier-design.md` specifies the
  phase-6 regular-topology capability audit, compound moves and Pareto boundary;
- `notes/2026-10-16-ckt-v4-phase6-capability-audit.md` records the reproducible
  840-scheme regular-topology boundary and its source hash;
- `notes/2026-10-16-ckt-v4-phase6-frontier-format.md` specifies append-only
  candidate recovery and deterministic exact CKT/M/D/V Pareto merging;
- `notes/2026-10-17-ckt-v4-phase6-ergonomic-provenance.md` freezes the R11
  20-track loads and MX34 numerical contract, hashes, units and formal gates;
- `notes/2026-10-17-ckt-v4-rank-aware-cognition.md` specifies the default
  rank/visual-scan/page cognition scenario, compact sufficient statistics and
  its experimental-calibration boundary;
- `.cache/` holds restored replay packages and large cross-language fixtures;
- `checkpoints/` holds resumable annealing state.

Both `.cache/` and `checkpoints/` are ignored. The first 21×21/21×26 CPU
annealer now calls the Rust core here; old v3 scripts in Snow Pinyin are
historical evidence, not the place for new v4 algorithm changes.

Eleven historical cache groups were moved to the N: cold archive on 2026-11-28,
and a second slim archive batch (historical publications, `toned-2126-samecol`
worktree cache, and Dec 7–8 R11 verification receipts) was added on 2026-12-09.
See [the cold-storage index and restore guide](../docs/cold-storage/README.md)
(and [batch 1](../docs/cold-storage/batches/2026-11-28-main-fe5e46a/README.md))
for original paths, SHA-256 hashes, related branches and commits. Restore the
required groups before running historical replay-dependent tools or tests;
Git checkout alone does not restore ignored caches such as `R11_integrated_replay`.

Run `just ckt-v4-capability-audit` to rebuild the ignored all-scheme fixture and
capability JSON and to assert the documented regular/special topology boundary.
Run `just ckt-v4-frontier-smoke` for a real 21x26 archive/merge path, and
`just ckt-v4-frontier-memory-smoke` for the bounded-writer-history assertion.
Run `just ckt-v4-ergonomic-smoke` to prove exact load/MX reproduction,
CKT-only trajectory preservation, guarded rejection and schema-aware merging.
Run `just ckt-v4-rank-stats` to export bounded-memory all-scheme rank/page
statistics from the Rust native corpus before refreshing the HTML payload.

The 2026-11-27 cleanup retired the one-off 2026-10-29 helpers
`check_progress.py`, `inspect_results.py`, `extract_pareto.py`,
`generate_final_report.py`, `run_audit_candidates.py`, and
`export_a7_closure_seeds.py` from `tools/`, together with
`selected_pareto_preview.json`. These helpers hard-coded a retired worktree
or private agent-session output and had no callers elsewhere in the repository.
All six preview state keys and Hamming distances were checked against the retained
`notes/2026-10-29-pareto-audit-full.json`; the final reports, seed files and
milestones remain historical evidence. The removed helpers can be recovered from
commit `9839def` with `git show 9839def:tools/<filename>` if their original
external inputs become available. Local replay caches and frozen publication
assets are not disposable solely because they are old or ignored by Git.
