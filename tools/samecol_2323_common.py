"""Shared 23x23 (21 + ;/) toned same-column model, exact M-T1 ledger,
multi-tier ergonomics classification, and parallel CKT 6.1 v7 Rust worker pool.

Contract:
  - Sound keys (23): BCDEFGHJKLMNPQRSTWXYZ;/
  - Auxiliary keys (5): shapeKeysByMeaning='AVUIO', toneKeysByTone='IVUAO' (42310)
  - Tone regions: Upper='QWERTYP' (7, tone 4), Home='SDFGHJKL;' (9, tones 2/3), Lower='ZXCBNM/' (7, tones 1/5)
  - Word auxiliary policy: 21 / 231 / 14 (matching production 冰雪莲道)
  - CKT 6.1 v7 profile: 21x21-toned q, classic-shape/classic-tone mean=10, 5-track L4 power mean
"""
from __future__ import annotations

import concurrent.futures
import hashlib
import itertools
import json
import math
import queue
import subprocess
import threading
from pathlib import Path
from typing import Any

import numpy as np

BENCH = Path(__file__).resolve().parents[1]
SNOW = Path(r"G:\rime-snow-pinyin")
CACHE = BENCH / "research/.cache/samecol-2323-v7"
EXE_PATH = CACHE / "rust-target/release/ckt61-stream.exe"
ATOMIC_INPUT = CACHE / "atomic-input.json"
POLICY_INPUT = CACHE / "policy-input.json"
META_PATH = CACHE / "meta.json"
MOTOR_FROZEN = BENCH / "tools/ckt_v4_upstream_role_tables.json"
ERROR_FROZEN = SNOW / "output/ckt61-prediction-audit/rebuilt-errors/error-profile-all-roles.json"
MOTOR_V5 = CACHE / "motor_latest_v5.json"
ERROR_V5 = CACHE / "error_latest_v5.json"
DEFAULTS_PATH = SNOW / "scripts/data/ckt61-search-approximation.json"

SOUND_KEYS_21 = "BCDEFGHJKLMNPQRSTWXYZ"
SOUND_KEYS_23 = "BCDEFGHJKLMNPQRSTWXYZ;/"
TONE_REGIONS_23 = ("QWERTYP", "SDFGHJKL;", "ZXCBNM/")
TONE_REGIONS_21 = ("QWERTYP", "SDFGHJKL", "ZXCBNM")

# Same-column-same-rhyme families in 23x23 (including the new P;/ right-pinky column)
COLUMN_FAMILIES_23: dict[str, tuple[tuple[str, str, str], ...]] = {
    "wsx4": (("W", "S", "X"), ("E", "D", "C"), ("T", "G", "B"), ("Y", "H", "N")),
    "wsx4_pcol": (("W", "S", "X"), ("E", "D", "C"), ("T", "G", "B"), ("Y", "H", "N"), ("P", ";", "/")),
    "vsplit5": (("W", "S", "Z"), ("E", "D", "X"), ("R", "F", "C"), ("T", "G", "B"), ("Y", "H", "N")),
    "vsplit5_pcol": (
        ("W", "S", "Z"), ("E", "D", "X"), ("R", "F", "C"),
        ("T", "G", "B"), ("Y", "H", "N"), ("P", ";", "/"),
    ),
}

# All 26 onset atoms in exact canonical order (matches toned-2126-v52-onset-atoms.json)
# Indices: 0:b 1:c 2:ch 3:d 4:f 5:g 6:h 7:j 8:k 9:l 10:m 11:n 12:p 13:q 14:r 15:s 16:sh 17:t 18:x 19:z
#          20:zero-A 21:zero-E 22:zero-O 23:zero-W 24:zero-Y 25:zh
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

# 18 Mars rhyme roots in canonical sorted order (matches ckt61-samecol-compile.py)
ROOTS_18 = [
    "a", "ai", "an", "ang", "ao", "e", "ei", "en", "eng", "er",
    "i", "n", "ng", "o", "ong", "ou", "u", "v",
]
ROOT_IDX = {r: i for i, r in enumerate(ROOTS_18)}

# Multi-tier right-pinky ergonomic buckets (checked on both peak4 and q5)
RP_TIERS = (
    ("rp45", 0.045),
    ("rp55", 0.055),
    ("rp75", 0.075),
    ("unrestricted", 1.0),
)


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def build_d0_first_keys(zh: str, ch: str, sh: str, aeo: str) -> list[str]:
    """Build a strict D=0, wy=0, carriers=1 firstKeys array of length 26."""
    fk = [k if k is not None else "R" for k in NATURAL_FIRST_KEYS]
    fk[ATOM_IDX["zh"]] = zh
    fk[ATOM_IDX["ch"]] = ch
    fk[ATOM_IDX["sh"]] = sh
    fk[ATOM_IDX["zero-A"]] = aeo
    fk[ATOM_IDX["zero-E"]] = aeo
    fk[ATOM_IDX["zero-O"]] = aeo
    return fk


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


