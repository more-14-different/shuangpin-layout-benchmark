"""RTX 3070 CUDA GPU exhaustive same-column relabeling + Fast OpenMP C++ exact re-scorer.

Stage 1 architecture:
  1. For any fixed 21x21 toned codebook/collision structure, CUDA GPU builds exact unary
     (character) and quadratic (word2) motor+block-error QAP tables over all 149 within-row
     key slots and exhaustively scores ALL valid same-column within-row permutations
     (e.g. 331,776 for wsx4, 331,776 for wsz4, 23,040 for vsplit5) in milliseconds.
  2. Because word2 and word4 share pool 3, within-row rhyme relabeling can shift word2<->word4
     cross-collisions by ~0.005-0.05 CKT. Therefore the GPU Top-K shortlist is re-scored with
     the exact compiled OpenMP C++ full-competition scorer (machine-epsilon < 1e-12 exactness).
"""
from __future__ import annotations

import copy
import ctypes
import gzip
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import numba
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from enumerate_f19_v52_policies import KINDS, motor_cost
from f19_v52_ergonomics import FINGER
from samecol_2121_common import (
    COLUMN_FAMILIES,
    ExactV52Evaluator,
    SWAP11_ROW_MAPS,
    TONE_REGIONS,
    Toned2121Space,
    format_layout_table,
    load_7e_baseline,
)

REGION_KEYS_FLAT = "".join(TONE_REGIONS)  # 21 chars: QWERTYP SDFGHJKL ZXCBNM
REG_STARTS = (0, 7, 15)
REG_LENS = (7, 8, 6)
PHYS_TO_SLOT = np.full(30, -1, dtype=np.int32)
for _i, _ch in enumerate(REGION_KEYS_FLAT):
    PHYS_TO_SLOT[ord(_ch) - 65] = _i
FINGER_ARR = np.array(
    [0, 3, 2, 2, 2, 3, 3, 6, 7, 6, 7, 8, 6, 6, 8, 9, 0, 3, 1, 3, 6, 3, 1, 1, 6, 0, -1, -1, -1, -1],
    dtype=np.int64,
)

CPU_METRIC_NAMES = (
    "cktV52",
    "doubledV52",
    "pinky",
    "rightPinky",
    "maxFinger",
    "sameFingerOther",
    "sameFingerMean",
    "homeS2",
    "homeFloor",
    "indexTYBPeak",
    "effChar",
    "effWord2",
    "effWord3",
    "effWord4",
)


def set_below_normal_priority():
    """Keep host CPU responsive during background search."""
    if os.name == "nt":
        try:
            k32 = ctypes.windll.kernel32
            handle = k32.GetCurrentProcess()
            k32.SetPriorityClass(handle, 0x00004000)  # BELOW_NORMAL_PRIORITY_CLASS
        except Exception:
            pass


class FastCpuV52Scorer:
    """Exact compiled C++ OpenMP full-competition CKT v5.2 + ergonomics batch scorer."""

    def __init__(self, evaluator: ExactV52Evaluator, max_threads: int = 6, dll_path: Path | None = None):
        self.ev = evaluator
        self.max_threads = max_threads
        if dll_path is None:
            dll_path = ROOT / "research/.cache/samecol-2121/samecol_fast_cpu.dll"
        if not dll_path.exists():
            raise FileNotFoundError(f"Missing compiled CPU DLL: {dll_path}")
        self.lib = ctypes.CDLL(str(dll_path))
        fp = ctypes.POINTER(ctypes.c_float)
        dp = ctypes.POINTER(ctypes.c_double)
        ip = ctypes.POINTER(ctypes.c_int32)
        self.lib.cpu_v52_init.argtypes = [ip, ctypes.c_int] + [fp] * 12 + [dp, dp, ctypes.c_int]
        self.lib.cpu_v52_init.restype = ctypes.c_int
        self.lib.cpu_v52_eval_batch.argtypes = [ip, ctypes.c_int, ctypes.c_int, ctypes.c_int, dp]
        self.lib.cpu_v52_eval_batch.restype = ctypes.c_int
        self.lib.cpu_v52_shutdown.argtypes = []
        self.lib.cpu_v52_shutdown.restype = None

        rows = np.ascontiguousarray(evaluator.rows, dtype=np.int32)
        f32 = [np.ascontiguousarray(a, dtype=np.float32) for a in evaluator.motor] + [
            np.ascontiguousarray(a, dtype=np.float32) for a in evaluator.errors
        ]
        rm = np.ascontiguousarray(evaluator.ref_v52[:, 0], dtype=np.float64)
        rc = np.ascontiguousarray(evaluator.ref_v52[:, 1], dtype=np.float64)
        rc_init = self.lib.cpu_v52_init(
            rows.ctypes.data_as(ip),
            len(rows),
            *[a.ctypes.data_as(fp) for a in f32],
            rm.ctypes.data_as(dp),
            rc.ctypes.data_as(dp),
            max_threads,
        )
        if rc_init != 0:
            raise RuntimeError(f"cpu_v52_init failed: {rc_init}")

    def eval_phys_batch(
        self, phys_batch: np.ndarray, n_threads: int | None = None, shared_first_keys: bool = False
    ) -> np.ndarray:
        arr = np.ascontiguousarray(phys_batch, dtype=np.int32)
        if arr.ndim == 1:
            arr = arr.reshape(1, 80)
        n = len(arr)
        out = np.empty((n, 14), dtype=np.float64)
        t = self.max_threads if n_threads is None else min(n_threads, self.max_threads)
        rc = self.lib.cpu_v52_eval_batch(
            arr.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
            n,
            t,
            1 if shared_first_keys else 0,
            out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        )
        if rc != 0:
            raise RuntimeError(f"cpu_v52_eval_batch failed: {rc}")
        return out

    def eval_states(
        self, space: Toned2121Space, states: list[dict], shared_first_keys: bool = False
    ) -> list[dict]:
        if not states:
            return []
        batch = np.vstack([space.physical_80(s).astype(np.int32) for s in states])
        raw = self.eval_phys_batch(batch, shared_first_keys=shared_first_keys)
        return [dict(zip(CPU_METRIC_NAMES, row.tolist())) for row in raw]

    def close(self):
        self.lib.cpu_v52_shutdown()


