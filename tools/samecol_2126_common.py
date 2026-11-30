"""Shared model, exact M-T1 ledger, same-column geometry, and Stage 0 baseline
calibration for 21x26 toned same-column-same-rhyme CKT v5.2 exploration.

Frozen contract (matching production 冰雪鹮道 T2126-V52-M4-ec60a3637a99):
  - Capacity: 21x26
      * First keys (21): BCDFGHJKLMNPQRSTVWXYZ (QWERTY minus AEUIO)
      * Second keys (26): Upper='QWERTYUIOP' (tones 2,3),
                          Home='ASDFGHJKL' (tone 4),
                          Lower='ZXCVBNM' (tones 1,5)
  - Auxiliary semantics:
      * shapeKeysByMeaning = 'AEUIO' (折横撇竖点)
      * toneKeysByTone     = 'IEUAO' (一二三四轻声)
      * toneDigitsByShapeMeaning = '42310'
  - Word auxiliary policy: word2='21', word3='12', word4='23' (char = 2 shape strokes)
  - Hard bounds (<= 冰雪鹮道): M_lower <= 18, M_guard <= 21, D <= 2
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
MAIN_REPO = ROOT.parent / "shuangpin-layout-benchmark"
SNOW_REPO = Path("D:/C2D/Documents/rime-snow-pinyin")

if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

FIRST_KEYS = "BCDFGHJKLMNPQRSTVWXYZ"
TONE_REGIONS = ("QWERTYUIOP", "ASDFGHJKL", "ZXCVBNM")
TONE_ROWS = {"1": 2, "2": 0, "3": 0, "4": 1, "5": 2}
POLICY = ("21", "12", "23")
POLICY_DICT = {"word2": "21", "word3": "12", "word4": "23"}
KINDS = ("character", "word2", "word3", "word4")
TRACK_WEIGHTS = (1.0, 3.0, 1.0, 1.0)

KEY_TO_IDX = {chr(65 + i): i for i in range(26)}
IDX_TO_KEY = [chr(65 + i) for i in range(26)]

# Same-column-same-rhyme geometric families on full 26-key QWERTY (4 to 7 columns).
# Each tuple is (Row0_upper, Row1_home, Row2_lower).
COLUMN_FAMILIES: dict[str, tuple[tuple[str, str, str], ...]] = {
    # 7 columns (maximum possible on QWERTY since lower row has 7 keys ZXCVBNM)
    "qaz7": (
        ("Q", "A", "Z"),
        ("W", "S", "X"),
        ("E", "D", "C"),
        ("R", "F", "V"),
        ("T", "G", "B"),
        ("Y", "H", "N"),
        ("U", "J", "M"),
    ),
    "wsz7": (
        ("W", "S", "Z"),
        ("E", "D", "X"),
        ("R", "F", "C"),
        ("T", "G", "V"),
        ("Y", "H", "B"),
        ("U", "J", "N"),
        ("I", "K", "M"),
    ),
    # 6 columns
    "wsx6": (
        ("W", "S", "X"),
        ("E", "D", "C"),
        ("R", "F", "V"),
        ("T", "G", "B"),
        ("Y", "H", "N"),
        ("U", "J", "M"),
    ),
    "vsplit6": (
        ("W", "S", "Z"),
        ("E", "D", "X"),
        ("R", "F", "C"),
        ("T", "G", "B"),
        ("Y", "H", "N"),
        ("U", "J", "M"),
    ),
    # 5 columns
    "vsplit5": (
        ("W", "S", "Z"),
        ("E", "D", "X"),
        ("R", "F", "C"),
        ("T", "G", "B"),
        ("Y", "H", "N"),
    ),
    "wsx5": (
        ("W", "S", "X"),
        ("E", "D", "C"),
        ("R", "F", "V"),
        ("T", "G", "B"),
        ("Y", "H", "N"),
    ),
    # 4 columns (explicit user examples)
    "wsx4": (
        ("W", "S", "X"),
        ("E", "D", "C"),
        ("T", "G", "B"),
        ("Y", "H", "N"),
    ),
    "wsz4": (
        ("W", "S", "Z"),
        ("E", "D", "X"),
        ("R", "F", "C"),
        ("Y", "H", "B"),
    ),
}

# Finger map for A..Z (0..25), matching toned_2126_v52_load_kernel.py
FINGER_OF_KEY = np.array(
    [0, 3, 2, 2, 2, 3, 3, 6, 7, 6, 7, 8, 6, 6, 8, 9, 0, 3, 1, 3, 6, 3, 1, 1, 6, 0],
    dtype=np.int64,
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class Toned2126Space:
    """General G-group 21x26 toned layout space with exact M-T1 ledger."""

    def __init__(self, root: Path = ROOT):
        self.root = Path(root)
        self.onset_spec = json.loads(
            (self.root / "research/config/toned-2126-v52-onset-atoms.json").read_text(encoding="utf8")
        )
        self.r2_finalists = json.loads(
            (self.root / "research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json").read_text(
                encoding="utf8"
            )
        )
        self.inv = json.loads(
            (self.root / "research/config/ckt-v51-toned-2121-seeds.json").read_text(encoding="utf8")
        )

        self.token_keys: list[str] = list(self.r2_finalists["tokenKeys"])
        self.n_tokens = len(self.token_keys)  # 1407

        self.atom_names: list[str] = list(self.onset_spec["atomNames"])
        self.atom_idx = {name: i for i, name in enumerate(self.atom_names)}
        self.token_atoms = np.array(self.onset_spec["tokenAtoms"], dtype=np.int64)
        self.first_keys = list(FIRST_KEYS)
        self.first_key_set = set(FIRST_KEYS)

        self.ordinary_indices = [i for i, n in enumerate(self.atom_names) if len(n) == 1]
        self.wy_indices = [self.atom_idx["zero-W"], self.atom_idx["zero-Y"]]
        self.aeo_indices = [
            self.atom_idx["zero-A"],
            self.atom_idx["zero-E"],
            self.atom_idx["zero-O"],
        ]
        self.retro_indices = [self.atom_idx["zh"], self.atom_idx["ch"], self.atom_idx["sh"]]

        # Natural/unmoved home key for every ordinary initial & zero-W/Y
        self.home_key = {}
        for i in self.ordinary_indices:
            self.home_key[i] = self.atom_names[i].upper()
        for i in self.wy_indices:
            self.home_key[i] = self.atom_names[i][-1]

        # 18 Mars roots & 37 full finals
        decomp = {d["pinyin"]: d for d in self.inv["decomposition"]}
        root_of = lambda d: d["fullFinal"] if d["rhymeBody"] == "_" else d["rhymeBody"]
        self.roots: list[str] = sorted({root_of(d) for d in self.inv["decomposition"]})
        self.root_idx = {r: i for i, r in enumerate(self.roots)}
        self.final_roots: dict[str, int] = {
            d["fullFinal"]: self.root_idx[root_of(d)] for d in self.inv["decomposition"]
        }
        self.finals_by_root: list[list[str]] = [[] for _ in range(len(self.roots))]
        for f, ri in sorted(self.final_roots.items()):
            self.finals_by_root[ri].append(f)

        self.token_roots = np.array(
            [self.root_idx[root_of(decomp[tk[:-1]])] for tk in self.token_keys], dtype=np.int64
        )
        self.token_rows = np.array([TONE_ROWS[tk[-1]] for tk in self.token_keys], dtype=np.int64)
        self.region_keys = [list(r) for r in TONE_REGIONS]
        self.region_key_sets = [set(r) for r in TONE_REGIONS]

        # Precompute which roots appear in each tone row (all 18 appear in every row, but check dynamically)
        self.row_token_masks = [self.token_rows == r for r in range(3)]
        self.row_present_roots = [
            sorted(set(self.token_roots[self.row_token_masks[r]].tolist())) for r in range(3)
        ]

    def load_huandao_state(self) -> dict:
        """Load production 冰雪鹮道 (T2126-V52-M4-ec60a3637a99) state."""
        d1 = next(l for l in self.r2_finalists["layouts"] if l["id"] == "T2126-V52-R2-ec60a3637a99")
        first_keys = [d1["firstKeys"][name] for name in self.atom_names]
        partition = [
            next(g for g, grp in enumerate(d1["rhymeGroups"]) if root in grp["roots"])
            for root in self.roots
        ]
        group_keys = [
            [TONE_REGIONS[r][idx] for idx in d1["regionMaps"][r]]
            for r in range(3)
        ]
        return {
            "firstKeys": first_keys,
            "groupKeys": group_keys,
            "partition": partition,
        }

    def expand_codes_int(self, state: dict) -> np.ndarray:
        """Return (1407, 2) int64 array of physical key indices (0..25)."""
        fk_idx = np.array([KEY_TO_IDX[c] for c in state["firstKeys"]], dtype=np.int64)
        c1 = fk_idx[self.token_atoms]
        part = np.array(state["partition"], dtype=np.int64)
        gk_idx = np.array(
            [[KEY_TO_IDX[c] for c in row] for row in state["groupKeys"]], dtype=np.int64
        )
        tok_g = part[self.token_roots]
        c2 = gk_idx[self.token_rows, tok_g]
        return np.column_stack([c1, c2])

    def expand_toned_codes(self, state: dict) -> list[str]:
        codes = self.expand_codes_int(state)
        return [IDX_TO_KEY[int(a)] + IDX_TO_KEY[int(b)] for a, b in codes]

    def code_id(self, state: dict, prefix: str = "T2126-SC-") -> str:
        codes = self.expand_codes_int(state)
        return prefix + hashlib.sha256(codes.tobytes()).hexdigest()[:12]

    def state_key(self, state: dict) -> str:
        """Canonical hash invariant to group numbering."""
        codes = self.expand_codes_int(state)
        return hashlib.sha256(codes.tobytes()).hexdigest()

    def memory(self, state: dict, require_full_rows: bool = True) -> dict:
        """Exact M-T1 ledger matching tools/toned_memory_audit.js."""
        fk = state["firstKeys"]
        gk = state["groupKeys"]
        p = state["partition"]
        g_count = len(gk[0])

        # Structural validity checks
        valid = True
        reason = ""
        if len(fk) != 26 or set(fk) != self.first_key_set:
            valid = False
            reason = "firstKeys must cover all 21 keys"
        elif len(p) != 18 or set(p) != set(range(g_count)):
            valid = False
            reason = "partition must cover all G groups"
        elif any(len(gk[r]) != g_count for r in range(3)):
            valid = False
            reason = "groupKeys length mismatch"
        elif any(any(k not in self.region_key_sets[r] for k in gk[r]) for r in range(3)):
            valid = False
            reason = "groupKeys outside tone row"

        # Actual occupied keys per tone row (from 1,407 legal tokens)
        used_counts = []
        for r in range(3):
            used = {gk[r][p[ri]] for ri in self.row_present_roots[r]}
            used_counts.append(len(used))
            if require_full_rows and len(used) != len(TONE_REGIONS[r]):
                valid = False
                reason = f"row {r} coverage {len(used)} != {len(TONE_REGIONS[r])}"

        d_count = sum(1 for i in self.ordinary_indices if fk[i] != self.home_key[i])
        wy_count = sum(1 for i in self.wy_indices if fk[i] != self.home_key[i])
        zero_count = len({fk[i] for i in self.aeo_indices})
        rules = sum(1 for g in range(g_count) if p.count(g) > 1)
        links = 18 - g_count
        region_merges = sum(g_count - u for u in used_counts)
        common = 3 + zero_count + d_count + wy_count + 1 + region_merges
        m_lower = common + rules
        m_guard = common + links

        return {
            "valid": valid,
            "reason": reason,
            "G": g_count,
            "D": d_count,
            "wy": wy_count,
            "zero": zero_count,
            "rules": rules,
            "links": links,
            "usedRows": used_counts,
            "regionMerges": region_merges,
            "lower": m_lower,
            "guard": m_guard,
        }

    def samecol_count(self, state: dict, family: str) -> int:
        cols = COLUMN_FAMILIES[family]
        gk = state["groupKeys"]
        g_count = len(gk[0])
        triples = {(gk[0][g], gk[1][g], gk[2][g]) for g in range(g_count)}
        return sum(1 for c in cols if c in triples)

    def has_family(self, state: dict, family: str) -> bool:
        cols = COLUMN_FAMILIES[family]
        gk = state["groupKeys"]
        g_count = len(gk[0])
        triples = {(gk[0][g], gk[1][g], gk[2][g]) for g in range(g_count)}
        return all(c in triples for c in cols)

    def all_satisfied_families(self, state: dict) -> list[str]:
        return [name for name in COLUMN_FAMILIES if self.has_family(state, name)]

    def reorder_columns_first(self, state: dict, family: str) -> dict | None:
        cols = COLUMN_FAMILIES[family]
        gk = state["groupKeys"]
        g_count = len(gk[0])
        triples = [(gk[0][g], gk[1][g], gk[2][g]) for g in range(g_count)]
        col_g = []
        for c in cols:
            if c not in triples:
                return None
            col_g.append(triples.index(c))
        rest_g = [g for g in range(g_count) if g not in col_g]
        order = col_g + rest_g
        old_to_new = {old: new for new, old in enumerate(order)}
        return {
            "firstKeys": list(state["firstKeys"]),
            "groupKeys": [[gk[r][old] for old in order] for r in range(3)],
            "partition": [old_to_new[g] for g in state["partition"]],
        }

    def export_layout_dict(self, state: dict, layout_id: str | None = None) -> dict:
        gk = state["groupKeys"]
        p = state["partition"]
        g_count = len(gk[0])
        rhyme_groups = []
        for g in range(g_count):
            roots = [self.roots[i] for i, grp in enumerate(p) if grp == g]
            finals = sorted({f for i in range(18) if p[i] == g for f in self.finals_by_root[i]})
            rhyme_groups.append(
                {
                    "id": g,
                    "roots": roots,
                    "finals": finals,
                    "keys": [gk[0][g], gk[1][g], gk[2][g]],
                }
            )
        return {
            "id": layout_id or self.code_id(state),
            "shapeKeysByMeaning": "AEUIO",
            "toneKeysByTone": "IEUAO",
            "toneDigitsByShapeMeaning": "42310",
            "toneRowsByTone": dict(TONE_ROWS),
            "policy": list(POLICY),
            "firstKeys": dict(zip(self.atom_names, state["firstKeys"])),
            "groupKeys": [list(r) for r in gk],
            "partition": list(p),
            "rhymeGroups": rhyme_groups,
            "tonedCodes": self.expand_toned_codes(state),
        }

    def format_layout_summary(self, state: dict) -> str:
        fk = state["firstKeys"]
        gk = state["groupKeys"]
        p = state["partition"]
        g_count = len(gk[0])
        moves = [f"{self.atom_names[i]}->{fk[i]}" for i in self.ordinary_indices if fk[i] != self.home_key[i]]
        wy_moves = [f"{self.atom_names[i]}->{fk[i]}" for i in self.wy_indices if fk[i] != self.home_key[i]]
        retro = {self.atom_names[i]: fk[i] for i in self.retro_indices}
        aeo = {self.atom_names[i]: fk[i] for i in self.aeo_indices}
        groups_str = []
        for g in range(g_count):
            col = gk[0][g] + gk[1][g] + gk[2][g]
            roots = "/".join(self.roots[i] for i, grp in enumerate(p) if grp == g)
            groups_str.append(f"{col}:{roots}")
        return (
            f"ordMoves={moves} wyMoves={wy_moves} retro={retro} aeo={aeo} | "
            + " ".join(groups_str)
        )


def is_admissible(mem: dict, max_lower: int = 18, max_guard: int = 21, max_d: int = 2) -> bool:
    return (
        mem["valid"]
        and mem["lower"] <= max_lower
        and mem["guard"] <= max_guard
        and mem["D"] <= max_d
    )


def run_stage0_calibration():
    """Verify Numba kernel parity against JS-exported templates.json & production 冰雪鹮道."""
    from toned_2126_v52_load_kernel import competition_with_loads
    from enumerate_f19_v52_policies import load_tables, FIELDS
    from analyze_single_ckt_v51_aux_order import vectors, score_at
    from rank_cr_toned_stable_policies import COSTS

    space = Toned2126Space()
    cache_dir = ROOT / "research/.cache/toned-2126-samecol"
    meta = json.loads((cache_dir / "templates.json").read_text(encoding="utf8"))
    rows = np.fromfile(cache_dir / "templates.bin", dtype=np.int32).reshape(-1, 10)
    assert len(rows) == meta["rows"]

    motor = load_tables(MAIN_REPO / "tools/ckt_v4_upstream_role_tables.json", "tables")
    errors = load_tables(
        MAIN_REPO / "research/.cache/ckt-long-code-audit-20261118/error-profile-all-roles.json",
        "errorTables",
    )
    zero_errors = tuple(np.zeros_like(arr) for arr in errors)

    state = space.load_huandao_state()
    mem = space.memory(state)
    assert mem["valid"] and mem["lower"] == 18 and mem["guard"] == 21 and mem["D"] == 2 and mem["wy"] == 2

    codes = space.expand_codes_int(state)
    orders = np.array([[0, 1]] + [[int(c) - 1 for c in p] for p in POLICY], dtype=np.int64)

    totals, weights, counts, loads, transitions = competition_with_loads(rows, codes, orders, motor, errors)
    tracks = {}
    ergo = {}
    for i, k in enumerate(KINDS):
        v = totals[i] / weights[i]
        t = {f: float(x) for f, x in zip(FIELDS, v, strict=True)}
        t.update(
            count=int(counts[i]),
            totalWeight=float(weights[i]),
            effectiveMs=float(v[0] + 300 * sum(v[1:4]) + 600 * v[4] + 50 * v[5] + 300 * v[6]),
        )
        tracks[k] = t
        load = loads[i] / loads[i].sum()
        grp = lambda ks: float(sum(load[KEY_TO_IDX[c]] for c in ks))
        finger = [grp(ks) for ks in ("QAZ", "WSX", "EDC", "RTFGVB", "YUHJNM", "IK", "OL", "P")]
        ergo[k] = {
            "leftPinky": grp("QAZ"),
            "rightPinky": grp("P"),
            "home": grp("ASDFGHJKL"),
            "maxFinger": max(finger),
            "leftIndex": finger[3],
            "rightIndex": finger[4],
            "bothIndex": finger[3] + finger[4],
            "differentKeySameFingerRate": float(transitions[i, 1] / transitions[i, 0]),
        }

    ref_v52 = vectors(dict(tracks=meta["referenceV52"]), COSTS)
    vec = vectors(dict(tracks=tracks), COSTS)
    ckt_v52 = float(score_at(vec[None, :, :], ref_v52, np.ones(6))[0])
    dbl_v52 = float(score_at(vec[None, :, :], ref_v52, np.full(6, 2.0))[0])

    # Also v5.1 check
    t51, w51, _, _, _ = competition_with_loads(rows, codes, orders, motor, zero_errors)
    tracks51 = {}
    for i, k in enumerate(KINDS):
        v = t51[i] / w51[i]
        tracks51[k] = {
            **{f: float(x) for f, x in zip(FIELDS, v, strict=True)},
            "effectiveMs": float(v[0] + 300 * sum(v[1:4]) + 600 * v[4] + 50 * v[5] + 300 * v[6]),
        }
    ref_v51 = vectors(dict(tracks=meta["referenceV51"]), COSTS)
    vec51 = vectors(dict(tracks=tracks51), COSTS)
    ckt_v51 = float(score_at(vec51[None, :, :], ref_v51, np.ones(6))[0])

    b = meta["baseline"]
    diff_v52 = abs(ckt_v52 - b["cktV52"])
    diff_dbl = abs(dbl_v52 - b["doubleScoreV52"])
    diff_v51 = abs(ckt_v51 - b["cktV51"])
    assert diff_v52 < 1e-10, f"v52 mismatch: {ckt_v52} vs {b['cktV52']}"
    assert diff_dbl < 1e-10, f"double mismatch: {dbl_v52} vs {b['doubleScoreV52']}"
    assert diff_v51 < 1e-10, f"v51 mismatch: {ckt_v51} vs {b['cktV51']}"

    # Save Stage 0 calibration report
    calib = {
        "version": "samecol-2126-stage0-v1",
        "baselineId": b["id"],
        "policy": list(POLICY),
        "contract": {
            "capacity": [21, 26],
            "firstKeys": FIRST_KEYS,
            "toneRegions": list(TONE_REGIONS),
            "toneRowsByTone": TONE_ROWS,
            "shapeKeysByMeaning": "AEUIO",
            "toneKeysByTone": "IEUAO",
            "toneDigitsByShapeMeaning": "42310",
            "maxMemoryLower": 18,
            "maxMemoryGuard": 21,
            "maxD": 2,
        },
        "families": {name: ["".join(c) for c in cols] for name, cols in COLUMN_FAMILIES.items()},
        "baseline": {
            "state": state,
            "memory": mem,
            "cktV52": ckt_v52,
            "doubleScoreV52": dbl_v52,
            "cktV51": ckt_v51,
            "jsDiffV52": diff_v52,
            "jsDiffDoubleV52": diff_dbl,
            "jsDiffV51": diff_v51,
            "tracksV52": tracks,
            "ergonomics": ergo,
            "ergoSummary": {
                "leftPinkyPeak": max(ergo[k]["leftPinky"] for k in KINDS),
                "rightPinkyPeak": max(ergo[k]["rightPinky"] for k in KINDS),
                "minHome": min(ergo[k]["home"] for k in KINDS),
                "maxFingerPeak": max(ergo[k]["maxFinger"] for k in KINDS),
                "charSFB": ergo["character"]["differentKeySameFingerRate"],
                "word2SFB": ergo["word2"]["differentKeySameFingerRate"],
                "word3SFB": ergo["word3"]["differentKeySameFingerRate"],
                "word4SFB": ergo["word4"]["differentKeySameFingerRate"],
                "bothIndexPeak": max(ergo[k]["bothIndex"] for k in KINDS),
            },
            "satisfiedFamilies": space.all_satisfied_families(state),
            "familyColCounts": {name: space.samecol_count(state, name) for name in COLUMN_FAMILIES},
        },
        "sourceHashes": meta["sourceHashes"],
        "templateSha256": meta["sha256"],
        "templateRows": meta["rows"],
    }
    out_path = ROOT / "research/notes/2026-12-01-samecol-2126-stage0-calibration.json"
    out_path.write_text(json.dumps(calib, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print("Stage 0 calibration PASSED! Diffs:", f"v52={diff_v52:.2e}, dbl={diff_dbl:.2e}, v51={diff_v51:.2e}")
    print("Baseline 冰雪鹮道:", f"cktV52={ckt_v52:.9f}, double={dbl_v52:.9f}, cktV51={ckt_v51:.9f}")
    print("Baseline ergoSummary:", json.dumps(calib["baseline"]["ergoSummary"], indent=2))
    print("Baseline existing same-col counts:", calib["baseline"]["familyColCounts"])


if __name__ == "__main__":
    run_stage0_calibration()
