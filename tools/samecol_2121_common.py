"""Shared model, exact M-T1 ledger, same-column geometry, and baseline calibration
for 21x21 toned same-column-same-rhyme CKT v5.2 exploration.

Frozen contract (matching production 冰雪莲道 CR-REF-7e650f7a4c):
  - Capacity: 21x21 (sound keys = QWERTY minus AVUIO)
  - Auxiliary semantics: shapeKeysByMeaning='AVUIO', toneKeysByTone='IVUAO' (42310)
  - Tone regions: Upper='QWERTYP' (tone 4), Home='SDFGHJKL' (tones 2,3), Lower='ZXCBNM' (tones 1,5)
  - Word auxiliary policy: word2='21', word3='231', word4='14' (char = 2 shape strokes)
"""
from __future__ import annotations

import copy
import hashlib
import itertools
import json
from pathlib import Path
import re
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from enumerate_f19_v52_policies import KINDS, competition, load_tables
from f19_v52_ergonomics import FINGER

SOUND_KEYS = "BCDEFGHJKLMNPQRSTWXYZ"
TONE_REGIONS = ("QWERTYP", "SDFGHJKL", "ZXCBNM")
POLICY = {"word2": "21", "word3": "231", "word4": "14"}
ORDERS_LIANDAO = np.array([[0, 1, 0], [1, 0, 0], [1, 2, 0], [0, 3, 0]], np.int64)

# Same-column-same-rhyme geometric families on 21-key QWERTY (excluding AVUIO)
COLUMN_FAMILIES = {
    "wsx4": (("W", "S", "X"), ("E", "D", "C"), ("T", "G", "B"), ("Y", "H", "N")),
    "wsz4": (("W", "S", "Z"), ("E", "D", "X"), ("R", "F", "C"), ("Y", "H", "B")),
    "center4": (("E", "D", "X"), ("R", "F", "C"), ("T", "G", "B"), ("Y", "H", "N")),
    "vsplit5": (
        ("W", "S", "Z"),
        ("E", "D", "X"),
        ("R", "F", "C"),
        ("T", "G", "B"),
        ("Y", "H", "N"),
    ),
}

# Physical key index helpers (A=0 .. Z=25)
KEY_TO_IDX = {chr(65 + i): i for i in range(26)}
IDX_TO_KEY = [chr(65 + i) for i in range(26)]

