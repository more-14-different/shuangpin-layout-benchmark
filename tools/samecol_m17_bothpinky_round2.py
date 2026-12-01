"""Round 2 Laser Strike: True Top-8 Exact-Verified Low-RP D<=2 Onsets + Cross-Basin G=9/G=10 Porting
to definitively test whether ANYTHING can beat `wsx4_m17_bothPinky_9159` (9.158661, M=17/22, lp=9.035%, rp=4.717%)
and to unlock `G=9 M=18/22 (rules=5)`, `M=17/22 ergoAll4 (lp<=9.0324%)`, and `wsx4 M=19..20/24`.

Fixes from Round 1 diagnostic (4,064 exact onset evals):
  1. Uses TRUE top-8 exact-verified D<=2 onsets (k->C,p->S; k->S,p->C; k->R,p->S; k->C,p->N;
     k->N,p->S; k->C,p->R; plus strict-lp<=liandao k->P,s->C and k->P,c->S!).
  2. Ports ALL top G=9 partitions (vsplit5_g9_pure_dbl, vsplit5_g9_lp, vsplit5_g9_m17,
     vsplit5_chP_m18_bothPinky 436-bucket partition, wsx4_m17_lowSfb, etc.) directly into wsx4 & vsplit5!
  3. Dedicated rules=5 seed & basin tracking for M=18/22 so it doesn't stall on M=17 rules=4.
  4. Dedicated strict-ergoAll4 (k->P,s->C) seeding for M=17/22, M=18/22, M=20/24.
"""
from __future__ import annotations

import argparse
import copy
import json
from pathlib import Path
import random
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2121_common import (
    COLUMN_FAMILIES,
    ExactV52Evaluator,
    Toned2121Space,
    load_7e_baseline,
)
from samecol_gpu_relabel import (
    FastCpuV52Scorer,
    GpuQapRelabeler,
    set_below_normal_priority,
)
from samecol_stage2_anneal import reorder_columns_first, valid_samecol_state
from samecol_d2_search import is_ergo_strict
from samecol_m17_bothpinky_deep import (
    LP_TIGHT,
    LP_WIDE,
    RP_LOW_SFB,
    SFB_LOW,
    descent_deep,
    gpu_relabel_deep,
    lns_ruin_recreate,
    log,
    obj_track,
    ok_mem,
    random_partition,
    random_valid_group_keys,
    sa_deep,
    split_partition_to_rules5,
    surgical_2_3_deep,
)

TRACKS_R2 = (
    "m17_bp",
    "m17_ergoAll4",
    "m17_lowSfb",
    "m18_bp",
    "m18_r5_only",
    "m19_bp",
    "m20_bp",
    "m20_ergoAll4",
)


class R2Board:
    def __init__(self, space: Toned2121Space, limits: dict, fam: str):
        self.space = space
        self.limits = limits
        self.fam = fam
        self.best: dict[str, dict | None] = {t: None for t in TRACKS_R2}
        self.archive: list[dict] = []

    def _add_archive(self, ent: dict) -> None:
        if ent["mem"]["m"] > 18 or ent["mem"]["guard"] > 22:
            return
        k = ent["key"]
        for old in self.archive:
            if old["key"] == k:
                return
        sig = (tuple(ent["state"]["partition"]), tuple(ent["state"]["firstKeys"]))
        for i, old in enumerate(self.archive):
            if (tuple(old["state"]["partition"]), tuple(old["state"]["firstKeys"])) == sig:
                if ent["metrics"]["cktV52"] < old["metrics"]["cktV52"] - 1e-12:
                    self.archive[i] = copy.deepcopy(ent)
                return
        self.archive.append(copy.deepcopy(ent))
        self.archive.sort(key=lambda e: e["metrics"]["cktV52"])
        if len(self.archive) > 20:
            self.archive = self.archive[:20]

    def record(self, state: dict, mem: dict | None, met: dict, tag: str) -> None:
        if not ok_mem(mem, 20, 24, 2):
            return
        reord = reorder_columns_first(state, self.fam)
        if reord is None:
            return
        mm = valid_samecol_state(self.space, reord, self.fam)
        if not ok_mem(mm, 20, 24, 2):
            return
        fm = dict(mm)
        fm.update(met)
        if fm["rightPinky"] > self.limits["rightPinky"] + 1e-12 or fm["pinky"] > LP_WIDE + 1e-12:
            return
        ent = {"key": self.space.state_key(reord), "tag": tag, "mem": mm, "metrics": fm, "state": copy.deepcopy(reord)}

        def upd(tr: str) -> None:
            cur = self.best[tr]
            if cur is None or fm["cktV52"] < cur["metrics"]["cktV52"] - 1e-12:
                self.best[tr] = copy.deepcopy(ent)

        if is_ergo_strict(fm, self.limits):
            upd("m20_ergoAll4")
            if mm["m"] <= 17 and mm["guard"] <= 22:
                upd("m17_ergoAll4")

        if fm["pinky"] <= LP_TIGHT + 1e-12:
            upd("m20_bp")
            if mm["m"] <= 19:
                upd("m19_bp")
            if mm["m"] <= 18 and mm["guard"] <= 22:
                upd("m18_bp")
                self._add_archive(ent)
                if mm["g"] == 9 and mm["rules"] == 5:
                    upd("m18_r5_only")
            if mm["m"] <= 17 and mm["guard"] <= 22:
                upd("m17_bp")
                if (
                    fm["pinky"] <= 0.0905 + 1e-12
                    and fm["rightPinky"] <= RP_LOW_SFB + 1e-12
                    and fm["sameFingerOther"] <= SFB_LOW + 1e-12
                ):
                    upd("m17_lowSfb")

    def summary(self) -> str:
        def f(tr: str) -> str:
            e = self.best[tr]
            if not e:
                return "None"
            m = e["metrics"]
            return f"{m['cktV52']:.5f}(G{e['mem']['g']}M{e['mem']['m']}/{e['mem']['guard']},lp{m['pinky']*100:.2f}%,rp{m['rightPinky']*100:.2f}%,sfb{m['sameFingerOther']*100:.2f}%)"
        return " | ".join(f"{t}={f(t)}" for t in ("m17_bp", "m17_ergoAll4", "m17_lowSfb", "m18_bp", "m19_bp", "m20_bp", "m20_ergoAll4"))