class ScoreScalarsC(ctypes.Structure):
    _fields_ = [
        ("w_char", ctypes.c_double),
        ("w_w2", ctypes.c_double),
        ("cog_char", ctypes.c_double),
        ("cog_w2", ctypes.c_double),
        ("ref_eff_char", ctypes.c_double),
        ("ref_eff_w2", ctypes.c_double),
        ("ref_dbl_char", ctypes.c_double),
        ("ref_dbl_w2", ctypes.c_double),
        ("sum4_const_1", ctypes.c_double),
        ("sum4_const_2", ctypes.c_double),
        ("char_trans_denom", ctypes.c_double),
        ("base_pinky_w34", ctypes.c_double),
        ("base_rpinky_w34", ctypes.c_double),
        ("base_maxfinger_w34", ctypes.c_double),
        ("char_hits", ctypes.c_double),
        ("w2_hits", ctypes.c_double),
        ("char_finger_fixed", ctypes.c_double * 10),
        ("w2_finger_fixed", ctypes.c_double * 10),
        ("char_lpinky_fixed", ctypes.c_double),
        ("char_rpinky_fixed", ctypes.c_double),
        ("w2_lpinky_fixed", ctypes.c_double),
        ("w2_rpinky_fixed", ctypes.c_double),
        ("char_slot_hits", ctypes.c_double * 21),
        ("w2_slot_hits", ctypes.c_double * 21),
    ]


