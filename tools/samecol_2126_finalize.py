"""Stage 4 Finalization: Surgical strict-ergonomics polish + Finalists Bundle Export."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import (
    COLUMN_FAMILIES,
    FIRST_KEYS,
    TONE_REGIONS,
    Toned2126Space,
    is_admissible,
)
from samecol_2126_engines import FastCpu2126Scorer, set_below_normal_priority
from samecol_2126_stage2c_sa import exact_descent_samecol, valid_samecol_canonical
from samecol_2126_stage3_breakthrough import is_ergo_better_or_equal
from samecol_2126_stage3b_ergo import strict_ergo_obj


def render_keymap_ascii(space: Toned2126Space, state: dict) -> str:
    """Render a clean 3-row QWERTY keymap showing Key[onsets | rhyme roots]."""
    fk = state["firstKeys"]
    gk = state["groupKeys"]
    p = state["partition"]
    onsets_by_key: dict[str, list[str]] = {chr(65 + i): [] for i in range(26)}
    for i, name in enumerate(space.atom_names):
        label = name.replace("zero-", "")
        onsets_by_key[fk[i]].append(label)
    # Collapse A/E/O if unified
    for k, lst in onsets_by_key.items():
        if {"A", "E", "O"}.issubset(lst):
            lst[:] = [x for x in lst if x not in ("A", "E", "O")] + ["Ø"]

    row_labels = ["上排(2/3声)", "中排(4声)  ", "下排(1/5声)"]
    lines = []
    for r in range(3):
        parts = []
        for ch in TONE_REGIONS[r]:
            on_s = "/".join(onsets_by_key[ch]) if onsets_by_key[ch] else "-"
            # Find all groups mapped to ch in row r
            roots = []
            for g in range(len(gk[r])):
                if gk[r][g] == ch:
                    roots.extend(space.roots[ri] for ri in range(18) if p[ri] == g)
            rh_s = " ".join(roots)
            parts.append(f"{ch}[{on_s}|{rh_s}]")
        lines.append(f"{row_labels[r]}: " + "  ".join(parts))
    return "\n".join(lines)


def main():
    set_below_normal_priority()
    t0 = time.monotonic()
    space = Toned2126Space()
    cpu = FastCpu2126Scorer(n_threads=10)

    calib = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage0-calibration.json").read_text(encoding="utf8")
    )
    base_v52 = calib["baseline"]["cktV52"]
    base_ergo = calib["baseline"]["ergoSummary"]

    s3a = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage3a-breakthrough.json").read_text(encoding="utf8")
    )
    s3b = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage3b-ergo.json").read_text(encoding="utf8")
    )
    s5d_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage5d-qaz7-close.json"
    s5d = json.loads(s5d_path.read_text(encoding="utf8")) if s5d_path.exists() else None
    if s5d is not None:
        s5_best = s5d["best"]
        for fam in ("qaz7", "wsx6", "wsx5", "wsx4"):
            if space.has_family(s5_best["state"], fam) and s5_best["metrics"]["cktV52"] < s3a["results"][fam]["best"]["metrics"]["cktV52"] - 1e-10:
                s3a["results"][fam]["best"] = {
                    "state": s5_best["state"],
                    "memory": s5_best["memory"],
                    "metrics": s5_best["metrics"],
                }

    # Quick surgical AEO-sweep + exact_descent polish on strict-ergo champions
    strict_polished = {}
    for fam in ("qaz7", "wsz7", "vsplit6", "wsx6", "vsplit5", "wsx4", "wsz4"):
        entry = s3b["results"][fam]["bestStrictErgo"]
        if entry is None:
            continue
        cur = copy.deepcopy(entry["state"])
        cur_met = cpu.eval_state(space, cur)
        cur_mem = valid_samecol_canonical(space, cur, fam)
        # Try all 21 unified AEO carriers + exact_descent
        aeo_cands = []
        for k in FIRST_KEYS:
            st2 = copy.deepcopy(cur)
            for ai in space.aeo_indices:
                st2["firstKeys"][ai] = k
            if is_admissible(valid_samecol_canonical(space, st2, fam)):
                aeo_cands.append(st2)
        mets = cpu.eval_states(space, aeo_cands)
        best_a = min(range(len(mets)), key=lambda i: strict_ergo_obj(mets[i], base_ergo, 12.0))
        if strict_ergo_obj(mets[best_a], base_ergo, 12.0) < strict_ergo_obj(cur_met, base_ergo, 12.0) - 1e-10:
            cur = aeo_cands[best_a]
        cur, cm, cmet, _ = exact_descent_samecol(
            space, cpu, cur, fam, objective="cktV52", ergo_limits=base_ergo, ergo_weight=12.0, max_rounds=8
        )
        if is_ergo_better_or_equal(cmet, base_ergo) and cmet["cktV52"] < cur_met["cktV52"] - 1e-10:
            strict_polished[fam] = {"state": cur, "memory": cm, "metrics": cmet}
            print(
                f"  [polished strict {fam:7s}] {cur_met['cktV52']:.6f} -> {cmet['cktV52']:.6f} "
                f"({cmet['cktV52']-base_v52:+.5f}) lp={cmet['leftPinkyPeak']*100:.2f}% rp={cmet['rightPinkyPeak']*100:.2f}% "
                f"home={cmet['minHome']*100:.2f}% sfb={cmet['charSFB']*100:.2f}%",
                flush=True,
            )
        else:
            strict_polished[fam] = {"state": entry["state"], "memory": cur_mem, "metrics": cur_met}

    # Cross-pollinate polished wsz7 strict -> wsz4 if better, etc.
    candidates = []
    # 0. Baseline 冰雪鹮道
    hd_st = space.load_huandao_state()
    candidates.append(
        {
            "id": "baseline_huandao_ec60a3637a99",
            "family": None,
            "role": "baseline",
            "state": hd_st,
            "memory": space.memory(hd_st),
            "metrics": cpu.eval_state(space, hd_st),
        }
    )

    # 1. All 8 Stage 3A best CKT v5.2 champions
    for fam in ("qaz7", "wsz7", "wsx6", "vsplit6", "wsx5", "vsplit5", "wsx4", "wsz4"):
        best = s3a["results"][fam]["best"]
        st = best["state"]
        candidates.append(
            {
                "id": f"{fam}_best_v52",
                "family": fam,
                "role": "best_cktV52",
                "satisfiedFamilies": space.all_satisfied_families(st),
                "state": st,
                "memory": best["memory"],
                "metrics": best["metrics"],
                "summary": space.format_layout_summary(st),
                "keymapAscii": render_keymap_ascii(space, st),
            }
        )

    # 1b. Stage 5 low-M / best-double qaz7 gems (M=17/20 zero=2 & M=16/19 zero=1)
    if s5d is not None:
        for cid, key, role in (
            ("qaz7_m17_zero2_dbl", "bestDoubleV0", "low_m_double"),
            ("qaz7_m16_zero1_5single", "bestM16V0", "ultra_low_m"),
        ):
            item = s5d.get(key)
            if item is not None:
                st = item["state"]
                candidates.append(
                    {
                        "id": cid,
                        "family": "qaz7",
                        "role": role,
                        "satisfiedFamilies": space.all_satisfied_families(st),
                        "state": st,
                        "memory": item["memory"],
                        "metrics": item["metrics"],
                        "summary": space.format_layout_summary(st),
                        "keymapAscii": render_keymap_ascii(space, st),
                    }
                )

    # 2. Strict all-ergonomics champions for all 7 Stage 3B families
    for fam in ("wsz4", "wsx4", "vsplit5", "vsplit6", "wsx6", "wsz7", "qaz7"):
        if fam not in strict_polished:
            continue
        item = strict_polished[fam]
        st = item["state"]
        candidates.append(
            {
                "id": f"{fam}_strict_ergo",
                "family": fam,
                "role": "strict_ergo",
                "satisfiedFamilies": space.all_satisfied_families(st),
                "state": st,
                "memory": item["memory"],
                "metrics": item["metrics"],
                "summary": space.format_layout_summary(st),
                "keymapAscii": render_keymap_ascii(space, st),
            }
        )

    bundle = {
        "version": "samecol-2126-finalists-bundle-v1",
        "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "baseline": calib["baseline"],
        "candidates": candidates,
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-finalists-bundle.json"
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"\nExported {len(candidates)} candidates to {out_path.name} in {time.monotonic()-t0:.1f}s")
    for c in candidates:
        m = c["metrics"]
        mem = c["memory"]
        print(
            f"  {c['id']:30s} | v52={m['cktV52']:.6f} ({m['cktV52']-base_v52:+.5f}) "
            f"dbl={m['doubleScoreV52']:.6f} v51={m['cktV51']:.6f} | "
            f"M={mem['lower']}/{mem['guard']} D={mem['D']} wy={mem['wy']} | "
            f"lp={m['leftPinkyPeak']*100:.2f}% rp={m['rightPinkyPeak']*100:.2f}% "
            f"home={m['minHome']*100:.2f}% mf={m['maxFingerPeak']*100:.2f}% sfb={m['charSFB']*100:.2f}%"
        )


if __name__ == "__main__":
    main()