def build_fk(space: Toned2121Space, moves: list[tuple[str, str]], zhk: str, chk: str, shk: str, aeo: str) -> list[str]:
    fk = list(space.baseline_first)
    for nm, kch in moves:
        fk[space.atom_idx[nm]] = kch
    fk[space.atom_idx["zh"]] = zhk
    fk[space.atom_idx["ch"]] = chk
    fk[space.atom_idx["sh"]] = shk
    for n in ("A", "E", "O"):
        fk[space.atom_idx["zero-" + n]] = aeo
    return fk


def main():
    parser = argparse.ArgumentParser(description="Round 2 laser search with true top-8 exact low-RP D<=2 onsets")
    parser.add_argument("--minutes", type=float, default=30.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/m17-bothpinky-round2.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    budget_sec = args.minutes * 60.0
    t0 = time.perf_counter()

    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202612017)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        frontier = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))
        fmap = {r["id"]: r["state"] for r in frontier["frontier"]}
        bmap = {r["id"]: r["state"] for r in frontier["bothPinkyLowSuperiors"]["layouts"]}
        udmmap = {r["id"]: r["state"] for r in frontier["ultraLowDMLowRightPinkyFrontier"]["layouts"]}
        lrpmap = {r["id"]: r["state"] for r in frontier["lowMLowRightPinkyFrontier"]["layouts"]}
        sibmap = {r["id"]: r["state"] for r in frontier["vsplit5LowMemorySiblings"]["siblings"]}

        r1_path = ROOT / "research/.cache/samecol-2121/m17-bothpinky-deep.json"
        r1 = json.loads(r1_path.read_text(encoding="utf8")) if r1_path.exists() else None

        # TRUE exact-verified Top-8 low-RP D<=2 onsets (from 4,064 exact evals!)
        bp_onsets = [
            ("kCpS_KPE_R", build_fk(space, [("k", "C"), ("p", "S")], "K", "P", "E", "R")),
            ("kSpC_KPE_R", build_fk(space, [("k", "S"), ("p", "C")], "K", "P", "E", "R")),
            ("kRpS_KPE_C", build_fk(space, [("k", "R"), ("p", "S")], "K", "P", "E", "C")),
            ("kCpN_KPE_R", build_fk(space, [("k", "C"), ("p", "N")], "K", "P", "E", "R")),
            ("kNpS_KPE_R", build_fk(space, [("k", "N"), ("p", "S")], "K", "P", "E", "R")),
            ("kCpR_KPE_S", build_fk(space, [("k", "C"), ("p", "R")], "K", "P", "E", "S")),
        ]
        strict_lp_onsets = [
            ("kPsC_KSE_R", build_fk(space, [("k", "P"), ("s", "C")], "K", "S", "E", "R")),
            ("kPcS_KCE_R", build_fk(space, [("k", "P"), ("c", "S")], "K", "C", "E", "R")),
            ("kPsC_ESK_R", build_fk(space, [("k", "P"), ("s", "C")], "E", "S", "K", "R")),
            ("kPxS_KXE_R", build_fk(space, [("k", "P"), ("x", "S")], "K", "X", "E", "R")),
        ]
        all_onsets = bp_onsets + strict_lp_onsets

        # Rich pool of ALL top G=9 and G=10 partitions ever discovered across ALL families!
        elite_partitions_g9 = [
            ("champ_m17", bmap["wsx4_m17_bothPinky_9159"]["partition"]),
            ("v5_m18_436b", lrpmap["vsplit5_chP_m18_bothPinky"]["partition"]),
            ("v5_g9_pure", sibmap["vsplit5_g9_pure_dbl"]["partition"]),
            ("v5_g9_lp", sibmap["vsplit5_g9_lp"]["partition"]),
            ("v5_g9_m17", sibmap["vsplit5_g9_m17"]["partition"]),
            ("v5_g9_sfb", sibmap["vsplit5_g9_sfb"]["partition"]),
            ("v5_m17_rp636", udmmap["vsplit5_m17_rp636"]["partition"]),
        ]
        if r1 and r1["families"]["wsx4"]["m17_lowSfb"]:
            elite_partitions_g9.append(("wsx4_r1_lowSfb", r1["families"]["wsx4"]["m17_lowSfb"]["state"]["partition"]))

        elite_partitions_g10 = [
            ("wsx4_m20_bp", bmap["wsx4_m20_bothPinky_9152"]["partition"]),
            ("wsx4_pure_lp", fmap["wsx4_pure_lp_4col"]["partition"]),
            ("c4_m21_bp", bmap["center4_m21_bothPinky_9145"]["partition"]),
            ("c4_m20_e4", bmap["center4_m20_ergoAll4_9181"]["partition"]),
            ("v5_zhP_m20", lrpmap["vsplit5_zhP_m20_rp637"]["partition"]),
            ("v5_chP_m20", lrpmap["vsplit5_chP_m20_rp439"]["partition"]),
        ]

        all_results = {}
        total_evals = 0

        for fam, f_share in (("wsx4", 0.74), ("vsplit5", 0.26)):
            f_sec = budget_sec * f_share
            f_end = time.perf_counter() + f_sec
            board = R2Board(space, limits, fam)
            log(f"=== ROUND 2 FAMILY [{fam}] budget={f_sec/60:.1f} min ===")

            # 1. Cross-pollinate ALL elite G=9 partitions x Top onsets + 28 fresh random G=9 r4/r5 partitions on kCpS!
            base_gk_wsx = bmap["wsx4_m17_bothPinky_9159"]["groupKeys"] if fam == "wsx4" else lrpmap["vsplit5_chP_m18_bothPinky"]["groupKeys"]
            base_gk_g10 = bmap["wsx4_m20_bothPinky_9152"]["groupKeys"] if fam == "wsx4" else lrpmap["vsplit5_chP_m20_rp439"]["groupKeys"]

            # Seed known champions directly
            for st_s, lbl in (
                (bmap["wsx4_m17_bothPinky_9159"], "seed_champ"),
                (bmap["wsx4_m20_bothPinky_9152"], "seed_m20"),
                (lrpmap["vsplit5_chP_m18_bothPinky"], "seed_v5m18"),
            ):
                if reorder_columns_first(st_s, fam) is not None:
                    m0 = cpu.eval_states(space, [st_s])[0]
                    total_evals += 1
                    board.record(st_s, valid_samecol_state(space, st_s, fam), m0, lbl)

            sweep_hits_r4 = []
            sweep_hits_r5 = []
            sweep_hits_e4 = []
            # 1a. Elite G=9 partitions x Top 3 bp_onsets + Top 2 strict_lp_onsets!
            for pname, part in elite_partitions_g9:
                r_cnt = sum(part.count(g) > 1 for g in range(9))
                for olbl, ofk in bp_onsets[:3] + strict_lp_onsets[:2]:
                    for gk_try in (base_gk_wsx, random_valid_group_keys(fam, 9, rng)):
                        st = {"firstKeys": list(ofk), "groupKeys": copy.deepcopy(gk_try), "partition": list(part)}
                        mm = valid_samecol_state(space, st, fam)
                        if not ok_mem(mm, 20, 24, 2):
                            continue
                        mode = "ergoAll4" if olbl.startswith("kP") else "bp"
                        gh, gev = gpu_relabel_deep(gpu, cpu, space, st, fam, limits, board, mm["m"], mm["guard"], mode, tag=f"ep_{pname}_{olbl}", topk=96)
                        total_evals += gev
                        if gh is not None:
                            if mode == "ergoAll4":
                                sweep_hits_e4.append((obj_track(gh[2], limits, "ergoAll4"), f"{pname}_{olbl}", gh[0], gh[1]))
                            elif r_cnt <= 4:
                                sweep_hits_r4.append((obj_track(gh[2], limits, "bp"), f"{pname}_{olbl}", gh[0], gh[1]))
                            else:
                                sweep_hits_r5.append((obj_track(gh[2], limits, "bp"), f"{pname}_{olbl}", gh[0], gh[1]))

            # 1b. Elite G=10 partitions x kCpS + kPsC!
            for pname, part in elite_partitions_g10:
                for olbl, ofk in (bp_onsets[0], bp_onsets[1], strict_lp_onsets[0]):
                    st = {"firstKeys": list(ofk), "groupKeys": copy.deepcopy(base_gk_g10), "partition": list(part)}
                    mm = valid_samecol_state(space, st, fam)
                    if not ok_mem(mm, 20, 24, 2):
                        continue
                    mode = "ergoAll4" if olbl.startswith("kP") else "bp"
                    _, gev = gpu_relabel_deep(gpu, cpu, space, st, fam, limits, board, 20, 24, mode, tag=f"g10_{pname}_{olbl}", topk=96)
                    total_evals += gev

            # 1c. Fresh random G=9 r4 (M=17) & r5 (M=18) partitions DIRECTLY on kCpS_KPE_R!
            n_r4 = 24 if fam == "wsx4" else 10
            for fi in range(n_r4):
                olbl, ofk = bp_onsets[0 if fi < n_r4 * 0.7 else (fi % 3)]
                st = {"firstKeys": list(ofk), "groupKeys": random_valid_group_keys(fam, 9, rng), "partition": random_partition(9, 4, rng, exact_rules=4)}
                gh, gev = gpu_relabel_deep(gpu, cpu, space, st, fam, limits, board, 17, 22, "bp", tag=f"fr4_{fi}", topk=80)
                total_evals += gev
                if gh is not None:
                    sweep_hits_r4.append((obj_track(gh[2], limits, "bp"), f"fr4_{fi}", gh[0], gh[1]))

            n_r5 = 16 if fam == "wsx4" else 8
            for fi in range(n_r5):
                olbl, ofk = bp_onsets[0 if fi < n_r5 * 0.7 else (fi % 3)]
                part5 = split_partition_to_rules5(bmap["wsx4_m17_bothPinky_9159"]["partition"], 9, rng) if fi < 6 else random_partition(9, 5, rng, exact_rules=5)
                if part5 is None:
                    continue
                st = {"firstKeys": list(ofk), "groupKeys": random_valid_group_keys(fam, 9, rng), "partition": part5}
                gh, gev = gpu_relabel_deep(gpu, cpu, space, st, fam, limits, board, 18, 22, "bp", tag=f"fr5_{fi}", topk=80)
                total_evals += gev
                if gh is not None:
                    sweep_hits_r5.append((obj_track(gh[2], limits, "bp"), f"fr5_{fi}", gh[0], gh[1]))

            # Immediate fast descent on top 4 hits of each bucket (r4, r5, ergoAll4)!
            for hlist, mm_m, mode, cap in (
                (sweep_hits_r4, 17, "bp", 4),
                (sweep_hits_r5, 18, "bp", 4),
                (sweep_hits_e4, 17, "ergoAll4", 3),
            ):
                hlist.sort(key=lambda x: x[0])
                for _, nm, st_h, mm_h in hlist[:cap]:
                    if time.perf_counter() >= f_end - 40:
                        break
                    _, _, _, nev = descent_deep(
                        space, gpu, cpu, st_h, fam, limits, board, mm_m, 22, mode,
                        max_rounds=5, include_coupled_noncol=True, deadline=min(f_end, time.perf_counter() + 28), tag=f"hd_{nm}"
                    )
                    total_evals += nev
            log(f"  [{fam}] Cross-Basin Sweep done (evals={total_evals}) | {board.summary()}")

            # 2. Dedicated laser optimization per track!
            rem_sec = max(15.0, f_end - time.perf_counter())
            plan = [
                ("m17_bp", 17, 22, "bp", 0.34, bp_onsets[:4]),
                ("m18_r5_only", 18, 22, "bp", 0.24, bp_onsets[:4]),
                ("m17_ergoAll4", 17, 22, "ergoAll4", 0.16, strict_lp_onsets[:3]),
                ("m17_lowSfb", 17, 22, "lowSfb", 0.10, bp_onsets[:3]),
                ("m20_bp", 20, 24, "bp", 0.10, bp_onsets[:3]),
                ("m20_ergoAll4", 20, 24, "ergoAll4", 0.06, strict_lp_onsets[:3]),
            ]
            for tr_key, max_m, max_guard, mode, share, use_onsets in plan:
                dl = min(f_end, time.perf_counter() + rem_sec * share)
                rd = 0
                while time.perf_counter() < dl:
                    ent = board.best[tr_key] or (board.best["m18_bp"] if max_m >= 18 else board.best["m17_bp"])
                    if ent is None:
                        break
                    if rd == 0:
                        sd, md, metd, nev = descent_deep(
                            space, gpu, cpu, ent["state"], fam, limits, board, max_m, max_guard, mode,
                            max_rounds=7, include_coupled_noncol=True, include_retro_pairs=True, deadline=dl, tag=f"{tr_key}_d0"
                        )
                        total_evals += nev
                        if time.perf_counter() < dl - 10:
                            _, _, _, nev2 = surgical_2_3_deep(
                                space, gpu, cpu, sd, fam, limits, board, max_m, max_guard, mode, deadline=dl, tag=f"{tr_key}_s0"
                            )
                            total_evals += nev2
                    elif rd % 2 == 1:
                        src_state = ent["state"]
                        if board.archive and rng.random() < 0.40:
                            arch_cands = [e for e in board.archive if e["mem"]["m"] <= max_m and e["mem"]["guard"] <= max_guard]
                            if arch_cands:
                                src_state = rng.choice(arch_cands)["state"]
                        sl, ml, metl, nev = lns_ruin_recreate(
                            space, gpu, cpu, src_state, fam, limits, board, use_onsets, rng, dl, max_m, max_guard, mode, tag=f"{tr_key}_lns{rd}"
                        )
                        total_evals += nev
                        if sl is not None and ml and ok_mem(ml, max_m, max_guard, 2) and time.perf_counter() < dl - 12:
                            cur_b = board.best[tr_key]
                            if cur_b is None or metl["cktV52"] <= cur_b["metrics"]["cktV52"] + 0.006:
                                _, _, _, nev2 = surgical_2_3_deep(
                                    space, gpu, cpu, sl, fam, limits, board, max_m, max_guard, mode, deadline=dl, tag=f"{tr_key}_ls{rd}"
                                )
                                total_evals += nev2
                    else:
                        sp, mp, metp, nev = sa_deep(
                            space, gpu, cpu, ent["state"], fam, limits, board, rng, dl, max_m, max_guard, mode, steps=2200, tag=f"{tr_key}_sa{rd}"
                        )
                        total_evals += nev
                        if mp and ok_mem(mp, max_m, max_guard, 2) and time.perf_counter() < dl - 12:
                            _, _, _, nev2 = surgical_2_3_deep(
                                space, gpu, cpu, sp, fam, limits, board, max_m, max_guard, mode, deadline=dl, tag=f"{tr_key}_ss{rd}"
                            )
                            total_evals += nev2
                    rd += 1
                log(f"  [{fam} {tr_key}] done (rd={rd}, evals={total_evals}) | {board.summary()}")

            # Final GPU Top-512 exact polish & Numba verification
            for tr in TRACKS_R2:
                ent = board.best[tr]
                if not ent:
                    continue
                mm = ent["mem"]
                mode = "ergoAll4" if "ergoAll4" in tr else ("lowSfb" if tr == "m17_lowSfb" else "bp")
                _, gev = gpu_relabel_deep(
                    gpu, cpu, space, ent["state"], fam, limits, board, mm["m"], mm["guard"], mode, tag=f"f512_{tr}", topk=512
                )
                total_evals += gev
            for tr in TRACKS_R2:
                ent = board.best[tr]
                if not ent:
                    continue
                exact = ev.evaluate(space, ent["state"])
                diff = abs(exact["cktV52"] - ent["metrics"]["cktV52"])
                assert diff < 1e-11, f"Numba diff {diff} on {fam}:{tr}"
                ent["metrics"] = {k: v for k, v in exact.items() if k != "tracks"}
                ent["tracks"] = exact["tracks"]
            all_results[fam] = board.best

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-m17-bothpinky-round2-v1",
                    "elapsedSeconds": time.perf_counter() - t0,
                    "totalEvals": total_evals,
                    "baseline": {"id": "CR-REF-7e650f7a4c", "state": base_state, "metrics": {k: v for k, v in base_m.items() if k != "tracks"}},
                    "families": all_results,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf8",
        )
        log(f"ROUND 2 LASER SEARCH COMPLETE & EXACTLY VERIFIED BY NUMBA (evals={total_evals})!")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