@numba.njit(nogil=True)
def _resolve_for_qap(rows, physical, orders, motor, errors, phys_to_slot, fingers):
    bc = np.zeros(1048576, np.int64)
    bn = np.zeros(1048576, np.int32)
    totals = np.zeros((4, 10), np.float64)
    weights = np.zeros(4, np.float64)
    loads = np.zeros((4, 30), np.float64)
    char_trans_denom = 0.0

    char_f_fixed = np.zeros(10, np.float64)
    w2_f_fixed = np.zeros(10, np.float64)
    char_lp_fixed = 0.0
    char_rp_fixed = 0.0
    w2_lp_fixed = 0.0
    w2_rp_fixed = 0.0
    char_slot_hits = np.zeros(21, np.float64)
    w2_slot_hits = np.zeros(21, np.float64)

    c_u8 = np.zeros((8192, 5), np.uint8)
    c_w = np.zeros(8192, np.float64)
    c_n = 0

    w_u8 = np.zeros((140000, 7), np.uint8)
    w_w = np.zeros(140000, np.float64)
    w_n = 0

    idx = np.zeros(6, np.int64)
    for r_i in range(len(rows)):
        row = rows[r_i]
        kind, weight, base_len = row[0], row[1], row[2]
        for j in range(base_len):
            idx[j] = physical[row[3 + j]]
        aux_len = 3 if kind == 2 else 2
        for j in range(aux_len):
            idx[base_len + j] = row[7 + orders[kind, j]]
        pool = 1 if kind == 0 else (2 if kind == 2 else 3)
        packed = pool
        for j in range(base_len + aux_len):
            packed = packed * 32 + idx[j]
            if j + 1 >= base_len:
                slot = ((packed * 2654435761) ^ (packed >> 12)) & 1048575
                while bc[slot] != 0 and bc[slot] != packed:
                    slot = (slot + 1) & 1048575
                bc[slot] = packed
                bn[slot] += 1
                rank = bn[slot]
                if rank == 1 or j + 1 == base_len + aux_len:
                    break
        length = j + 1
        aux = length - base_len
        weights[kind] += weight
        totals[kind, 1] += weight * (aux >= 1)
        totals[kind, 2] += weight * (aux >= 2)
        totals[kind, 3] += weight * (aux >= 3)
        totals[kind, 4] += weight * (rank > 1)
        totals[kind, 5] += weight * (rank - 1)
        totals[kind, 6] += weight * ((rank - 1) // 6)
        totals[kind, 7] += weight * length

        if kind == 0:
            char_trans_denom += weight * (length - 1)
            r1 = phys_to_slot[idx[1]]
            c_u8[c_n, 0] = idx[0]
            c_u8[c_n, 1] = r1
            c_u8[c_n, 2] = idx[2] if length >= 3 else 0
            c_u8[c_n, 3] = idx[3] if length >= 4 else 0
            c_u8[c_n, 4] = length
            c_w[c_n] = weight
            c_n += 1
            char_slot_hits[r1] += weight
            for pos in range(length):
                if pos == 1:
                    continue
                k = idx[pos]
                char_f_fixed[fingers[k]] += weight
                if k == 16 or k == 0 or k == 25:
                    char_lp_fixed += weight
                if k == 15:
                    char_rp_fixed += weight
        elif kind == 1:
            r1 = phys_to_slot[idx[1]]
            r2 = phys_to_slot[idx[3]]
            w_u8[w_n, 0] = idx[0]
            w_u8[w_n, 1] = r1
            w_u8[w_n, 2] = idx[2]
            w_u8[w_n, 3] = r2
            w_u8[w_n, 4] = idx[4] if length >= 5 else 0
            w_u8[w_n, 5] = idx[5] if length >= 6 else 0
            w_u8[w_n, 6] = length
            w_w[w_n] = weight
            w_n += 1
            w2_slot_hits[r1] += weight
            w2_slot_hits[r2] += weight
            for pos in range(length):
                if pos == 1 or pos == 3:
                    continue
                k = idx[pos]
                w2_f_fixed[fingers[k]] += weight
                if k == 16 or k == 0 or k == 25:
                    w2_lp_fixed += weight
                if k == 15:
                    w2_rp_fixed += weight
        else:
            totals[kind, 0] += weight * motor_cost(idx, length, motor, errors)
            for pos in range(length):
                k = idx[pos]
                if k == 16 or k == 0 or k == 25:
                    totals[kind, 8] += weight
                if k == 15:
                    totals[kind, 9] += weight
                loads[kind, k] += weight

    return (
        totals,
        weights,
        loads,
        char_trans_denom,
        char_f_fixed,
        w2_f_fixed,
        char_lp_fixed,
        char_rp_fixed,
        w2_lp_fixed,
        w2_rp_fixed,
        char_slot_hits,
        w2_slot_hits,
        c_u8[:c_n],
        c_w[:c_n],
        w_u8[:w_n],
        w_w[:w_n],
    )


def gpu_wait_friendly(max_temp: int = 75, min_free_mb: int = 1024):
    while True:
        try:
            raw = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=temperature.gpu,memory.free",
                    "--format=csv,noheader,nounits",
                ],
                text=True,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                timeout=10,
            )
            temp, free = [float(x.strip()) for x in raw.strip().splitlines()[0].split(",")]
            if temp < max_temp and free >= min_free_mb:
                return {"temp": temp, "freeMiB": free}
            time.sleep(2.0)
        except Exception:
            return {}