# Layout-swap-11keys.png exact row permutations of 7e650f7a4c
SWAP11_ROW_MAPS = (
    {"R": "W", "T": "E", "W": "R", "P": "T", "E": "P", "Q": "Q", "Y": "Y"},
    {"L": "D", "D": "F", "F": "L", "S": "S", "G": "G", "H": "H", "J": "J", "K": "K"},
    {"M": "Z", "Z": "N", "N": "M", "X": "X", "C": "C", "B": "B"},
)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_json(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


class Toned2121Space:
    """General G-group (6..12) 21x21 toned layout space with exact M-T1 ledger."""

    def __init__(self, inputs_dir: Path | None = None):
        if inputs_dir is None:
            inputs_dir = ROOT / "research/.cache/cr-lan-fixed-20261117/inputs"
        self.inputs_dir = Path(inputs_dir)
        self.fixture = json.loads((self.inputs_dir / "fixture.json").read_text(encoding="utf8"))
        self.spec = json.loads((self.inputs_dir / "seeds.json").read_text(encoding="utf8"))
        self.atoms = self.fixture["atoms"]
        self.atom_idx = {a["name"]: i for i, a in enumerate(self.atoms)}
        self.roots = self.spec["roots"]  # 18 Mars roots
        self.final_roots = self.spec["finalRoots"]  # 37 finals -> 0..17
        self.sound_keys = list(SOUND_KEYS)
        self.region_keys = [list(r) for r in TONE_REGIONS]
        self.ordinary_indices = [
            i for i, a in enumerate(self.atoms) if len(a["initial"]) == 1 and a["initial"] != "_"
        ]
        self.baseline_first = [a["baselineKey"] for a in self.atoms]

    def expand(self, state: dict) -> dict:
        p = state["partition"]
        return {
            "firstKeys": list(state["firstKeys"]),
            "rhymeKeys": [
                [keys[p[root]] for root in self.final_roots] for keys in state["groupKeys"]
            ],
        }

    def state_key(self, state: dict) -> str:
        """Canonical hash invariant to group numbering."""
        return hashlib.sha256(canonical_json(self.expand(state)).encode("utf8")).hexdigest()

    def canonicalize_groups(self, state: dict) -> dict:
        """Remove empty groups and merge any groups with identical 3-row keys, reindexing 0..G-1."""
        p = list(state["partition"])
        gk = state["groupKeys"]
        # Map each non-empty group's 3-key tuple -> new group id (preserving first appearance order)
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

    def memory(self, state: dict) -> dict | None:
        """Exact M-T1 ledger matching tools/toned_memory_audit.js for arbitrary group count G."""
        p = state["partition"]
        gk = state["groupKeys"]
        first = state["firstKeys"]
        if len(p) != 18 or len(gk) != 3 or len(first) != len(self.atoms):
            return None
        g_count = len(gk[0])
        if g_count < 1 or any(len(row) != g_count for row in gk):
            return None
        if set(p) != set(range(g_count)):
            return None
        # Check no two distinct groups have identical 3-row keys (would collapse in code-derived audit)
        triples = [(gk[0][g], gk[1][g], gk[2][g]) for g in range(g_count)]
        if len(set(triples)) != g_count:
            return None
        if any(k not in SOUND_KEYS for k in first):
            return None
        for r in range(3):
            if any(k not in TONE_REGIONS[r] for k in gk[r]):
                return None

        ordinary = sum(
            first[i] != self.atoms[i]["baselineKey"] for i in self.ordinary_indices
        )
        carriers = len({first[self.atom_idx["zero-" + n]] for n in ("A", "E", "O")})
        wy = sum(first[self.atom_idx["zero-" + n]] != n for n in ("W", "Y"))
        retroflex = 3  # zh, ch, sh
        merges = sum(g_count - len(set(row)) for row in gk)
        rules = sum(p.count(g) > 1 for g in range(g_count))
        links = 18 - g_count
        common = retroflex + 1 + ordinary + carriers + wy + merges
        return {
            "g": g_count,
            "d": ordinary,
            "wy": wy,
            "carriers": carriers,
            "merges": merges,
            "rules": rules,
            "links": links,
            "m": common + rules,
            "guard": common + links,
        }

    def column_matches(self, state: dict, family: str) -> list[tuple[int, tuple[str, str, str], bool]]:
        """Return list of (group_idx, col_triple, is_exclusive) matching columns in family."""
        cols = COLUMN_FAMILIES[family]
        gk = state["groupKeys"]
        g_count = len(gk[0])
        triples = [(gk[0][g], gk[1][g], gk[2][g]) for g in range(g_count)]
        row_counts = [
            {k: gk[r].count(k) for k in set(gk[r])} for r in range(3)
        ]
        found = []
        for col in cols:
            if col in triples:
                g = triples.index(col)
                excl = all(row_counts[r][col[r]] == 1 for r in range(3))
                found.append((g, col, excl))
        return found

    def satisfies_family(self, state: dict, family: str) -> bool:
        cols = COLUMN_FAMILIES[family]
        return len(self.column_matches(state, family)) == len(cols)

    def physical_80(self, state: dict) -> np.ndarray:
        """Build the 80-symbol physical key array (26 first atoms + 3*18 toned rhyme roots)."""
        p = state["partition"]
        gk = state["groupKeys"]
        keys = list(state["firstKeys"]) + [
            gk[r][p[root]] for r in range(3) for root in range(18)
        ]
        return np.array([ord(k) - 65 for k in keys], dtype=np.int64)

    def to_toned_codes(self, state: dict) -> list[list[str | None]]:
        """Expand state into fixture.tonedCodes format for JS verification & Rime comparison."""
        first_by_py: dict[int, int] = {}
        for i, a in enumerate(self.atoms):
            for py in a["pinyin"]:
                first_by_py[py] = i
        root_by_py: dict[int, int] = {}
        for i, a in enumerate(self.fixture["rhymeAtoms"]):
            for py in a["pinyin"]:
                root_by_py[py] = self.final_roots[i]
        reg_by_tone: dict[int, int] = {}
        for i, r in enumerate(self.fixture["toneRegions"]):
            for t in r["tones"]:
                reg_by_tone[t] = i

        p = state["partition"]
        gk = state["groupKeys"]
        fk = state["firstKeys"]
        out = []
        for py, codes in enumerate(self.fixture["tonedCodes"]):
            row = []
            for t_idx, code in enumerate(codes):
                if not code:
                    row.append(None)
                else:
                    c1 = fk[first_by_py[py]]
                    c2 = gk[reg_by_tone[t_idx + 1]][p[root_by_py[py]]]
                    row.append(c1 + c2)
            out.append(row)
        return out


class ExactV52Evaluator:
    """Exact Numba-backed CKT v5.2 + full 4-track ergonomics evaluator."""

    def __init__(self, root: Path = ROOT):
        self.root = Path(root)
        self.template_path = self.root / "research/.cache/f19-v52-audit/policy-templates.bin"
        self.motor_path = self.root / "tools/ckt_v4_upstream_role_tables.json"
        self.error_path = self.root / "research/.cache/ckt-long-code-audit-20261118/error-profile-all-roles.json"
        self.pub_path = self.root / "research/notes/2026-11-18-ckt-v52-all-schemes.json"

        self.rows = np.fromfile(self.template_path, np.int32).reshape(-1, 11)
        self.motor = load_tables(self.motor_path, "tables")
        self.errors = load_tables(self.error_path, "errorTables")
        self.pub = json.loads(self.pub_path.read_text(encoding="utf8"))
        ref_v52 = self.pub["references"]["v52"]["keytao"]
        ref_v51 = self.pub["references"]["v51"]["keytao"]
        self.ref_v52 = np.array(
            [
                [
                    ref_v52[k]["motorUpperMs"],
                    300 * sum(ref_v52[k][f] for f in ["firstAuxRate", "secondAuxRate", "thirdAuxRate"])
                    + 600 * ref_v52[k]["selectionRate"]
                    + 50 * ref_v52[k]["meanRejectedCandidates"]
                    + 300 * ref_v52[k]["meanPageActions"],
                ]
                for k in KINDS
            ],
            dtype=np.float64,
        )
        self.ref_v51_eff = np.array([ref_v51[k]["effectiveMs"] for k in KINDS], dtype=np.float64)
        self.orders = ORDERS_LIANDAO

    def evaluate(self, space: Toned2121Space, state: dict) -> dict:
        mem = space.memory(state)
        if mem is None:
            raise ValueError("Invalid layout state")
        physical = space.physical_80(state)
        totals, weights, counts, loads, transitions = competition(
            self.rows, physical, self.orders, 15, self.motor, self.errors, True
        )
        v = totals / weights[:, None]
        cog = 300 * v[:, 1:4].sum(axis=1) + 600 * v[:, 4] + 50 * v[:, 5] + 300 * v[:, 6]
        eff = v[:, 0] + cog
        ckt_v52 = float(
            10 * np.average((eff / (self.ref_v52[:, 0] + self.ref_v52[:, 1])) ** 4, weights=[1, 3, 1, 1]) ** 0.25
        )
        doubled_v52 = float(
            10
            * np.average(
                ((v[:, 0] + 2 * cog) / (self.ref_v52[:, 0] + 2 * self.ref_v52[:, 1])) ** 4,
                weights=[1, 3, 1, 1],
            )
            ** 0.25
        )
        tracks = {}
        for i, kind in enumerate(KINDS):
            total_hits = float(loads[i].sum())
            key_load = {chr(65 + j): float(loads[i, j] / total_hits) for j in range(26)}
            finger = [
                sum(key_load[k] for k, fi in FINGER.items() if fi == f_idx)
                for f_idx in range(10)
            ]
            tracks[kind] = {
                "count": int(counts[i]),
                "totalWeight": float(weights[i]),
                "motorUpperMs": float(v[i, 0]),
                "cognitiveMs": float(cog[i]),
                "effectiveMs": float(eff[i]),
                "meanKeys": float(v[i, 7]),
                "home": sum(key_load[k] for k in "ASDFGHJKL"),
                "leftPinkyQAZ": sum(key_load[k] for k in "QAZ"),
                "rightPinky": key_load["P"],
                "indexFingerTYB": sum(key_load[k] for k in "TYB"),
                "maxFinger": max(finger),
                "differentKeySameFingerRate": float(transitions[i, 1] / transitions[i, 0]),
            }
        # Occupied buckets out of 441
        toned = space.to_toned_codes(state)
        buckets = {c for row in toned for c in row if c}
        return {
            **mem,
            "occupiedBuckets": len(buckets),
            "cktV52": ckt_v52,
            "doubledV52": doubled_v52,
            "pinky": max(t["leftPinkyQAZ"] for t in tracks.values()),
            "rightPinky": max(t["rightPinky"] for t in tracks.values()),
            "maxFinger": max(t["maxFinger"] for t in tracks.values()),
            "sameFingerOther": tracks["character"]["differentKeySameFingerRate"],
            "sameFingerMean": float(
                np.average(
                    [tracks[k]["differentKeySameFingerRate"] for k in KINDS],
                    weights=[1, 3, 1, 1],
                )
            ),
            "homeS2": tracks["character"]["home"],
            "homeFloor": min(t["home"] for t in tracks.values()),
            "indexTYBPeak": max(t["indexFingerTYB"] for t in tracks.values()),
            "tracks": tracks,
        }


def load_7e_baseline() -> dict:
    d = json.loads(
        (ROOT / "research/notes/2026-11-19-7e-carrier-root-candidates.json").read_text(encoding="utf8")
    )
    return copy.deepcopy(d["baseline"]["state"])


def apply_row_maps(state: dict, row_maps: tuple[dict[str, str], ...]) -> dict:
    s = copy.deepcopy(state)
    for r in range(3):
        s["groupKeys"][r] = [row_maps[r][k] for k in s["groupKeys"][r]]
    return s


def verify_rime_liandao_match(space: Toned2121Space, state: dict, yaml_path: Path) -> dict:
    """Verify state reproduces G:\\rime-snow-pinyin\\snow_liandao_common.yaml on all 1,407 toned syllables."""
    text = yaml_path.read_text(encoding="utf8")
    # Parse xform rules in order (only simple literal/regex rules in jiandao_toned_algebra)
    rules = []
    for line in text.splitlines():
        m = re.match(r"\s*-\s*(erase|xform|xlit)/([^/]+)/([^/]*)/", line)
        if m:
            rules.append((m.group(1), m.group(2), m.group(3)))

    def apply_algebra(syl: str) -> str:
        s = syl
        for op, pat, rep in rules:
            if op == "erase":
                if re.search(pat, s):
                    return ""
            elif op == "xform":
                rep_py = re.sub(r"\$(\d+)", r"\\\1", rep)
                s = re.sub(pat, rep_py, s)
            elif op == "xlit":
                tbl = str.maketrans(pat, rep)
                s = s.translate(tbl)
        return s

    toned = space.to_toned_codes(state)
    checked = 0
    mismatches = []
    for py_idx, codes in enumerate(toned):
        py = space.fixture["pinyin"][py_idx]
        for t_idx, code in enumerate(codes):
            if not code:
                continue
            checked += 1
            got = apply_algebra(f"{py}{t_idx + 1}").upper()
            if got != code:
                mismatches.append((f"{py}{t_idx + 1}", code, got))
    return {"checked": checked, "mismatches": len(mismatches), "samples": mismatches[:5]}


def format_layout_table(space: Toned2121Space, state: dict) -> str:
    lines = []
    moved = [
        f"{a['name']}->{k}"
        for a, k in zip(space.atoms, state["firstKeys"])
        if k != a["baselineKey"] or len(a["initial"]) != 1 or a["initial"] == "_"
    ]
    lines.append("First(non-base/special): " + ", ".join(moved))
    g_count = len(state["groupKeys"][0])
    for g in range(g_count):
        rts = [space.roots[i] for i, pg in enumerate(state["partition"]) if pg == g]
        triple = "".join(state["groupKeys"][r][g] for r in range(3))
        tags = [
            fam
            for fam, cols in COLUMN_FAMILIES.items()
            if tuple(triple) in cols
        ]
        tag_str = f" [{','.join(tags)}]" if tags else ""
        lines.append(f"  g{g:02d} {triple}{tag_str:18s}: {' '.join(rts)}")
    return "\n".join(lines)


if __name__ == "__main__":
    space = Toned2121Space()
    ev = ExactV52Evaluator()
    base_state = load_7e_baseline()
    rime_check = verify_rime_liandao_match(
        space, base_state, Path(r"G:\rime-snow-pinyin\snow_liandao_common.yaml")
    )
    print("Rime snow_liandao_common.yaml check:", rime_check)
    assert rime_check["mismatches"] == 0, rime_check

    base_metrics = ev.evaluate(space, base_state)
    swap11_state = apply_row_maps(base_state, SWAP11_ROW_MAPS)
    swap11_metrics = ev.evaluate(space, swap11_state)

    print("\n=== Baseline: 冰雪莲道 (CR-REF-7e650f7a4c) ===")
    print(format_layout_table(space, base_state))
    print(
        json.dumps(
            {k: v for k, v in base_metrics.items() if k != "tracks"},
            indent=2,
            ensure_ascii=False,
        )
    )

    print("\n=== Reference Seed: layout-swap-11keys.png ===")
    print(format_layout_table(space, swap11_state))
    print(
        json.dumps(
            {k: v for k, v in swap11_metrics.items() if k != "tracks"},
            indent=2,
            ensure_ascii=False,
        )
    )
    for fam in COLUMN_FAMILIES:
        print(
            f"  family={fam}: base={len(space.column_matches(base_state, fam))}, "
            f"swap11={len(space.column_matches(swap11_state, fam))}"
        )

    # Report merge graph independent set counts for 7e650f7a4c
    adj = [set() for _ in range(10)]
    for r in range(3):
        for i in range(10):
            for j in range(i + 1, 10):
                if base_state["groupKeys"][r][i] == base_state["groupKeys"][r][j]:
                    adj[i].add(j)
                    adj[j].add(i)
    ind4 = [
        c
        for c in itertools.combinations(range(10), 4)
        if all(y not in adj[x] for x, y in itertools.combinations(c, 2))
    ]
    ind5 = [
        c
        for c in itertools.combinations(range(10), 5)
        if all(y not in adj[x] for x, y in itertools.combinations(c, 2))
    ]
    print(
        f"\n7e merge-graph independent sets: ind4={len(ind4)} (ordered={len(ind4)*24}, x288={len(ind4)*24*288:,}), "
        f"ind5={len(ind5)} (ordered={len(ind5)*120}, x12={len(ind5)*120*12:,})"
    )

    # Save Stage 0 calibration snapshot
    out_path = ROOT / "research/notes/2026-11-30-samecol-2121-stage0-calibration.json"
    out_path.write_text(
        json.dumps(
            {
                "version": "samecol-2121-stage0-calibration-v1",
                "templateSha256": sha256_file(ev.template_path),
                "motorSha256": sha256_file(ev.motor_path),
                "errorProfileSha256": sha256_file(ev.error_path),
                "rimeLiandaoMatch": rime_check,
                "baseline": {
                    "id": "CR-REF-7e650f7a4c",
                    "key": space.state_key(base_state),
                    "state": base_state,
                    "metrics": base_metrics,
                },
                "swap11Seed": {
                    "id": "layout-swap-11keys",
                    "key": space.state_key(swap11_state),
                    "state": swap11_state,
                    "metrics": swap11_metrics,
                },
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf8",
    )
    print("Wrote", out_path)
