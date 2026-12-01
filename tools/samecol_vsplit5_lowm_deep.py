"""Dedicated 5-Col `vsplit5` (WSZ EDX RFC TGB YHN) Low-M (M <= 16, M <= 15) Deep Explorer.

Tests EVERY mathematical low-M path on 5-col `vsplit5` — especially the previously untested
G=8 channel (M=16/20, M=15/20 at D=2; M=16/19, M=15/19 at D=1) where Home row has ZERO merges
({J, K, L} exclusive!) and rules<=6/7 gives rich partition freedom!

Compares head-to-head against all 4-col M<=16 champions:
  - wsz4_m16_bothPinky_9183 (9.1825, G=9, M=16/22, D=2, lp=9.035%, rp=4.756%)
  - wsx4_d1_m16_bp_9198     (9.1981, G=9, M=16/21, D=1, lp=9.053%, rp=5.222%)
  - wsx4_g8_m16_20_9203     (9.2034, G=8, M=16/20, D=2, lp=9.049%, rp=4.711%)
  - wsx4_g8_m15_20_9208     (9.2077, G=8, M=15/20, D=2, lp=9.049%, rp=4.954%)
  - wsz4_m16_ergoAll4_9229  (9.2292, G=9, M=16/22, D=2, strict all-4 <= liandao)
"""
from __future__ import annotations

import argparse
import copy
import itertools
import json
from pathlib import Path
import random
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2121_common import (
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
    log,
    random_partition,
    random_valid_group_keys,
)
from samecol_m17_bothpinky_round2 import build_fk
from samecol_m16_d2_deep import (
    descent_m16,
    gpu_relabel_m16,
    lns_m16,
    obj_m16,
    ok_m16,
    sa_m16,
    surgical_2_3_m16,
)

TRACKS_V5 = (
    "m16_bp",
    "m16_g8_bp",
    "m15_bp",
    "m16_d1_bp",
    "m16_ergoAll4",
    "m16_rp65",
    "m16_pure",
    "m15_pure",
)


class V5LowMBoard:
    def __init__(self, space: Toned2121Space, limits: dict):
        self.space = space
        self.limits = limits
        self.fam = "vsplit5"
        self.best: dict[str, dict | None] = {t: None for t in TRACKS_V5}
        self.archive_bp: list[dict] = []
        self.archive_g8: list[dict] = []
        self.archive_pure: list[dict] = []

    def _add_arch(self, arch: list[dict], ent: dict, cap: int = 16) -> None:
        sig = (tuple(ent["state"]["partition"]), tuple(ent["state"]["firstKeys"]))
        for i, old in enumerate(arch):
            if old["key"] == ent["key"]:
                return
            if (tuple(old["state"]["partition"]), tuple(old["state"]["firstKeys"])) == sig:
                if ent["metrics"]["cktV52"] < old["metrics"]["cktV52"] - 1e-12:
                    arch[i] = copy.deepcopy(ent)
                return
        arch.append(copy.deepcopy(ent))
        arch.sort(key=lambda e: e["metrics"]["cktV52"])
        if len(arch) > cap:
            del arch[cap:]

    def record(self, state: dict, mem: dict | None, met: dict, tag: str) -> None:
        if not ok_m16(mem, 16, 22, 2):
            return
        reord = reorder_columns_first(state, self.fam)
        if reord is None:
            return
        mm = valid_samecol_state(self.space, reord, self.fam)
        if not ok_m16(mm, 16, 22, 2):
            return
        fm = dict(mm)
        fm.update(met)
        ent = {"key": self.space.state_key(reord), "tag": tag, "mem": mm, "metrics": fm, "state": copy.deepcopy(reord)}

        def upd(tr: str) -> None:
            cur = self.best[tr]
            if cur is None or fm["cktV52"] < cur["metrics"]["cktV52"] - 1e-12:
                self.best[tr] = copy.deepcopy(ent)

        upd("m16_pure")
        self._add_arch(self.archive_pure, ent)
        if mm["m"] <= 15:
            upd("m15_pure")
        if fm["rightPinky"] <= 0.0650 + 1e-12:
            upd("m16_rp65")
        if fm["rightPinky"] <= self.limits["rightPinky"] + 1e-12:
            if is_ergo_strict(fm, self.limits):
                upd("m16_ergoAll4")
            if fm["pinky"] <= 0.0908 + 1e-12:
                upd("m16_bp")
                self._add_arch(self.archive_bp, ent)
                if mm["g"] == 8 and mm["guard"] <= 20:
                    upd("m16_g8_bp")
                    self._add_arch(self.archive_g8, ent)
                if mm["m"] <= 15:
                    upd("m15_bp")
                if mm["d"] <= 1 and mm["guard"] <= 21:
                    upd("m16_d1_bp")

    def summary(self) -> str:
        def f(tr: str) -> str:
            e = self.best[tr]
            if not e:
                return "None"
            m = e["metrics"]
            return (
                f"{m['cktV52']:.5f}(G{e['mem']['g']}M{e['mem']['m']}/{e['mem']['guard']}D{e['mem']['d']},"
                f"lp{m['pinky']*100:.2f}%,rp{m['rightPinky']*100:.2f}%,sfb{m['sameFingerOther']*100:.2f}%)"
            )
        return " | ".join(f"{t}={f(t)}" for t in TRACKS_V5)