class GpuQapRelabeler:
    def __init__(self, evaluator: ExactV52Evaluator, dll_path: Path | None = None):
        self.ev = evaluator
        if dll_path is None:
            dll_path = ROOT / "research/.cache/samecol-2121/samecol_gpu_qap.dll"
        if not dll_path.exists():
            raise FileNotFoundError(f"Missing compiled GPU DLL: {dll_path}")
        self.lib = ctypes.CDLL(str(dll_path))
        fp = ctypes.POINTER(ctypes.c_float)
        self.lib.gpu_qap_init.argtypes = [fp] * 12
        self.lib.gpu_qap_init.restype = ctypes.c_int
        self.lib.gpu_qap_prepare.argtypes = [
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_int),
        ]
        self.lib.gpu_qap_prepare.restype = ctypes.c_int
        self.lib.gpu_qap_score_batch.argtypes = [
            ctypes.POINTER(ctypes.c_uint8),
            ctypes.c_int,
            ctypes.POINTER(ScoreScalarsC),
            ctypes.POINTER(ctypes.c_double),
        ]
        self.lib.gpu_qap_score_batch.restype = ctypes.c_int
        self.lib.gpu_qap_shutdown.argtypes = []
        self.lib.gpu_qap_shutdown.restype = None

        self._f32_keep = [np.ascontiguousarray(a, dtype=np.float32) for a in self.ev.motor] + [
            np.ascontiguousarray(a, dtype=np.float32) for a in self.ev.errors
        ]
        ptrs = [a.ctypes.data_as(fp) for a in self._f32_keep]
        rc = self.lib.gpu_qap_init(*ptrs)
        if rc != 0:
            raise RuntimeError(f"gpu_qap_init failed with {rc}")

    def close(self):
        self.lib.gpu_qap_shutdown()

    def prepare(self, space: Toned2121Space, state: dict) -> ScoreScalarsC:
        phys = space.physical_80(state)
        (
            totals,
            weights,
            loads,
            char_trans_denom,
            char_f_fixed,
            w2_f_fixed,
            char_lp_fixed,
            char_rp_fixed,
            w2_lp_fixed,
            w2_rp_fixed,
            char_slot_hits,
            w2_slot_hits,
            c_u8,
            c_w,
            w_u8,
            w_w,
        ) = _resolve_for_qap(
            self.ev.rows, phys, self.ev.orders, self.ev.motor, self.ev.errors, PHYS_TO_SLOT, FINGER_ARR
        )

        char_dtype = np.dtype(
            [
                ("f1", "u1"),
                ("r1", "u1"),
                ("a1", "u1"),
                ("a2", "u1"),
                ("len", "u1"),
                ("p0", "u1"),
                ("p1", "u1"),
                ("p2", "u1"),
                ("weight", "<f8"),
            ],
            align=True,
        )
        c_arr = np.zeros(len(c_w), dtype=char_dtype)
        c_arr["f1"] = c_u8[:, 0]
        c_arr["r1"] = c_u8[:, 1]
        c_arr["a1"] = c_u8[:, 2]
        c_arr["a2"] = c_u8[:, 3]
        c_arr["len"] = c_u8[:, 4]
        c_arr["weight"] = c_w

        b_id = w_u8[:, 1].astype(np.int32) * 21 + w_u8[:, 3].astype(np.int32)
        order = np.argsort(b_id, kind="mergesort")
        w_u8_s = w_u8[order]
        w_w_s = w_w[order]
        b_cnt = np.bincount(b_id, minlength=441).astype(np.int32)
        b_off = np.zeros(442, dtype=np.int32)
        b_off[1:] = np.cumsum(b_cnt)

        w2_dtype = np.dtype(
            [
                ("f1", "u1"),
                ("r1", "u1"),
                ("f2", "u1"),
                ("r2", "u1"),
                ("a1", "u1"),
                ("a2", "u1"),
                ("len", "u1"),
                ("p0", "u1"),
                ("weight", "<f8"),
            ],
            align=True,
        )
        w_arr = np.zeros(len(w_w_s), dtype=w2_dtype)
        w_arr["f1"] = w_u8_s[:, 0]
        w_arr["r1"] = w_u8_s[:, 1]
        w_arr["f2"] = w_u8_s[:, 2]
        w_arr["r2"] = w_u8_s[:, 3]
        w_arr["a1"] = w_u8_s[:, 4]
        w_arr["a2"] = w_u8_s[:, 5]
        w_arr["len"] = w_u8_s[:, 6]
        w_arr["weight"] = w_w_s

        rc = self.lib.gpu_qap_prepare(
            c_arr.ctypes.data_as(ctypes.c_void_p),
            len(c_arr),
            w_arr.ctypes.data_as(ctypes.c_void_p),
            len(w_arr),
            b_off.ctypes.data_as(ctypes.POINTER(ctypes.c_int)),
            b_cnt.ctypes.data_as(ctypes.POINTER(ctypes.c_int)),
        )
        if rc < 0:
            raise RuntimeError(f"gpu_qap_prepare failed: {rc}")

        v = totals / weights[:, None]
        cog = 300 * v[:, 1:4].sum(axis=1) + 600 * v[:, 4] + 50 * v[:, 5] + 300 * v[:, 6]
        ref = self.ev.ref_v52
        ref_eff = ref[:, 0] + ref[:, 1]
        ref_dbl = ref[:, 0] + 2 * ref[:, 1]
        sum4_1 = float(
            ((v[2, 0] + cog[2]) / ref_eff[2]) ** 4 + ((v[3, 0] + cog[3]) / ref_eff[3]) ** 4
        )
        sum4_2 = float(
            ((v[2, 0] + 2 * cog[2]) / ref_dbl[2]) ** 4 + ((v[3, 0] + 2 * cog[3]) / ref_dbl[3]) ** 4
        )

        base_pinky_w34 = float(max(totals[2, 8] / totals[2, 7], totals[3, 8] / totals[3, 7]))
        base_rpinky_w34 = float(max(totals[2, 9] / totals[2, 7], totals[3, 9] / totals[3, 7]))
        maxf_w34 = 0.0
        for kind_i in (2, 3):
            f_arr = np.zeros(10, np.float64)
            for k_ch, fi in FINGER.items():
                f_arr[fi] += loads[kind_i, ord(k_ch) - 65]
            maxf_w34 = max(maxf_w34, float(np.max(f_arr / loads[kind_i].sum())))

        sc = ScoreScalarsC()
        sc.w_char = float(weights[0])
        sc.w_w2 = float(weights[1])
        sc.cog_char = float(cog[0])
        sc.cog_w2 = float(cog[1])
        sc.ref_eff_char = float(ref_eff[0])
        sc.ref_eff_w2 = float(ref_eff[1])
        sc.ref_dbl_char = float(ref_dbl[0])
        sc.ref_dbl_w2 = float(ref_dbl[1])
        sc.sum4_const_1 = sum4_1
        sc.sum4_const_2 = sum4_2
        sc.char_trans_denom = float(char_trans_denom)
        sc.base_pinky_w34 = base_pinky_w34
        sc.base_rpinky_w34 = base_rpinky_w34
        sc.base_maxfinger_w34 = maxf_w34
        sc.char_hits = float(totals[0, 7])
        sc.w2_hits = float(totals[1, 7])
        for f in range(10):
            sc.char_finger_fixed[f] = float(char_f_fixed[f])
            sc.w2_finger_fixed[f] = float(w2_f_fixed[f])
        sc.char_lpinky_fixed = float(char_lp_fixed)
        sc.char_rpinky_fixed = float(char_rp_fixed)
        sc.w2_lpinky_fixed = float(w2_lp_fixed)
        sc.w2_rpinky_fixed = float(w2_rp_fixed)
        for s_i in range(21):
            sc.char_slot_hits[s_i] = float(char_slot_hits[s_i])
            sc.w2_slot_hits[s_i] = float(w2_slot_hits[s_i])
        return sc

    def score_perms(self, perms: np.ndarray, scalars: ScoreScalarsC, chunk: int = 65536) -> np.ndarray:
        perms = np.ascontiguousarray(perms, dtype=np.uint8)
        n = len(perms)
        out = np.empty((n, 6), dtype=np.float64)
        for start in range(0, n, chunk):
            stop = min(start + chunk, n)
            sub_p = perms[start:stop]
            sub_o = out[start:stop]
            rc = self.lib.gpu_qap_score_batch(
                sub_p.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
                stop - start,
                ctypes.byref(scalars),
                sub_o.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
            )
            if rc != 0:
                raise RuntimeError(f"gpu_qap_score_batch failed: {rc}")
        return out


