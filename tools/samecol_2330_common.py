"""Shared 23x30 (21 + ;/ initials, 23 + ,. + AEUIO = 30 finals) toned same-column model,
exact M-T1 ledger, occupied-bucket calculator, multi-tier ergonomics, and parallel
CKT 6.1 v7 Rust worker pool.

Contract (aligned with production 冰雪鹮道 T2126-QAZ7-M15-RP34-ER):
  - Initial keys (23): BCDFGHJKLMNPQRSTVWXYZ;/
  - Final keys (30):   ABCDEFGHIJKLMNOPQRSTUVWXYZ;,./
      Upper (10, tones 2/3): QWERTYUIOP
      Home  (10, tone 4):    ASDFGHJKL;
      Lower (10, tones 1/5): ZXCVBNM,./
  - Auxiliary keys (5): shapeKeysByMeaning='AEUIO', toneKeysByTone='IEUAO' (42310)
    (aux keys can be finals, cannot be initials; , and . can be finals, cannot be initials)
  - 10 full 3-row columns: QAZ, WSX, EDC, RFV, TGB, YHN, UJM, IK,, OL., P;/
  - Word auxiliary policy: 21 / 12 / 42 (default)
  - CKT 6.1 v7 profile: 21x26-toned q, classic-shape/classic-tone mean=10, 5-track L4 power mean
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import itertools
import json
import queue
import subprocess
import threading
from pathlib import Path
from typing import Any

import numpy as np

BENCH = Path(__file__).resolve().parents[1]
SNOW = Path(r"G:\rime-snow-pinyin")
CACHE_2323 = BENCH / "research/.cache/samecol-2323-v7"
CACHE = BENCH / "research/.cache/samecol-2330-v7"
EXE_PATH = CACHE_2323 / "rust-target/release/ckt61-stream.exe"
ATOMIC_INPUT = CACHE / "atomic-input.json"
POLICY_INPUT = CACHE / "policy-input.json"
META_PATH = CACHE / "meta.json"
MOTOR_FROZEN = BENCH / "tools/ckt_v4_upstream_role_tables.json"
ERROR_FROZEN = SNOW / "output/ckt61-prediction-audit/rebuilt-errors/error-profile-all-roles.json"
MOTOR_V5 = CACHE_2323 / "motor_latest_v5.json"
ERROR_V5 = CACHE_2323 / "error_latest_v5.json"
DEFAULTS_PATH = SNOW / "scripts/data/ckt61-search-approximation.json"

INITIAL_KEYS_21 = "BCDFGHJKLMNPQRSTVWXYZ"
INITIAL_KEYS_23 = "BCDFGHJKLMNPQRSTVWXYZ;/"
TONE_REGIONS_2126 = ("QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM")
TONE_REGIONS_2330 = ("QWERTYUIOP", "ASDFGHJKL;", "ZXCVBNM,./")

# Full 3x10 keyboard columns (Upper=tones 2/3, Home=tone 4, Lower=tones 1/5)
COLUMNS_10: tuple[tuple[str, str, str], ...] = (
    ("Q", "A", "Z"),  # 0: Left Pinky
    ("W", "S", "X"),  # 1: Left Ring
    ("E", "D", "C"),  # 2: Left Middle
    ("R", "F", "V"),  # 3: Left Index
    ("T", "G", "B"),  # 4: Left Index
    ("Y", "H", "N"),  # 5: Right Index
    ("U", "J", "M"),  # 6: Right Index
    ("I", "K", ","),  # 7: Right Middle
    ("O", "L", "."),  # 8: Right Ring
    ("P", ";", "/"),  # 9: Right Pinky
)
COLUMNS_9_NOP: tuple[tuple[str, str, str], ...] = COLUMNS_10[:9]

ATOM_NAMES = [
    "b", "c", "ch", "d", "f", "g", "h", "j", "k", "l", "m", "n", "p", "q",
    "r", "s", "sh", "t", "x", "z", "zero-A", "zero-E", "zero-O", "zero-W", "zero-Y", "zh",
]
ATOM_IDX = {name: i for i, name in enumerate(ATOM_NAMES)}
ORDINARY_INDICES = [i for i, a in enumerate(ATOM_NAMES) if len(a) == 1]
NATURAL_FIRST_KEYS = [
    a.upper() if len(a) == 1 else (a[-1] if a in ("zero-W", "zero-Y") else None)
    for a in ATOM_NAMES
]

ROOTS_18 = [
    "a", "ai", "an", "ang", "ao", "e", "ei", "en", "eng", "er",
    "i", "n", "ng", "o", "ong", "ou", "u", "v",
]
ROOT_IDX = {r: i for i, r in enumerate(ROOTS_18)}

# Load the 1,407 canonical toned syllables (atom_idx, root_idx, tone_row) for fast bucket counts
_TONED_SYLLABLES_CACHE: list[tuple[int, int, int]] | None = None


def _get_toned_syllables() -> list[tuple[int, int, int]]:
    global _TONED_SYLLABLES_CACHE
    if _TONED_SYLLABLES_CACHE is None:
        onsets_src = json.loads((BENCH / "research/config/toned-2126-v52-onset-atoms.json").read_text(encoding="utf8"))
        inv_src = json.loads((BENCH / "research/config/ckt-v51-toned-2121-seeds.json").read_text(encoding="utf8"))
        tokens_src = json.loads((BENCH / "research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json").read_text(encoding="utf8"))
        decomp = {r["pinyin"]: r for r in inv_src["decomposition"]}
        tr_map = {"1": 2, "2": 0, "3": 0, "4": 1, "5": 2}
        out = []
        for p, a in zip(tokens_src["tokenKeys"], onsets_src["tokenAtoms"]):
            py = p[:-1]
            r = ROOT_IDX[decomp[py]["fullFinal"] if decomp[py]["rhymeBody"] == "_" else decomp[py]["rhymeBody"]]
            out.append((a, r, tr_map[p[-1]]))
        _TONED_SYLLABLES_CACHE = out
    return _TONED_SYLLABLES_CACHE


def occupied_buckets_1407(state: dict) -> int:
    """Exact number of distinct 2-key physical codes occupied by the 1,407 canonical toned syllables."""
    fk = state["firstKeys"]
    gk = state["groupKeys"]
    p = state["partition"]
    return len({(fk[a], gk[tr][p[r]]) for a, r, tr in _get_toned_syllables()})


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def build_d0_first_keys(zh: str, ch: str, sh: str, aeo: str) -> list[str]:
    """Build a strict D=0, wy=0, carriers=1 firstKeys array of length 26."""
    return build_first_keys(zh, ch, sh, aeo)


def build_first_keys(
    zh: str,
    ch: str,
    sh: str,
    aeo: str,
    overrides: dict[str, str] | None = None,
) -> list[str]:
    """Build a general firstKeys array of length 26 with optional atom overrides
    (e.g., {'k': ';'} for D=1, {'k': 'P', 's': 'C'} for D=2, {'zero-W': ';'} for wy=1).
    """
    fk = [k if k is not None else "R" for k in NATURAL_FIRST_KEYS]
    fk[ATOM_IDX["zh"]] = zh
    fk[ATOM_IDX["ch"]] = ch
    fk[ATOM_IDX["sh"]] = sh
    fk[ATOM_IDX["zero-A"]] = aeo
    fk[ATOM_IDX["zero-E"]] = aeo
    fk[ATOM_IDX["zero-O"]] = aeo
    if overrides:
        for atom, key in overrides.items():
            fk[ATOM_IDX[atom]] = key
    return fk


def describe_onsets(fk: list[str]) -> str:
    """Compact human-readable description of zh/ch/sh/AEO plus any D/wy displacements."""
    zh = fk[ATOM_IDX["zh"]]
    ch = fk[ATOM_IDX["ch"]]
    sh = fk[ATOM_IDX["sh"]]
    aeo_keys = sorted({fk[ATOM_IDX["zero-" + v]] for v in "AEO"})
    aeo = "/".join(aeo_keys)
    disps = []
    for i in ORDINARY_INDICES:
        if fk[i] != ATOM_NAMES[i].upper():
            disps.append(f"{ATOM_NAMES[i]}->{fk[i]}")
    if fk[ATOM_IDX["zero-W"]] != "W":
        disps.append(f"W->{fk[ATOM_IDX['zero-W']]}")
    if fk[ATOM_IDX["zero-Y"]] != "Y":
        disps.append(f"Y->{fk[ATOM_IDX['zero-Y']]}")
    base = f"zh={zh},ch={ch},sh={sh},AEO={aeo}"
    return f"{base} | {' '.join(disps)}" if disps else base


def columns_to_group_keys(cols: tuple[tuple[str, str, str], ...]) -> list[list[str]]:
    return [[c[r] for c in cols] for r in range(3)]


def canonicalize_state(state: dict) -> dict:
    """Remove empty groups, merge identical 3-row key triples, reindex 0..G-1."""
    p = list(state["partition"])
    gk = state["groupKeys"]
    sig_to_new: dict[tuple[str, str, str], int] = {}
    new_gk: list[list[str]] = [[], [], []]
    new_p = [0] * 18
    for root_i, old_g in enumerate(p):
        sig = (gk[0][old_g], gk[1][old_g], gk[2][old_g])
        if sig not in sig_to_new:
            sig_to_new[sig] = len(sig_to_new)
            for r in range(3):
                new_gk[r].append(sig[r])
        new_p[root_i] = sig_to_new[sig]
    return {
        "firstKeys": list(state["firstKeys"]),
        "groupKeys": new_gk,
        "partition": new_p,
    }


def state_hash(state: dict) -> str:
    p = state["partition"]
    gk = state["groupKeys"]
    expanded = {
        "firstKeys": state["firstKeys"],
        "rootFinals": [gk[r][p[i]] for r in range(3) for i in range(18)],
    }
    return hashlib.sha256(canonical_json(expanded).encode("utf8")).hexdigest()[:16]


def request_layout(state: dict) -> dict:
    p = state["partition"]
    gk = state["groupKeys"]
    return {
        "initial": "".join(state["firstKeys"]).lower(),
        "final": "abcdefghijklmnopqrstuvwxyz",
        "rootFinals": "".join(gk[r][p[i]] for r in range(3) for i in range(18)).lower(),
    }


def memory_2330(state: dict, allow_2126_only: bool = False) -> dict:
    """Exact M-T1 ledger for 23x30 (and 21x26 Huandao)."""
    fk = state["firstKeys"]
    gk = state["groupKeys"]
    p = state["partition"]
    allowed_init = set(INITIAL_KEYS_21 if allow_2126_only else INITIAL_KEYS_23)
    regions = TONE_REGIONS_2126 if allow_2126_only else TONE_REGIONS_2330

    if len(fk) != 26 or len(p) != 18 or len(gk) != 3:
        return {"valid": False}
    g = len(gk[0])
    if g < 1 or any(len(row) != g for row in gk) or set(p) != set(range(g)):
        return {"valid": False}
    triples = [(gk[0][i], gk[1][i], gk[2][i]) for i in range(g)]
    if len(set(triples)) != g:
        return {"valid": False}
    if not (set(fk) <= allowed_init):
        return {"valid": False}
    for r in range(3):
        if not (set(gk[r]) <= set(regions[r])):
            return {"valid": False}

    ordinary = sum(fk[i] != ATOM_NAMES[i].upper() for i in ORDINARY_INDICES)
    wy = int(fk[ATOM_IDX["zero-W"]] != "W") + int(fk[ATOM_IDX["zero-Y"]] != "Y")
    carriers = len({fk[ATOM_IDX["zero-" + v]] for v in "AEO"})
    merges = sum(g - len(set(row)) for row in gk)
    rules = sum(p.count(i) > 1 for i in range(g))
    links = 18 - g
    common = 3 + carriers + ordinary + wy + 1 + merges
    triple_set = set(triples)
    samecol_10 = sum(col in triple_set for col in COLUMNS_10)
    used_rows = [len(set(row)) for row in gk]
    buckets = occupied_buckets_1407(state)
    return {
        "valid": True,
        "g": g,
        "D": ordinary,
        "wy": wy,
        "carriers": carriers,
        "merges": merges,
        "rules": rules,
        "links": links,
        "lower": common + rules,
        "guard": common + links,
        "usedRows": used_rows,
        "samecol10": samecol_10,
        "usesPcol": ("P", ";", "/") in triple_set,
        "usesComma": "," in set(gk[2]),
        "usesDot": "." in set(gk[2]),
        "buckets": buckets,
        "capacityBuckets": 23 * sum(used_rows),
    }


def compute_multiplier_scores(
    tracks: list[dict],
    fee_components: list[list[float]],
    meta: dict,
    multipliers: tuple[int, ...] = (1, 2, 3, 5),
) -> dict[str, float]:
    """Compute exact CKT 6.1 v7 scores at uniform fee multipliers (1x, 2x, 3x, 5x)."""
    q = meta["q"]
    base_fees = meta["baseFees"]
    classic = meta["classicRaw"]

    def track_costs(tr_list, fc_list, mult: float) -> list[float]:
        out = []
        for tr, fc in zip(tr_list, fc_list):
            cog = sum(mult * bf * ev for bf, ev in zip(base_fees, fc))
            out.append((tr["motor"] + cog) / tr["mass"])
        return out

    scores = {}
    for m in multipliers:
        ca = track_costs(classic["classic-shape"]["tracks"], classic["classic-shape"]["feeComponents"], m)
        cb = track_costs(classic["classic-tone"]["tracks"], classic["classic-tone"]["feeComponents"], m)
        base = [(a + b) / 2.0 for a, b in zip(ca, cb)]

        def raw(row):
            return sum(q[i] * ((row[i] / base[i]) ** 4) for i in range(5)) ** 0.25

        cand = track_costs(tracks, fee_components, m)
        scores[str(m)] = 10.0 * raw(cand) / ((raw(ca) + raw(cb)) / 2.0)
    return scores


class RustWorker:
    """Single resident ckt61-stream.exe process."""

    def __init__(
        self,
        exe: Path = EXE_PATH,
        atomic_input: Path = ATOMIC_INPUT,
        motor_path: Path = MOTOR_FROZEN,
        error_path: Path = ERROR_FROZEN,
        defaults_path: Path = DEFAULTS_PATH,
    ):
        self.proc = subprocess.Popen(
            [str(exe), str(atomic_input), str(motor_path), str(error_path), str(defaults_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf8",
            bufsize=1,
        )
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read()
            raise RuntimeError(f"ckt61-stream failed to start: {err}")
        info = json.loads(line)
        if not info.get("ready"):
            raise RuntimeError(f"unexpected ready line: {line}")
        self.lock = threading.Lock()

    def request(self, payload: dict) -> dict:
        with self.lock:
            self.proc.stdin.write(json.dumps(payload, separators=(",", ":")) + "\n")
            self.proc.stdin.flush()
            line = self.proc.stdout.readline()
            if not line:
                err = self.proc.stderr.read()
                raise RuntimeError(f"ckt61-stream terminated unexpectedly: {err}")
            resp = json.loads(line)
            if "error" in resp:
                raise RuntimeError(f"ckt61-stream error: {resp['error']}")
            return resp

    def close(self):
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


class WorkerPool:
    """Thread-safe pool of resident ckt61-stream.exe processes."""

    def __init__(
        self,
        n_workers: int = 8,
        motor_path: Path = MOTOR_FROZEN,
        error_path: Path = ERROR_FROZEN,
        meta_path: Path = META_PATH,
        atomic_input: Path = ATOMIC_INPUT,
    ):
        self.meta = json.loads(Path(meta_path).read_text(encoding="utf8"))
        self.references = self.meta["references"]
        self.workers: list[RustWorker] = []
        self.q: queue.Queue[RustWorker] = queue.Queue()
        with concurrent.futures.ThreadPoolExecutor(max_workers=n_workers) as ex:
            futs = [
                ex.submit(RustWorker, EXE_PATH, atomic_input, motor_path, error_path, DEFAULTS_PATH)
                for _ in range(n_workers)
            ]
            for f in futs:
                w = f.result()
                self.workers.append(w)
                self.q.put(w)
        self.eval_count = 0
        self._count_lock = threading.Lock()

    def evaluate_state(self, state: dict, req_id: str = "eval", policy: dict | None = None) -> dict:
        w = self.q.get()
        try:
            req: dict[str, Any] = {
                "id": req_id,
                "layout": request_layout(state),
                "options": {"references": self.references},
            }
            if policy is not None:
                req["wordAuxiliaryPolicy"] = policy
            resp = w.request(req)
        finally:
            self.q.put(w)
        with self._count_lock:
            self.eval_count += 1
        scenarios = compute_multiplier_scores(resp["tracks"], resp["feeComponents"], self.meta)
        return {
            "score": resp["score"],
            "scenarios": scenarios,
            "ergonomics": resp["ergonomics"],
            "tracks": resp["tracks"],
            "feeComponents": resp["feeComponents"],
            "seconds": resp["seconds"],
        }

    def evaluate_batch(self, items: list[tuple[str, dict]]) -> list[dict]:
        if not items:
            return []
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(self.workers)) as ex:
            futs = [ex.submit(self.evaluate_state, st, cid) for cid, st in items]
            return [f.result() for f in futs]

    def close(self):
        for w in self.workers:
            w.close()


def format_layout_diagram(state: dict) -> str:
    """Pretty 3x10 keyboard diagram for 23x30 (Upper=2/3, Home=4, Lower=1/5)."""
    fk = state["firstKeys"]
    gk = state["groupKeys"]
    p = state["partition"]
    init_by_key: dict[str, list[str]] = {k: [] for k in "ABCDEFGHIJKLMNOPQRSTUVWXYZ;,./"}
    for i, k in enumerate(fk):
        name = ATOM_NAMES[i]
        if name == "zero-A":
            init_by_key[k].append("AEO")
        elif name in ("zero-E", "zero-O"):
            continue
        elif name == "zero-W":
            init_by_key[k].append("W")
        elif name == "zero-Y":
            init_by_key[k].append("Y")
        else:
            init_by_key[k].append(name)

    row_plan = [
        ("上排(2/3) ", TONE_REGIONS_2330[0], 0),
        ("中排(4声) ", TONE_REGIONS_2330[1], 1),
        ("下排(1/5) ", TONE_REGIONS_2330[2], 2),
    ]
    rows_str = []
    for label, reg, tone_idx in row_plan:
        rhyme_by_key: dict[str, list[str]] = {k: [] for k in reg}
        for root_i, grp in enumerate(p):
            rhyme_by_key[gk[tone_idx][grp]].append(ROOTS_18[root_i])
        cells = []
        for k in reg:
            ins = "/".join(init_by_key.get(k, [])) or ("AUX" if k in "AEUIO" else "-")
            rhs = " ".join(rhyme_by_key[k]) or "-"
            cells.append(f"{k}[{ins}|{rhs}]")
        rows_str.append(label + " ".join(cells))
    return "\n".join(rows_str)


def all_144_policies() -> list[dict[str, str]]:
    w2 = ["12", "21"]
    w3 = ["".join(p) for p in itertools.permutations("123")]
    w4 = ["".join(p) for p in itertools.permutations("1234", 2)]
    return [{"word2": a, "word3": b, "word4": c} for a in w2 for b in w3 for c in w4]