def merge_g9_to_g8(part9: list[int], max_rules: int = 6) -> list[list[int]]:
    """Generate all valid G=9 -> G=8 pairwise group merges with rules <= max_rules."""
    out = []
    seen = set()
    for g1, g2 in itertools.combinations(range(9), 2):
        # merge g2 into g1 and reindex 0..7
        mp = {}
        nxt = 0
        for g in range(9):
            if g == g2:
                continue
            mp[g] = nxt
            nxt += 1
        mp[g2] = mp[g1]
        sp = [mp[x] for x in part9]
        if sum(sp.count(g) > 1 for g in range(8)) <= max_rules:
            t = tuple(sp)
            if t not in seen:
                seen.add(t)
                out.append(sp)
    return out


def main():
    parser = argparse.ArgumentParser(description="5-col vsplit5 low-M (M<=16, M<=15, G=8 & G=9) deep explorer")
    parser.add_argument("--minutes", type=float, default=20.0)
    parser.add_argument("--out", type=str, default=str(ROOT / "research/.cache/samecol-2121/vsplit5-lowm-deep.json"))
    args = parser.parse_args()

    set_below_normal_priority()
    budget_sec = args.minutes * 60.0
    t0 = time.perf_counter()
    f_end = t0 + budget_sec

    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    rng = random.Random(202612019)

    try:
        base_state = load_7e_baseline()
        base_m = ev.evaluate(space, base_state)
        limits = {k: base_m[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        frontier = json.loads((ROOT / "research/notes/2026-12-01-samecol-2121-frontier.json").read_text(encoding="utf8"))
        sibmap = {r["id"]: r["state"] for r in frontier["vsplit5LowMemorySiblings"]["siblings"]}
        lrpmap = {r["id"]: r["state"] for r in frontier["lowMLowRightPinkyFrontier"]["layouts"]}
        tmap = {r["id"]: r["state"] for r in frontier["m16DeepMemoryTrench"]["layouts"]}

        bp_onsets = [
            ("kCpS_KPE_R", build_fk(space, [("k", "C"), ("p", "S")], "K", "P", "E", "R")),
            ("kSpC_KPE_R", build_fk(space, [("k", "S"), ("p", "C")], "K", "P", "E", "R")),
            ("kRpS_KPE_C", build_fk(space, [("k", "R"), ("p", "S")], "K", "P", "E", "C")),
            ("kRpS_KPE_N", build_fk(space, [("k", "R"), ("p", "S")], "K", "P", "E", "N")),
        ]
        d1_onsets = [
            ("d1_kS_KPE_R", build_fk(space, [("k", "S")], "K", "P", "E", "R")),
            ("d1_kS_KPE_C", build_fk(space, [("k", "S")], "K", "P", "E", "C")),
            ("d1_kC_KPE_R", build_fk(space, [("k", "C")], "K", "P", "E", "R")),
        ]
        strict_onsets = [
            ("kPsC_KSE_R", build_fk(space, [("k", "P"), ("s", "C")], "K", "S", "E", "R")),
            ("kPcS_KCE_R", build_fk(space, [("k", "P"), ("c", "S")], "K", "C", "E", "R")),
        ]
        rp65_onsets = [
            ("kRpS_PEK_C", build_fk(space, [("k", "R"), ("p", "S")], "P", "E", "K", "C")),
            ("kCpS_PEK_R", build_fk(space, [("k", "C"), ("p", "S")], "P", "E", "K", "R")),
            ("d1_pS_PKE_R", build_fk(space, [("p", "S")], "P", "K", "E", "R")),
        ]
        pure_onsets = [
            ("kRpS_KEP_C", build_fk(space, [("k", "R"), ("p", "S")], "K", "E", "P", "C")),
            ("kCpS_KEP_R", build_fk(space, [("k", "C"), ("p", "S")], "K", "E", "P", "R")),
            ("kRpS_PEK_C", build_fk(space, [("k", "R"), ("p", "S")], "P", "E", "K", "C")),
        ]

        fam = "vsplit5"
        board = V5LowMBoard(space, limits)
        total_evals = 0
        log(f"=== 5-COL VSPLIT5 LOW-M (G=8 & G=9) DEEP EXPLORER budget={args.minutes:.1f} min ===")

        # 1. Build rich G=8 partition pool:
        #    (a) Port 4-col G=8 winners (M=16/20 & M=15/20)
        #    (b) All pairwise merges from vsplit5_g9_pure_dbl, vsplit5_g9_lp, vsplit5_chP_m18_bothPinky
        #    (c) Fresh random G=8 (rules=5, 6, 7) partitions
        g8_parts: list[tuple[str, list[int]]] = [
            ("port_wsx4_16", tmap["wsx4_g8_m16_20_9203"]["partition"]),
            ("port_wsx4_15", tmap["wsx4_g8_m15_20_9208"]["partition"]),
        ]
        for s_lbl, s_part in (
            ("v5pure", sibmap["vsplit5_g9_pure_dbl"]["partition"]),
            ("v5lp", sibmap["vsplit5_g9_lp"]["partition"]),
            ("v5chp", lrpmap["vsplit5_chP_m18_bothPinky"]["partition"]),
        ):
            merges = merge_g9_to_g8(s_part, max_rules=6)
            rng.shuffle(merges)
            for mi, mp in enumerate(merges[:12]):
                g8_parts.append((f"{s_lbl}_m{mi}", mp))
        for fi in range(20):
            r_ex = 6 if fi < 12 else 5
            g8_parts.append((f"fr8r{r_ex}_{fi}", random_partition(8, r_ex, rng, exact_rules=r_ex)))

        # Sweep G=8 across all onset families!
        hits_bp, hits_d1, hits_e4, hits_rp65, hits_pure = [], [], [], [], []
        for pname, part in g8_parts:
            r_cnt = sum(part.count(g) > 1 for g in range(8))
            gk8 = random_valid_group_keys(fam, 8, rng)
            # Both-pinky D=2
            for olbl, ofk in bp_onsets[: (3 if pname.startswith("port_") else 1)]:
                st = {"firstKeys": list(ofk), "groupKeys": copy.deepcopy(gk8), "partition": list(part)}
                gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 20, 2, 8, "bp", tag=f"bp_{pname}_{olbl}", topk=80)
                total_evals += gev
                if gh:
                    hits_bp.append((obj_m16(gh[2], limits, "bp"), f"{pname}_{olbl}", gh[0]))
            # D=1 (allows up to rules=7 -> M=16/19!)
            if pname.startswith("port_") or pname.startswith("v5lp_m") or pname.startswith("v5chp_m"):
                st = {"firstKeys": list(d1_onsets[0][1]), "groupKeys": copy.deepcopy(gk8), "partition": list(part)}
                gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 19, 1, 8, "d1", tag=f"d1_{pname}", topk=64)
                total_evals += gev
                if gh:
                    hits_d1.append((obj_m16(gh[2], limits, "d1"), pname, gh[0]))
            # Strict ergoAll4
            if pname.startswith("port_") or pname.startswith("v5lp_m0") or pname.startswith("v5chp_m0") or pname.startswith("fr8r5_12"):
                st = {"firstKeys": list(strict_onsets[0][1]), "groupKeys": copy.deepcopy(gk8), "partition": list(part)}
                gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 20, 2, 8, "ergoAll4", tag=f"e4_{pname}", topk=64)
                total_evals += gev
                if gh:
                    hits_e4.append((obj_m16(gh[2], limits, "ergoAll4"), pname, gh[0]))
            # rp65 (zh->P) & pure (sh->P)
            if pname.startswith("port_") or pname.startswith("v5pure_m") or (r_cnt <= 5 and pname.startswith("fr8r5_")):
                for m_lbl, ofk, m_mode, h_arr in (
                    ("rp65", rp65_onsets[0][1], "rp65", hits_rp65),
                    ("pure", pure_onsets[0][1], "pure", hits_pure),
                ):
                    st = {"firstKeys": list(ofk), "groupKeys": copy.deepcopy(gk8), "partition": list(part)}
                    gh, gev = gpu_relabel_m16(gpu, cpu, space, st, fam, limits, board, 16, 20, 2, 8, m_mode, tag=f"{m_lbl}_{pname}", topk=80)
                    total_evals += gev
                    if gh:
                        h_arr.append((obj_m16(gh[2], limits, m_mode), pname, gh[0]))

        # Fast descent on top sweep hits for each channel
        for hlist, mm_m, mm_g, mm_d, req_g, m_mode, cap in (
            (hits_bp, 16, 20, 2, 8, "bp", 4),
            (hits_pure, 16, 20, 2, 8, "pure", 4),
            (hits_rp65, 16, 20, 2, 8, "rp65", 3),
            (hits_d1, 16, 19, 1, 8, "d1", 2),
            (hits_e4, 16, 20, 2, 8, "ergoAll4", 2),
        ):
            hlist.sort(key=lambda x: x[0])
            for _, nm, st_h in hlist[:cap]:
                if time.perf_counter() >= f_end - 60:
                    break
                _, _, _, nev = descent_m16(
                    space, gpu, cpu, st_h, fam, limits, board, mm_m, mm_g, mm_d, req_g, m_mode,
                    max_rounds=5, deadline=min(f_end, time.perf_counter() + 20), tag=f"hd_{nm}"
                )
                total_evals += nev
        log(f"  [vsplit5 G=8 Sweep+Init] done (evals={total_evals}) | {board.summary()}")

        # 2. Dedicated deep optimization across all 8 tracks!
        rem_sec = max(20.0, f_end - time.perf_counter())
        plan = [
            ("m16_g8_bp", 16, 20, 2, 8, "bp", 0.22, bp_onsets),
            ("m15_bp", 15, 20, 2, 8, "m15", 0.14, bp_onsets),
            ("m16_d1_bp", 16, 19, 1, 8, "d1", 0.12, d1_onsets),
            ("m16_ergoAll4", 16, 20, 2, 8, "ergoAll4", 0.10, strict_onsets),
            ("m16_rp65", 16, 20, 2, 8, "rp65", 0.14, rp65_onsets),
            ("m16_pure", 16, 20, 2, 8, "pure", 0.16, pure_onsets),
            ("m15_pure", 15, 20, 2, 8, "pure", 0.12, pure_onsets),
        ]
        for tr_key, max_m, max_guard, max_d, req_g, mode, share, use_onsets in plan:
            dl = min(f_end, time.perf_counter() + rem_sec * share)
            rd = 0
            while time.perf_counter() < dl:
                ent = board.best[tr_key]
                if ent is None and tr_key in ("m15_bp", "m15_pure"):
                    st0 = {
                        "firstKeys": list(use_onsets[0][1]),
                        "groupKeys": random_valid_group_keys(fam, 8, rng),
                        "partition": random_partition(8, 5, rng, exact_rules=5),
                    }
                    _, gev = gpu_relabel_m16(gpu, cpu, space, st0, fam, limits, board, 15, 20, 2, 8, mode, tag=f"{tr_key}_init", topk=96)
                    total_evals += gev
                    ent = board.best[tr_key]
                if ent is None:
                    break
                if rd == 0:
                    sd, md, metd, nev = descent_m16(
                        space, gpu, cpu, ent["state"], fam, limits, board, max_m, max_guard, max_d, req_g, mode,
                        max_rounds=6, include_retro_pairs=True, deadline=dl, tag=f"{tr_key}_d0"
                    )
                    total_evals += nev
                    if time.perf_counter() < dl - 10:
                        _, _, _, nev2 = surgical_2_3_m16(
                            space, gpu, cpu, sd, fam, limits, board, max_m, max_guard, max_d, req_g, mode, deadline=dl, tag=f"{tr_key}_s0"
                        )
                        total_evals += nev2
                elif rd % 2 == 1:
                    src_state = ent["state"]
                    arch = board.archive_pure if mode == "pure" else board.archive_g8
                    if arch and rng.random() < 0.35:
                        cands_a = [e for e in arch if ok_m16(e["mem"], max_m, max_guard, max_d, req_g)]
                        if cands_a:
                            src_state = rng.choice(cands_a)["state"]
                    sl, ml, metl, nev = lns_m16(
                        space, gpu, cpu, src_state, fam, limits, board, use_onsets, rng, dl, max_m, max_guard, max_d, req_g, mode, tag=f"{tr_key}_lns{rd}"
                    )
                    total_evals += nev
                    if sl is not None and ml and ok_m16(ml, max_m, max_guard, max_d, req_g) and time.perf_counter() < dl - 10:
                        cur_b = board.best[tr_key]
                        if cur_b is None or metl["cktV52"] <= cur_b["metrics"]["cktV52"] + 0.008:
                            _, _, _, nev2 = surgical_2_3_m16(
                                space, gpu, cpu, sl, fam, limits, board, max_m, max_guard, max_d, req_g, mode, deadline=dl, tag=f"{tr_key}_ls{rd}"
                            )
                            total_evals += nev2
                else:
                    sp, mp, metp, nev = sa_m16(
                        space, gpu, cpu, ent["state"], fam, limits, board, rng, dl, max_m, max_guard, max_d, req_g, mode, steps=2000, tag=f"{tr_key}_sa{rd}"
                    )
                    total_evals += nev
                    if mp and ok_m16(mp, max_m, max_guard, max_d, req_g) and time.perf_counter() < dl - 10:
                        _, _, _, nev2 = surgical_2_3_m16(
                            space, gpu, cpu, sp, fam, limits, board, max_m, max_guard, max_d, req_g, mode, deadline=dl, tag=f"{tr_key}_ss{rd}"
                        )
                        total_evals += nev2
                rd += 1
            log(f"  [vsplit5 {tr_key}] done (rd={rd}, evals={total_evals}) | {board.summary()}")

        # Final GPU Top-512 exact polish & Numba verification
        for tr in TRACKS_V5:
            ent = board.best[tr]
            if not ent:
                continue
            mm = ent["mem"]
            mode = "pure" if "pure" in tr else ("rp65" if tr == "m16_rp65" else ("ergoAll4" if tr == "m16_ergoAll4" else ("d1" if tr == "m16_d1_bp" else ("m15" if tr == "m15_bp" else "bp"))))
            _, gev = gpu_relabel_m16(gpu, cpu, space, ent["state"], fam, limits, board, mm["m"], mm["guard"], mm["d"], mm["g"], mode, tag=f"f512_{tr}", topk=512)
            total_evals += gev
        for tr in TRACKS_V5:
            ent = board.best[tr]
            if not ent:
                continue
            exact = ev.evaluate(space, ent["state"])
            diff = abs(exact["cktV52"] - ent["metrics"]["cktV52"])
            assert diff < 1e-11, f"Numba diff {diff} on {tr}"
            ent["metrics"] = {k: v for k, v in exact.items() if k != "tracks"}
            ent["tracks"] = exact["tracks"]

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-vsplit5-lowm-v1",
                    "elapsedSeconds": time.perf_counter() - t0,
                    "totalEvals": total_evals,
                    "baseline": {"id": "CR-REF-7e650f7a4c", "state": base_state, "metrics": {k: v for k, v in base_m.items() if k != "tracks"}},
                    "families": {"vsplit5": board.best},
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf8",
        )
        log(f"5-COL VSPLIT5 LOW-M EXPLORATION COMPLETE & EXACTLY VERIFIED BY NUMBA (evals={total_evals})!")
    finally:
        cpu.close()
        gpu.close()


if __name__ == "__main__":
    main()