def apply_perm_to_state(state: dict, perm: np.ndarray) -> dict:
    s = copy.deepcopy(state)
    for r in range(3):
        reg = TONE_REGIONS[r]
        base = REG_STARTS[r]
        mp = {reg[i]: reg[int(perm[base + i])] for i in range(len(reg))}
        s["groupKeys"][r] = [mp[k] for k in s["groupKeys"][r]]
    return s


def enumerate_family_perms(state: dict, family: str) -> np.ndarray:
    cols = COLUMN_FAMILIES[family]
    k_cols = len(cols)
    gk = state["groupKeys"]
    g_count = len(gk[0])
    if g_count < k_cols:
        return np.zeros((0, 21), dtype=np.uint8)

    adj = [0] * g_count
    for r in range(3):
        for i in range(g_count):
            for j in range(i + 1, g_count):
                if gk[r][i] == gk[r][j]:
                    adj[i] |= 1 << j
                    adj[j] |= 1 << i

    ind_sets = []
    for comb in itertools.combinations(range(g_count), k_cols):
        ok = True
        for i in range(k_cols):
            for j in range(i + 1, k_cols):
                if adj[comb[i]] & (1 << comb[j]):
                    ok = False
                    break
            if not ok:
                break
        if ok:
            ind_sets.append(comb)

    if not ind_sets:
        return np.zeros((0, 21), dtype=np.uint8)

    used_loc = [{TONE_REGIONS[r].index(k) for k in gk[r]} for r in range(3)]
    col_targets = [[TONE_REGIONS[r].index(c[r]) for c in cols] for r in range(3)]
    rem_targets = [[i for i in range(REG_LENS[r]) if i not in col_targets[r]] for r in range(3)]

    blocks = []
    for comb in ind_sets:
        for ordered in itertools.permutations(comb):
            row_choices = []
            for r in range(3):
                old_col_locs = [TONE_REGIONS[r].index(gk[r][g]) for g in ordered]
                old_rem_used = [i for i in range(REG_LENS[r]) if i not in old_col_locs and i in used_loc[r]]
                old_rem_unused = [i for i in range(REG_LENS[r]) if i not in old_col_locs and i not in used_loc[r]]
                targs = rem_targets[r]
                n_used = len(old_rem_used)
                r_arr = []
                for chosen in itertools.permutations(targs, n_used):
                    row_p = [0] * REG_LENS[r]
                    for ol, nt in zip(old_col_locs, col_targets[r]):
                        row_p[ol] = nt
                    for ol, nt in zip(old_rem_used, chosen):
                        row_p[ol] = nt
                    if old_rem_unused:
                        leftover = [t for t in targs if t not in chosen]
                        for ol, nt in zip(old_rem_unused, leftover):
                            row_p[ol] = nt
                    r_arr.append(row_p)
                row_choices.append(np.array(r_arr, dtype=np.uint8))

            n0, n1, n2 = len(row_choices[0]), len(row_choices[1]), len(row_choices[2])
            tot = n0 * n1 * n2
            blk = np.empty((tot, 21), dtype=np.uint8)
            blk[:, 0:7] = np.repeat(row_choices[0], n1 * n2, axis=0)
            blk[:, 7:15] = np.tile(np.repeat(row_choices[1], n2, axis=0), (n0, 1))
            blk[:, 15:21] = np.tile(row_choices[2], (n0 * n1, 1))
            blocks.append(blk)

    return np.vstack(blocks)