def memory_2323(state: dict, allow_21_only: bool = False) -> dict:
    """Exact M-T1 ledger for 23x23 (and 21x21)."""
    fk = state["firstKeys"]
    gk = state["groupKeys"]
    p = state["partition"]
    allowed_sound = set(SOUND_KEYS_21 if allow_21_only else SOUND_KEYS_23)
    regions = TONE_REGIONS_21 if allow_21_only else TONE_REGIONS_23

    if len(fk) != 26 or len(p) != 18 or len(gk) != 3:
        return {"valid": False}
    g = len(gk[0])
    if g < 1 or any(len(row) != g for row in gk) or set(p) != set(range(g)):
        return {"valid": False}
    triples = [(gk[0][i], gk[1][i], gk[2][i]) for i in range(g)]
    if len(set(triples)) != g:
        return {"valid": False}
    if not (set(fk) <= allowed_sound):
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
    fam_matches = {
        name: sum(col in triple_set for col in cols)
        for name, cols in COLUMN_FAMILIES_23.items()
    }
    used_rows = [len(set(row)) for row in gk]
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
        "familyMatches": fam_matches,
        "samecolWsx": fam_matches["wsx4"],
        "samecolWsxP": fam_matches["wsx4_pcol"],
        "samecolVsplit": fam_matches["vsplit5"],
        "samecolVsplitP": fam_matches["vsplit5_pcol"],
        "usesPcol": ("P", ";", "/") in triple_set,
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
        """Evaluate a list of (id, state) pairs in parallel across pool workers."""
        if not items:
            return []
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(self.workers)) as ex:
            futs = [ex.submit(self.evaluate_state, st, cid) for cid, st in items]
            return [f.result() for f in futs]

    def close(self):
        for w in self.workers:
            w.close()


def format_layout_diagram(state: dict) -> str:
    """Pretty 3-row keyboard diagram for 23x23 (21 + ;/)."""
    fk = state["firstKeys"]
    gk = state["groupKeys"]
    p = state["partition"]
    init_by_key: dict[str, list[str]] = {k: [] for k in SOUND_KEYS_23}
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

    rows_str = []
    # Auto-detect standard (Tone4=Upper, Tone15=Lower) vs reversed (Tone4=Lower, Tone15=Upper)
    is_reversed = bool(gk[0]) and set(gk[0]) <= set(TONE_REGIONS_23[2]) and set(gk[2]) <= set(TONE_REGIONS_23[0])
    if is_reversed:
        row_plan = [
            ("上排(1/5) ", TONE_REGIONS_23[0], 2),
            ("中排(2/3) ", TONE_REGIONS_23[1], 1),
            ("下排(4声) ", TONE_REGIONS_23[2], 0),
        ]
    else:
        row_plan = [
            ("上排(4声) ", TONE_REGIONS_23[0], 0),
            ("中排(2/3) ", TONE_REGIONS_23[1], 1),
            ("下排(1/5) ", TONE_REGIONS_23[2], 2),
        ]
    for label, reg, tone_idx in row_plan:
        rhyme_by_key: dict[str, list[str]] = {k: [] for k in reg}
        for root_i, grp in enumerate(p):
            rhyme_by_key[gk[tone_idx][grp]].append(ROOTS_18[root_i])
        cells = []
        for k in reg:
            ins = "/".join(init_by_key.get(k, [])) or "-"
            rhs = " ".join(rhyme_by_key[k]) or "-"
            cells.append(f"{k}[{ins}|{rhs}]")
        rows_str.append(label + " ".join(cells))
    return "\n".join(rows_str)


def all_144_policies() -> list[dict[str, str]]:
    """All 144 standard word auxiliary policies (2 x 6 x 12)."""
    w2 = ["12", "21"]
    w3 = ["".join(p) for p in itertools.permutations("123")]
    w4 = ["".join(p) for p in itertools.permutations("1234", 2)]
    return [{"word2": a, "word3": b, "word4": c} for a in w2 for b in w3 for c in w4]


def policy_label(pol: dict[str, str]) -> str:
    return f"{pol['word2']}/{pol['word3']}/{pol['word4']}"


def compute_4096_scores_matrix(policy_results: list[dict], meta: dict) -> np.ndarray:
    """Vectorized exact CKT 6.1 v7 scores across all 4^6 = 4,096 independent fee-multiplier
    scenarios {1, 2, 3, 5}^6. Returns float64 array of shape (len(policy_results), 4096).
    """
    q = np.array(meta["q"], dtype=np.float64)
    base_fees = np.array(meta["baseFees"], dtype=np.float64)
    mults = np.array(list(itertools.product([1.0, 2.0, 3.0, 5.0], repeat=6)), dtype=np.float64)
    fees = mults * base_fees[None, :]

    def ref_costs(cid: str) -> np.ndarray:
        raw = meta["classicRaw"][cid]
        motor = np.array([t["motor"] for t in raw["tracks"]], dtype=np.float64)
        mass = np.array([t["mass"] for t in raw["tracks"]], dtype=np.float64)
        fc = np.array(raw["feeComponents"], dtype=np.float64)
        return (motor[None, :] + fees @ fc.T) / mass[None, :]

    ca = ref_costs("classic-shape")
    cb = ref_costs("classic-tone")
    base = 0.5 * (ca + cb)

    def raw_l4(c: np.ndarray) -> np.ndarray:
        return np.sum(q[None, :] * ((c / base) ** 4), axis=1) ** 0.25

    denom = 0.5 * (raw_l4(ca) + raw_l4(cb))
    out = np.empty((len(policy_results), 4096), dtype=np.float64)
    for idx, res in enumerate(policy_results):
        motor = np.array([t["motor"] for t in res["tracks"]], dtype=np.float64)
        mass = np.array([t["mass"] for t in res["tracks"]], dtype=np.float64)
        fc = np.array(res["feeComponents"], dtype=np.float64)
        c = (motor[None, :] + fees @ fc.T) / mass[None, :]
        r = np.sum(q[None, :] * ((c / base) ** 4), axis=1) ** 0.25
        out[idx] = 10.0 * r / denom
    return out
