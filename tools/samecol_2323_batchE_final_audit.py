"""Batch E (12h Adaptive Campaign Finale):
  1. Certify the final 2 unclosed D=0 M=12/18 champions (d0_m12_unr 2aa127db & d0_m12_b505 d76f9000)
     under exhaustive two_hop_lowrule (1-hop + atomic singleton_exchange + dual_merge_rewire + 2-hop)
     so ALL 22/22 unified D=0 / D=1 / D=2 G=9 low-rule flagships are 100% [C] certified!
  2. Re-verify ALL unified champions on frozen (e37cbcfe) + latest local upstream v5 tables.
  3. Execute full 144 word-auxiliary-policy x 4,096 fee-scenario ({1,2,3,5}^6) minimax-regret audit
     on ALL unified champions + production Liandao baseline!
  4. Update research/config/toned-2323-g9-lowrule-d0-d1-d2-unified-frontier.json with complete
     campaign totals, 144x4096 policyAudit, and D=0->1->2 / r=3->4->5 ROI tables!
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from samecol_2323_common import (
    META_PATH,
    WorkerPool,
)
from samecol_2323_d12_lib import (
    EvalLedger,
    audit_finalists_frozen_and_v5,
    load_syllable_stats,
    occupied_buckets,
)
from samecol_2323_lowrule_lib import (
    sat_lowrule_spec,
    two_hop_lowrule,
)
from samecol_2323_phase5_final_audit import (
    POLICY_INPUT,
    all_144_policies,
    compute_4096_scores_matrix,
    policy_label,
)
from samecol_2323_batchD_crossD_closure import SPECS_D, SPEC_MAP

UNIFIED_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d0-d1-d2-unified-frontier.json"
BATCH_A_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d0-frontier.json"
BATCH_B_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d1-frontier.json"
BATCH_C_JSON = ROOT / "research/config/toned-2323-g9-lowrule-d2-frontier.json"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--close-minutes", type=float, default=25.0)
    parser.add_argument("--workers", type=int, default=14)
    args = parser.parse_args()

    t0 = time.monotonic()
    stats = load_syllable_stats()
    triples = stats["sylTriples"]

    unified = json.loads(UNIFIED_JSON.read_text(encoding="utf8"))
    by_track: dict[str, dict] = {}
    for e in unified["finalists"]:
        for tr in e["tracks"]:
            by_track[tr] = e

    unclosed_tracks = [sp["name"] for sp in SPECS_D if sp["name"] in by_track and not by_track[sp["name"]].get("closed", False)]
    print(f"=== Batch E: Final Closure ({len(unclosed_tracks)} unclosed: {unclosed_tracks}) + 144x4096 Policy Audit ===", flush=True)

    bests: dict[str, dict] = {}
    closed: dict[str, bool] = {}

    extra_evals = 0
    if unclosed_tracks:
        pool = WorkerPool(n_workers=args.workers)
        ledger = EvalLedger(pool)
        try:
            # Seed ledger with current unclosed track states
            init_recs = ledger.eval_batch([(by_track[nm]["state"], f"init:{nm}") for nm in unclosed_tracks])
            for nm, rec in zip(unclosed_tracks, init_recs):
                rec["buckets"] = occupied_buckets(rec["state"], triples)
                bests[nm] = rec
                closed[nm] = False

            dl = time.monotonic() + args.close_minutes * 60.0
            for idx, nm in enumerate(unclosed_tracks):
                sp = SPEC_MAP[nm]
                rem_tr = len(unclosed_tracks) - idx
                alloc = max(30.0, (dl - time.monotonic()) / rem_tr)
                before = bests[nm]["score1x"]
                cur, is_cl, n_imp = two_hop_lowrule(ledger, bests[nm], sp, stats, min(dl, time.monotonic() + alloc), top_k_near=28)
                cur["buckets"] = occupied_buckets(cur["state"], triples)
                bests[nm] = cur
                closed[nm] = is_cl
                # Also absorb into any other unclosed track if better
                for r in ledger.records.values():
                    if "buckets" not in r:
                        r["buckets"] = occupied_buckets(r["state"], triples)
                    for nm2 in unclosed_tracks:
                        if sat_lowrule_spec(r, SPEC_MAP[nm2], triples) and r["score1x"] < bests[nm2]["score1x"] - 1e-7:
                            bests[nm2] = r
                            closed[nm2] = False
                print(
                    f"  [E-Close] {nm:16s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed[nm]}, B={bests[nm]['buckets']})",
                    flush=True,
                )
            # Second pass if any track got absorbed with a new better state
            still = [nm for nm in unclosed_tracks if not closed[nm]]
            for nm in still:
                if time.monotonic() >= dl - 10.0:
                    break
                sp = SPEC_MAP[nm]
                before = bests[nm]["score1x"]
                cur, is_cl, n_imp = two_hop_lowrule(ledger, bests[nm], sp, stats, dl, top_k_near=28)
                cur["buckets"] = occupied_buckets(cur["state"], triples)
                bests[nm] = cur
                closed[nm] = is_cl
                print(
                    f"  [E-Close-p2] {nm:13s}: {before:.6f} -> {bests[nm]['score1x']:.6f} (imp={n_imp}, closed={closed[nm]}, B={bests[nm]['buckets']})",
                    flush=True,
                )
            extra_evals = ledger.new_evals
        finally:
            pool.close()

    # Merge updated unclosed tracks back into unified finalist_map
    finalist_map: dict[str, tuple[list[str], dict, bool]] = {}
    for sp in SPECS_D:
        nm = sp["name"]
        if nm in bests:
            r = bests[nm]
            h = r["hash"]
            cl = closed[nm]
        elif nm in by_track:
            e = by_track[nm]
            r = {"state": e["state"], "memory": e["memory"]}
            h = e["hash"]
            cl = bool(e.get("closed", False))
        else:
            continue
        if h not in finalist_map:
            finalist_map[h] = ([nm], r, cl)
        else:
            labels, rec0, cl0 = finalist_map[h]
            labels.append(nm)
            finalist_map[h] = (labels, rec0, cl0 or cl)

    print(f"\n[Audit] Re-verifying all {len(finalist_map)} unique unified champions on frozen + latest upstream v5...", flush=True)
    baseline, entries = audit_finalists_frozen_and_v5(finalist_map, triples, n_workers=min(args.workers, 10))

    # Full 144-policy x 4,096-scenario minimax audit across ALL unified champions + Liandao!
    print(f"\n[144-Policy Audit] Running 144 policies x 4,096 fee scenarios on {len(entries)} unified champions + Liandao...", flush=True)
    policies = all_144_policies()
    default_pol = {"word2": "21", "word3": "231", "word4": "14"}
    default_idx = policies.index(default_pol)
    meta = json.loads(META_PATH.read_text(encoding="utf8"))

    liandao_cfg = json.loads((ROOT / "research/config/toned-2121-wsx4-nv-qr.json").read_text(encoding="utf8"))
    audit_targets = [("Liandao_21x21_D2", "3adc870fdde4", liandao_cfg["state"])] + [
        (",".join(e["tracks"]), e["hash"], e["state"]) for e in entries
    ]

    pol_audit: list[dict[str, Any]] = []
    pool_pol = WorkerPool(n_workers=args.workers, atomic_input=POLICY_INPUT)
    try:
        for label, h, st in audit_targets:
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
                futs = [ex.submit(pool_pol.evaluate_state, st, f"{label}:{policy_label(pol)}", pol) for pol in policies]
                pol_res = [f.result() for f in futs]
            mat = compute_4096_scores_matrix(pol_res, meta)
            best_s = mat.min(axis=0, keepdims=True)
            rel_reg = (mat - best_s) / best_s
            max_reg = rel_reg.max(axis=1)
            mean_reg = rel_reg.mean(axis=1)
            order = sorted(range(len(policies)), key=lambda i: (float(max_reg[i]), float(mean_reg[i])))
            rob_i = order[0]
            rec = {
                "label": label,
                "hash": h,
                "defaultPolicy": "21/231/14",
                "default1x": pol_res[default_idx]["score"],
                "default5x": pol_res[default_idx]["scenarios"]["5"],
                "defaultMaxRelRegret": float(max_reg[default_idx]),
                "robustPolicy": policy_label(policies[rob_i]),
                "robust1x": pol_res[rob_i]["score"],
                "robust5x": pol_res[rob_i]["scenarios"]["5"],
                "robustMaxRelRegret": float(max_reg[rob_i]),
            }
            pol_audit.append(rec)
            print(
                f"  [144-POL] {label:28s} | def(21/231/14)={rec['default1x']:.6f}(maxReg={100*rec['defaultMaxRelRegret']:.3f}%) | "
                f"robust={rec['robustPolicy']} 1x={rec['robust1x']:.6f}(maxReg={100*rec['robustMaxRelRegret']:.3f}%)",
                flush=True,
            )
    finally:
        pool_pol.close()

    # Compute campaign totals across Batches A, B, C, D, E
    ev_a = json.loads(BATCH_A_JSON.read_text(encoding="utf8"))["totalEvaluated"] if BATCH_A_JSON.exists() else 0
    ev_b = json.loads(BATCH_B_JSON.read_text(encoding="utf8"))["totalEvaluated"] if BATCH_B_JSON.exists() else 0
    ev_c = json.loads(BATCH_C_JSON.read_text(encoding="utf8"))["totalEvaluated"] if BATCH_C_JSON.exists() else 0
    ev_d = unified.get("totalEvaluated", 0)
    ev_pol = len(audit_targets) * len(policies)

    # Build clean ROI summary tables from final verified entries
    by_tr_final = {tr: e for e in entries for tr in e["tracks"]}
    roi_curves = {
        "ruleSaturationG9": {
            "d1_rp55": {
                "r3_M13": by_tr_final.get("d1_m13_rp55", json.loads(BATCH_B_JSON.read_text(encoding="utf8"))["finalists"][0])["frozen"]["score1x"]
                if "d1_m13_rp55" in by_tr_final else next(e["frozen"]["score1x"] for e in json.loads(BATCH_B_JSON.read_text(encoding="utf8"))["finalists"] if "d1_m13_rp55" in e["tracks"]),
                "r4_M14": by_tr_final["d1_m14_5col_rp55"]["frozen"]["score1x"],
                "r5_M15": by_tr_final["probe_d1_r5_rp55"]["frozen"]["score1x"],
            },
            "d2_all4_rp45": {
                "r3_M14": next(e["frozen"]["score1x"] for e in json.loads(BATCH_C_JSON.read_text(encoding="utf8"))["finalists"] if "d2_m14_all4_rp45" in e["tracks"]),
                "r4_M15": by_tr_final["d2_m15_all4_rp45"]["frozen"]["score1x"],
                "r5_M16": by_tr_final["probe_d2_r5_all4"]["frozen"]["score1x"],
            },
        },
        "dProgressionG9_r4": {
            "rp75": {
                "D0_M13": next(e["frozen"]["score1x"] for e in json.loads(BATCH_A_JSON.read_text(encoding="utf8"))["finalists"] if "d0_m13_rp75" in e["tracks"]),
                "D1_M14": by_tr_final["d1_m14_rp75"]["frozen"]["score1x"],
                "D2_M15": by_tr_final["d2_m15_rp75"]["frozen"]["score1x"],
            },
            "rp55": {
                "D1_M14": by_tr_final["d1_m14_5col_rp55"]["frozen"]["score1x"],
                "D2_M15": by_tr_final["d2_m15_rp55"]["frozen"]["score1x"],
            },
            "rp45": {
                "D1_M14": next(e["frozen"]["score1x"] for e in json.loads(BATCH_B_JSON.read_text(encoding="utf8"))["finalists"] if "d1_m14_rp45" in e["tracks"]),
                "D2_M15": by_tr_final["d2_m15_rp45"]["frozen"]["score1x"],
            },
        },
    }

    out = {
        "version": "toned-2323-g9-lowrule-d0-d1-d2-unified-ckt61-v7-v2",
        "contract": {
            "capacity": [23, 23],
            "soundKeys": "BCDEFGHJKLMNPQRSTWXYZ;/",
            "auxiliaryKeySet": "AVUIO",
            "shapeKeysByMeaning": "AVUIO",
            "toneKeysByTone": "IVUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRegions": {"tone4_upper": "QWERTYP", "tone23_home": "SDFGHJKL;", "tone15_lower": "ZXCBNM/"},
            "usedRows": [7, 9, 7],
            "wordAuxiliaryPolicy": {"word2": "21", "word3": "231", "word4": "14"},
            "ckt61Version": "ckt61-progressive-annealing-v7-pair-merge",
            "profile": "21x21-toned",
        },
        "campaignSummary": {
            "batchA_D0_evals": ev_a,
            "batchB_D1_evals": ev_b,
            "batchC_D2_evals": ev_c,
            "batchD_CrossD_evals": ev_d,
            "batchE_Close_evals": extra_evals,
            "batchE_PolicyAudit_evals": ev_pol,
            "totalExactEvaluations": ev_a + ev_b + ev_c + ev_d + extra_evals + ev_pol,
            "allClosedCount": sum(1 for e in entries if e["closed"]),
            "uniqueFinalistsCount": len(entries),
        },
        "baselineLiandao": baseline,
        "roiCurves": roi_curves,
        "policyAudit144x4096": pol_audit,
        "finalists": entries,
    }
    UNIFIED_JSON.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf8")

    print(f"\n=== BATCH E COMPLETE ({len(entries)} unique champions, {out['campaignSummary']['allClosedCount']}/{len(entries)} [C], total campaign evals={out['campaignSummary']['totalExactEvaluations']}, batchE={((time.monotonic()-t0)/60):.1f}m) ===", flush=True)
    for e in entries:
        m, eg, f, v = e["memory"], e["ergonomics"], e["frozen"], e["latestUpstreamV5"]
        cl = "C" if e["closed"] else "."
        print(
            f"  [{cl}] {','.join(e['tracks']):28s} ({e['hash'][:8]}) D{m['D']} r={m['rules']} M={m['lower']:2d}/{m['guard']:2d} B={e['occupiedBuckets']:3d}/529 | "
            f"1x={f['score1x']:.6f}({f['deltaVsLiandao']:+.4f}) 5x={f['scenarios']['5']:.4f} v5d={v['deltaVsLiandao']:+.4f} | "
            f"LP4={100*eg['lpPeak4']:4.2f}% RP4={100*eg['rpPeak4']:5.2f}% LI4={100*eg['liPeak4']:5.2f}% RI4={100*eg['riPeak4']:5.2f}% | {e['onset']}",
            flush=True,
        )


if __name__ == "__main__":
    main()