def solve_state_gpu_then_exact(
    gpu: GpuQapRelabeler,
    cpu: FastCpuV52Scorer,
    space: Toned2121Space,
    state: dict,
    families: tuple[str, ...] = ("wsx4", "wsz4", "vsplit5"),
    limits: dict | None = None,
    topk_ckt: int = 256,
    topk_strict: int = 64,
) -> dict:
    """Exhaustively score all same-column relabelings on GPU QAP, then exact-rescore Top-K on C++."""
    sc = gpu.prepare(space, state)
    out = {}
    for fam in families:
        t0 = time.perf_counter()
        perms = enumerate_family_perms(state, fam)
        n_total = len(perms)
        if n_total == 0:
            out[fam] = {"count": 0, "elapsed": 0.0, "bestCkt": None, "bestStrictCkt": None}
            continue
        qap = gpu.score_perms(perms, sc)
        t_gpu = time.perf_counter() - t0

        # Select union of Top-K by QAP cktV52, doubledV52, and strict-ergonomic cktV52
        pick_set = set()
        k1 = min(topk_ckt, n_total)
        top_c = np.argpartition(qap[:, 0], k1 - 1)[:k1] if k1 < n_total else np.arange(n_total)
        pick_set.update(top_c.tolist())
        k2 = min(max(32, topk_ckt // 4), n_total)
        top_d = np.argpartition(qap[:, 1], k2 - 1)[:k2] if k2 < n_total else np.arange(n_total)
        pick_set.update(top_d.tolist())
        if limits is not None:
            m_strict = (
                (qap[:, 2] <= limits["pinky"] + 0.004)
                & (qap[:, 3] <= limits["rightPinky"] + 0.004)
                & (qap[:, 4] <= limits["maxFinger"] + 0.006)
                & (qap[:, 5] <= limits["sameFingerOther"] + 1e-12)
            )
            if np.any(m_strict):
                s_idx = np.flatnonzero(m_strict)
                ks = min(topk_strict, len(s_idx))
                sub = (
                    s_idx[np.argpartition(qap[s_idx, 0], ks - 1)[:ks]]
                    if ks < len(s_idx)
                    else s_idx
                )
                pick_set.update(sub.tolist())

        picked_indices = sorted(pick_set)
        cand_states = [apply_perm_to_state(state, perms[i]) for i in picked_indices]
        exact_list = cpu.eval_states(space, cand_states, shared_first_keys=True)

        best_i = min(range(len(exact_list)), key=lambda i: exact_list[i]["cktV52"])
        best_dbl_i = min(range(len(exact_list)), key=lambda i: exact_list[i]["doubledV52"])

        def pack_hit(local_i: int) -> dict:
            gi = picked_indices[local_i]
            return {
                "perm": perms[gi].tolist(),
                "qapCktV52": float(qap[gi, 0]),
                "state": cand_states[local_i],
                "metrics": exact_list[local_i],
            }

        best_strict = None
        if limits is not None:
            strict_cands = [
                i
                for i, m in enumerate(exact_list)
                if m["pinky"] <= limits["pinky"] + 1e-12
                and m["rightPinky"] <= limits["rightPinky"] + 1e-12
                and m["maxFinger"] <= limits["maxFinger"] + 1e-12
                and m["sameFingerOther"] <= limits["sameFingerOther"] + 1e-12
            ]
            if strict_cands:
                si = min(strict_cands, key=lambda i: exact_list[i]["cktV52"])
                best_strict = pack_hit(si)

        out[fam] = {
            "count": int(n_total),
            "exactRescored": len(picked_indices),
            "gpuSeconds": t_gpu,
            "elapsed": time.perf_counter() - t0,
            "bestQapSurrogate": float(np.min(qap[:, 0])),
            "bestCkt": pack_hit(best_i),
            "bestDoubled": pack_hit(best_dbl_i),
            "bestStrictCkt": best_strict,
        }
    return out


def load_historical_seed_pool(space: Toned2121Space) -> list[dict]:
    seeds_by_key: dict[str, dict] = {}

    def add_seed(label: str, state: dict, source: str):
        st = space.canonicalize_groups(state)
        m = space.memory(st)
        if not m or m["m"] > 21 or m["guard"] > 24:
            return
        k = space.state_key(st)
        if k not in seeds_by_key:
            seeds_by_key[k] = {"key": k, "label": label, "source": source, "state": st, "mem": m}

    for rel in [
        "research/notes/2026-11-19-7e-carrier-root-candidates.json",
        "research/notes/2026-11-19-7e-refinement-candidates.json",
        "research/notes/2026-11-19-9f-refinement-candidates.json",
        "research/config/cr-frontier-finalists.json",
    ]:
        p = ROOT / rel
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf8"))
        if "baseline" in d and "state" in d["baseline"]:
            add_seed(d["baseline"].get("label", "baseline"), d["baseline"]["state"], rel)
        for item in d.get("layouts", []):
            if "state" in item:
                add_seed(item.get("id", item.get("role", "layout")), item["state"], rel)

    for rel in [
        "research/notes/2026-11-19-7e-carrier-root-scores.json.gz",
        "research/notes/2026-11-19-7e-refinement-scores.json.gz",
        "research/notes/2026-11-19-9f-refinement-scores.json.gz",
    ]:
        p = ROOT / rel
        if not p.exists():
            continue
        rows = json.loads(gzip.decompress(p.read_bytes()))
        cands = [
            r
            for r in rows.values()
            if isinstance(r, dict)
            and "state" in r
            and "metrics" in r
            and r["metrics"].get("m", 99) <= 21
            and r["metrics"].get("guard", 99) <= 24
            and "cktV52" in r["metrics"]
        ]
        cands.sort(key=lambda r: r["metrics"]["cktV52"])
        for r in cands[:400]:
            add_seed(r["key"][:10], r["state"], rel)

    def codebook_sig(st: dict) -> tuple:
        gk = st["groupKeys"]
        row_classes = []
        for r in range(3):
            seen = {}
            cls = []
            for k in gk[r]:
                if k not in seen:
                    seen[k] = len(seen)
                cls.append(seen[k])
            row_classes.append(tuple(cls))
        return (tuple(st["firstKeys"]), tuple(st["partition"]), tuple(row_classes))

    unique_classes = {}
    for item in seeds_by_key.values():
        sig = codebook_sig(item["state"])
        if sig not in unique_classes:
            unique_classes[sig] = item

    # Sort so 7e baseline comes first, then by lowest M / key
    pool = list(unique_classes.values())
    return pool


def run_stage1():
    set_below_normal_priority()
    space = Toned2121Space()
    ev = ExactV52Evaluator()
    gpu = GpuQapRelabeler(ev)
    cpu = FastCpuV52Scorer(ev, max_threads=6)
    try:
        base_state = load_7e_baseline()
        base_metrics = ev.evaluate(space, base_state)
        limits = {k: base_metrics[k] for k in ("pinky", "rightPinky", "maxFinger", "sameFingerOther")}
        print(
            f"Baseline 7e650f7a4c: cktV52={base_metrics['cktV52']:.9f}, dbl={base_metrics['doubledV52']:.9f}, "
            f"M={base_metrics['m']}/{base_metrics['guard']}, D={base_metrics['d']}, "
            f"lp={limits['pinky']*100:.2f}%, rp={limits['rightPinky']*100:.2f}%, "
            f"mf={limits['maxFinger']*100:.2f}%, sfb={limits['sameFingerOther']*100:.2f}%",
            flush=True,
        )

        # Part A: Exhaustive GPU + Top-1024 exact re-score on 7e650f7a4c itself
        print("\n=== Part A: 7e650f7a4c Exhaustive GPU Relabeling (Top-1024 exact re-score) ===", flush=True)
        res_7e = solve_state_gpu_then_exact(
            gpu, cpu, space, base_state, ("wsx4", "wsz4", "vsplit5"), limits, topk_ckt=1024, topk_strict=128
        )
        for fam, info in res_7e.items():
            m = info["bestCkt"]["metrics"]
            bs = info["bestStrictCkt"]
            print(
                f"  7e {fam:7s} ({info['count']:7,d} GPU in {info['gpuSeconds']:.3f}s + {info['exactRescored']} exact in {info['elapsed']:.2f}s): "
                f"cktV52={m['cktV52']:.6f} (delta={m['cktV52']-base_metrics['cktV52']:+.6f}) "
                f"dbl={m['doubledV52']:.6f} lp={m['pinky']*100:.2f}% rp={m['rightPinky']*100:.2f}% "
                f"mf={m['maxFinger']*100:.2f}% sfb={m['sameFingerOther']*100:.2f}%"
                + (f" | strict={bs['metrics']['cktV52']:.6f}" if bs else " | strict=NONE"),
                flush=True,
            )

        # Part B: Exhaustive GPU sweep over ALL unique historical M<=21 codebook classes!
        # First rank all classes quickly on GPU QAP (takes ~0.01s/class!), then exact-rescore top 40 classes!
        pool = load_historical_seed_pool(space)
        print(f"\n=== Part B: Sweeping {len(pool)} unique historical M<=21 codebook classes on GPU ===", flush=True)
        t_start = time.perf_counter()
        gpu_screen = []
        total_perms = sum(info["count"] for info in res_7e.values())
        for idx, item in enumerate(pool):
            if idx % 30 == 0:
                gpu_wait_friendly()
            sc = gpu.prepare(space, item["state"])
            fam_qap = {}
            for fam in ("wsx4", "wsz4", "vsplit5"):
                perms = enumerate_family_perms(item["state"], fam)
                if len(perms) == 0:
                    continue
                total_perms += len(perms)
                q = gpu.score_perms(perms, sc)
                fam_qap[fam] = float(np.min(q[:, 0]))
            if fam_qap:
                gpu_screen.append((min(fam_qap.values()), fam_qap, item))

        print(
            f"GPU screening finished: {len(pool)} classes, {total_perms:,d} total relabelings in {time.perf_counter()-t_start:.2f}s!",
            flush=True,
        )

        # Exact-rescore Top-25 classes per family (deduplicated)
        selected_keys = {}
        for fam in ("wsx4", "wsz4", "vsplit5"):
            ranked = sorted(
                [x for x in gpu_screen if fam in x[1]],
                key=lambda x: x[1][fam],
            )
            for _, _, item in ranked[:25]:
                selected_keys[item["key"]] = item

        print(f"Exact C++ re-scoring Top-{len(selected_keys)} promising historical classes...", flush=True)
        best_by_fam = {fam: None for fam in ("wsx4", "wsz4", "vsplit5")}
        best_strict_by_fam = {fam: None for fam in ("wsx4", "wsz4", "vsplit5")}
        for fam, info in res_7e.items():
            if info["bestCkt"]:
                best_by_fam[fam] = {"source": "7e650f7a4c", "mem": space.memory(base_state), **info["bestCkt"]}
            if info["bestStrictCkt"]:
                best_strict_by_fam[fam] = {"source": "7e650f7a4c", "mem": space.memory(base_state), **info["bestStrictCkt"]}

        for item in selected_keys.values():
            res = solve_state_gpu_then_exact(
                gpu, cpu, space, item["state"], ("wsx4", "wsz4", "vsplit5"), limits, topk_ckt=192, topk_strict=64
            )
            for fam, info in res.items():
                bc = info["bestCkt"]
                if bc and (best_by_fam[fam] is None or bc["metrics"]["cktV52"] < best_by_fam[fam]["metrics"]["cktV52"]):
                    best_by_fam[fam] = {"source": item["label"], "mem": item["mem"], **bc}
                bs = info["bestStrictCkt"]
                if bs and (
                    best_strict_by_fam[fam] is None
                    or bs["metrics"]["cktV52"] < best_strict_by_fam[fam]["metrics"]["cktV52"]
                ):
                    best_strict_by_fam[fam] = {"source": item["label"], "mem": item["mem"], **bs}

        print(f"\n=== Stage 1 Champions (M<=21, exact C++ verified) ===", flush=True)
        for fam in ("wsx4", "wsz4", "vsplit5"):
            b = best_by_fam[fam]
            if b:
                # Independent Numba cross-check
                numba_m = ev.evaluate(space, b["state"])
                assert abs(numba_m["cktV52"] - b["metrics"]["cktV52"]) < 1e-11
                assert space.satisfies_family(b["state"], fam)
                print(
                    f"  [BEST   {fam:7s}] cktV52={numba_m['cktV52']:.6f} (delta={numba_m['cktV52']-base_metrics['cktV52']:+.6f}) "
                    f"dbl={numba_m['doubledV52']:.6f} M={numba_m['m']}/{numba_m['guard']} D={numba_m['d']} "
                    f"lp={numba_m['pinky']*100:.2f}% rp={numba_m['rightPinky']*100:.2f}% mf={numba_m['maxFinger']*100:.2f}% "
                    f"sfb={numba_m['sameFingerOther']*100:.2f}% (src={b['source']})",
                    flush=True,
                )
                print(format_layout_table(space, b["state"]), flush=True)
            bs = best_strict_by_fam[fam]
            if bs:
                numba_s = ev.evaluate(space, bs["state"])
                assert abs(numba_s["cktV52"] - bs["metrics"]["cktV52"]) < 1e-11
                print(
                    f"  [STRICT {fam:7s}] cktV52={numba_s['cktV52']:.6f} (delta={numba_s['cktV52']-base_metrics['cktV52']:+.6f}) "
                    f"dbl={numba_s['doubledV52']:.6f} M={numba_s['m']}/{numba_s['guard']} D={numba_s['d']} (src={bs['source']})",
                    flush=True,
                )

        out_path = ROOT / "research/notes/2026-11-30-samecol-2121-stage1-gpu-exhaustive.json"
        out_path.write_text(
            json.dumps(
                {
                    "version": "samecol-2121-stage1-gpu-exhaustive-v1",
                    "baseline": {
                        "id": "CR-REF-7e650f7a4c",
                        "cktV52": base_metrics["cktV52"],
                        "doubledV52": base_metrics["doubledV52"],
                        "m": base_metrics["m"],
                        "guard": base_metrics["guard"],
                        "d": base_metrics["d"],
                    },
                    "totalRelabelingsEvaluated": total_perms,
                    "historicalM21Classes": len(pool),
                    "exactRescoredClasses": len(selected_keys),
                    "elapsedSeconds": time.perf_counter() - t_start,
                    "baseline7eExhaustive": {
                        fam: {
                            k: v
                            for k, v in info.items()
                            if k not in ("bestCkt", "bestDoubled", "bestStrictCkt")
                        }
                        | {
                            "bestCkt": info["bestCkt"],
                            "bestStrictCkt": info["bestStrictCkt"],
                        }
                        for fam, info in res_7e.items()
                    },
                    "bestM21ByFamily": best_by_fam,
                    "bestStrictM21ByFamily": best_strict_by_fam,
                },
                indent=2,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf8",
        )
        print("Wrote", out_path, flush=True)
    finally:
        gpu.close()
        cpu.close()


if __name__ == "__main__":
    run_stage1()
