"""Native OpenMP C++ exact 21x26 CKT v5.2 scorer and RTX 4060 CUDA QAP relabeler.

Automatically compiles and loads:
  - research/.cache/toned-2126-samecol/samecol_2126_fast_cpu.dll
  - research/.cache/toned-2126-samecol/samecol_2126_gpu_qap.dll
and verifies bit-exact parity (< 1e-12) against Stage 0 JS baseline.
"""
from __future__ import annotations

import base64
import copy
import ctypes
import itertools
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from samecol_2126_common import (
    COLUMN_FAMILIES,
    IDX_TO_KEY,
    KEY_TO_IDX,
    KINDS,
    MAIN_REPO,
    TONE_REGIONS,
    Toned2126Space,
)

CACHE_DIR = ROOT / "research/.cache/toned-2126-samecol"
CPU_SRC = ROOT / "tools/samecol_2126_fast_cpu.cpp"
GPU_SRC = ROOT / "tools/samecol_2126_gpu_qap.cu"
CPU_DLL = CACHE_DIR / "samecol_2126_fast_cpu.dll"
GPU_DLL = CACHE_DIR / "samecol_2126_gpu_qap.dll"

# Canonical slot order: Row0 (0..9), Row1 (10..18), Row2 (19..25)
SLOT_KEYS = "".join(TONE_REGIONS)
SLOT_REG_START = (0, 10, 19)
SLOT_REG_LEN = (10, 9, 7)
KEY_TO_SLOT = np.full(26, -1, dtype=np.int8)
for _s, _ch in enumerate(SLOT_KEYS):
    KEY_TO_SLOT[KEY_TO_IDX[_ch]] = _s

OUT_STRIDE = 24


def set_below_normal_priority() -> None:
    if sys.platform == "win32":
        try:
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, 0x00004000)  # BELOW_NORMAL_PRIORITY_CLASS
        except Exception:
            pass


def gpu_wait_friendly(max_temp: int = 80) -> None:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        temp = int(out.strip().splitlines()[0])
        if temp >= max_temp:
            time.sleep(2.0)
    except Exception:
        pass


def _find_vcvars64() -> Path | None:
    candidates = [
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\Community\VC\Auxiliary\Build\vcvars64.bat"),
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"),
        Path(r"C:\Program Files\Microsoft Visual Studio\2022\Professional\VC\Auxiliary\Build\vcvars64.bat"),
    ]
    for p in candidates:
        if p.exists():
            return p
    return None


def _run_vcvars_cmd(vcvars: Path, build_line: str) -> subprocess.CompletedProcess:
    bat = CACHE_DIR / "_build_tmp.bat"
    bat.write_text(f'@echo off\ncall "{vcvars}" >nul 2>&1\n{build_line}\n', encoding="utf8")
    return subprocess.run(["cmd.exe", "/c", str(bat)], capture_output=True, text=True)


def build_cpu_dll(force: bool = False) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not force and CPU_DLL.exists() and CPU_DLL.stat().st_mtime >= CPU_SRC.stat().st_mtime:
        return CPU_DLL
    cmd = ["g++", "-O3", "-fopenmp", "-shared", "-o", str(CPU_DLL), str(CPU_SRC)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0 and CPU_DLL.exists():
        return CPU_DLL
    vcvars = _find_vcvars64()
    if vcvars is not None:
        res2 = _run_vcvars_cmd(
            vcvars,
            f'cl /nologo /O2 /fp:precise /openmp /EHsc /LD "{CPU_SRC}" /Fe:"{CPU_DLL}"',
        )
        if res2.returncode == 0 and CPU_DLL.exists():
            return CPU_DLL
    raise RuntimeError(f"Failed to compile {CPU_SRC}:\n{res.stdout}\n{res.stderr}")


def build_gpu_dll(force: bool = False) -> Path:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not force and GPU_DLL.exists() and GPU_DLL.stat().st_mtime >= GPU_SRC.stat().st_mtime:
        return GPU_DLL
    vcvars = _find_vcvars64()
    if vcvars is None:
        raise RuntimeError("MSVC vcvars64.bat not found for nvcc compilation")
    # RTX 4060 Laptop is Ada Lovelace (sm_89)
    res = _run_vcvars_cmd(
        vcvars,
        f'nvcc -O3 -arch=sm_89 --shared -Xcompiler "/MD" -allow-unsupported-compiler '
        f'"{GPU_SRC}" -o "{GPU_DLL}"',
    )
    if res.returncode != 0 or not GPU_DLL.exists():
        raise RuntimeError(f"Failed to compile {GPU_SRC}:\n{res.stdout}\n{res.stderr}")
    return GPU_DLL


def _load_f32_tables(filename: Path, field: str) -> tuple[np.ndarray, ...]:
    source = json.loads(filename.read_text(encoding="utf8"))
    return tuple(
        np.ascontiguousarray(
            np.frombuffer(base64.b64decode(source[field][role]["base64"]), dtype="<f4"),
            dtype=np.float32,
        )
        for role in ["L2i1", "L3i1", "L3i2", "L4i1", "L4i2", "L4i3"]
    )


def _decode_metrics(row: np.ndarray) -> dict:
    return {
        "cktV52": float(row[0]),
        "doubleScoreV52": float(row[1]),
        "cktV51": float(row[2]),
        "leftPinkyPeak": float(row[3]),
        "rightPinkyPeak": float(row[4]),
        "minHome": float(row[5]),
        "maxFingerPeak": float(row[6]),
        "bothIndexPeak": float(row[7]),
        "charSFB": float(row[8]),
        "word2SFB": float(row[9]),
        "word3SFB": float(row[10]),
        "word4SFB": float(row[11]),
        "effectiveMsV52": {k: float(row[12 + i]) for i, k in enumerate(KINDS)},
        "motorUpperMsV52": {k: float(row[16 + i]) for i, k in enumerate(KINDS)},
        "leftPinkyByTrack": {k: float(row[20 + i]) for i, k in enumerate(KINDS)},
    }


class FastCpu2126Scorer:
    """OpenMP C++ exact 21x26 CKT v5.2 + doubleScore + v5.1 + ergonomics scorer."""

    def __init__(self, n_threads: int = 10):
        dll_path = build_cpu_dll()
        if sys.platform == "win32":
            os.add_dll_directory(str(dll_path.parent))
            gpp_bin = Path(r"e:\runtime\strawberry\c\bin")
            if gpp_bin.exists():
                os.add_dll_directory(str(gpp_bin))
        self.lib = ctypes.CDLL(str(dll_path))

        meta = json.loads((CACHE_DIR / "templates.json").read_text(encoding="utf8"))
        self.rows = np.ascontiguousarray(
            np.fromfile(CACHE_DIR / "templates.bin", dtype=np.int32).reshape(-1, 10)
        )
        self.n_rows = len(self.rows)
        self.n_chars = int(np.sum(self.rows[:, 0] == 0))
        self.n_w2 = int(np.sum(self.rows[:, 0] == 1))
        self.n_w3 = int(np.sum(self.rows[:, 0] == 2))

        self.motor = _load_f32_tables(MAIN_REPO / "tools/ckt_v4_upstream_role_tables.json", "tables")
        self.errors = _load_f32_tables(
            MAIN_REPO / "research/.cache/ckt-long-code-audit-20261118/error-profile-all-roles.json",
            "errorTables",
        )
        ref52 = meta["referenceV52"]
        ref51 = meta["referenceV51"]
        self.ref_v52_motor = np.ascontiguousarray(
            [ref52[k]["motorUpperMs"] for k in KINDS], dtype=np.float64
        )
        self.ref_v52_cog = np.ascontiguousarray(
            [ref52[k]["effectiveMs"] - ref52[k]["motorUpperMs"] for k in KINDS], dtype=np.float64
        )
        self.ref_v51_eff = np.ascontiguousarray(
            [ref51[k]["effectiveMs"] for k in KINDS], dtype=np.float64
        )

        f32p = ctypes.POINTER(ctypes.c_float)
        f64p = ctypes.POINTER(ctypes.c_double)
        i32p = ctypes.POINTER(ctypes.c_int32)
        u8p = ctypes.POINTER(ctypes.c_uint8)
        i8p = ctypes.POINTER(ctypes.c_int8)

        self.lib.cpu_init.argtypes = (
            [i32p, ctypes.c_int] + [f32p] * 12 + [f64p, f64p, f64p, ctypes.c_int]
        )
        self.lib.cpu_init.restype = ctypes.c_int

        self.lib.cpu_eval_batch.argtypes = [u8p, ctypes.c_int, f64p]
        self.lib.cpu_eval_batch.restype = ctypes.c_int

        self.lib.cpu_extract_qap_rows.argtypes = [
            u8p, i8p, u8p, f64p, u8p, f64p, u8p, f64p, f64p
        ]
        self.lib.cpu_extract_qap_rows.restype = ctypes.c_int

        rc = self.lib.cpu_init(
            self.rows.ctypes.data_as(i32p),
            self.n_rows,
            *(arr.ctypes.data_as(f32p) for arr in self.motor),
            *(arr.ctypes.data_as(f32p) for arr in self.errors),
            self.ref_v52_motor.ctypes.data_as(f64p),
            self.ref_v52_cog.ctypes.data_as(f64p),
            self.ref_v51_eff.ctypes.data_as(f64p),
            int(n_threads),
        )
        if rc != 0:
            raise RuntimeError(f"cpu_init failed: {rc}")

        # Reusable extraction buffers for QAP
        self._c_u8 = np.empty((self.n_chars, 8), dtype=np.uint8)
        self._c_w = np.empty(self.n_chars, dtype=np.float64)
        self._w2_u8 = np.empty((self.n_w2, 8), dtype=np.uint8)
        self._w2_w = np.empty(self.n_w2, dtype=np.float64)
        self._w3_u8 = np.empty((self.n_w3, 8), dtype=np.uint8)
        self._w3_w = np.empty(self.n_w3, dtype=np.float64)
        self._meta = np.empty(16, dtype=np.float64)

    def eval_codes_raw(self, codes_u8: np.ndarray) -> np.ndarray:
        """Evaluate (B, 1407, 2) uint8 physical key indices -> (B, 24) float64."""
        arr = np.ascontiguousarray(codes_u8, dtype=np.uint8)
        if arr.ndim == 2:
            arr = arr[None, :, :]
        b = arr.shape[0]
        out = np.empty((b, OUT_STRIDE), dtype=np.float64)
        rc = self.lib.cpu_eval_batch(
            arr.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
            b,
            out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        )
        if rc != 0:
            raise RuntimeError(f"cpu_eval_batch failed: {rc}")
        return out

    def eval_states(self, space: Toned2126Space, states: list[dict]) -> list[dict]:
        if not states:
            return []
        codes = np.empty((len(states), space.n_tokens, 2), dtype=np.uint8)
        for i, st in enumerate(states):
            codes[i] = space.expand_codes_int(st).astype(np.uint8)
        raw = self.eval_codes_raw(codes)
        return [_decode_metrics(raw[i]) for i in range(len(states))]

    def eval_state(self, space: Toned2126Space, state: dict) -> dict:
        return self.eval_states(space, [state])[0]

    def extract_qap_rows(self, codes_u8: np.ndarray) -> dict:
        c = np.ascontiguousarray(codes_u8, dtype=np.uint8)
        u8p = ctypes.POINTER(ctypes.c_uint8)
        i8p = ctypes.POINTER(ctypes.c_int8)
        f64p = ctypes.POINTER(ctypes.c_double)
        rc = self.lib.cpu_extract_qap_rows(
            c.ctypes.data_as(u8p),
            KEY_TO_SLOT.ctypes.data_as(i8p),
            self._c_u8.ctypes.data_as(u8p),
            self._c_w.ctypes.data_as(f64p),
            self._w2_u8.ctypes.data_as(u8p),
            self._w2_w.ctypes.data_as(f64p),
            self._w3_u8.ctypes.data_as(u8p),
            self._w3_w.ctypes.data_as(f64p),
            self._meta.ctypes.data_as(f64p),
        )
        if rc != 0:
            raise RuntimeError(f"cpu_extract_qap_rows failed: {rc}")
        nc, nw2, nw3 = int(self._meta[12]), int(self._meta[13]), int(self._meta[14])
        return {
            "char_u8": self._c_u8[:nc],
            "char_w": self._c_w[:nc],
            "w2_u8": self._w2_u8[:nw2],
            "w2_w": self._w2_w[:nw2],
            "w3_u8": self._w3_u8[:nw3],
            "w3_w": self._w3_w[:nw3],
            "meta": self._meta.copy(),
        }


class GpuQap2126Relabeler:
    """RTX 4060 CUDA QAP within-row relabeling scorer for 21x26."""

    def __init__(self, cpu: FastCpu2126Scorer):
        dll_path = build_gpu_dll()
        if sys.platform == "win32":
            os.add_dll_directory(str(dll_path.parent))
            cuda_bin = Path(r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v12.5\bin")
            if cuda_bin.exists():
                os.add_dll_directory(str(cuda_bin))
        self.lib = ctypes.CDLL(str(dll_path))
        self.cpu = cpu

        f32p = ctypes.POINTER(ctypes.c_float)
        f64p = ctypes.POINTER(ctypes.c_double)
        u8p = ctypes.POINTER(ctypes.c_uint8)

        self.lib.gpu_init.argtypes = [f32p] * 12 + [f64p, f64p]
        self.lib.gpu_init.restype = ctypes.c_int

        self.lib.gpu_prepare_layout.argtypes = [
            u8p, f64p, ctypes.c_int,
            u8p, f64p, ctypes.c_int,
            u8p, f64p, ctypes.c_int,
            f32p, f32p, f64p,
        ]
        self.lib.gpu_prepare_layout.restype = ctypes.c_int

        self.lib.gpu_set_bias.argtypes = [f64p]
        self.lib.gpu_set_bias.restype = ctypes.c_int

        self.lib.gpu_score_perms.argtypes = [u8p, ctypes.c_int, f64p]
        self.lib.gpu_score_perms.restype = ctypes.c_int

        # Precompute word4/word3 token weights for fast per-layout overlap bias
        rows = cpu.rows
        w4 = rows[rows[:, 0] == 3]
        w3 = rows[rows[:, 0] == 2]
        self._tok_w_p1 = np.bincount(
            np.concatenate([w4[:, 3], w3[:, 3]]),
            weights=np.concatenate([w4[:, 1], w3[:, 1]]).astype(np.float64),
            minlength=1407,
        )
        self._tok_w_p1 /= self._tok_w_p1.sum()
        self._tok_w_p3 = np.bincount(
            w4[:, 5],
            weights=w4[:, 1].astype(np.float64),
            minlength=1407,
        )
        self._tok_w_p3 /= self._tok_w_p3.sum()

        rc = self.lib.gpu_init(
            *(arr.ctypes.data_as(f32p) for arr in cpu.motor),
            *(arr.ctypes.data_as(f32p) for arr in cpu.errors),
            cpu.ref_v52_motor.ctypes.data_as(f64p),
            cpu.ref_v52_cog.ctypes.data_as(f64p),
        )
        if rc != 0:
            raise RuntimeError(f"gpu_init failed: {rc}")

    def prepare(self, space: Toned2126Space, state: dict, use_overlap_bias: bool = True) -> None:
        codes = space.expand_codes_int(state).astype(np.uint8)
        ext = self.cpu.extract_qap_rows(codes)
        u8p = ctypes.POINTER(ctypes.c_uint8)
        f32p = ctypes.POINTER(ctypes.c_float)
        f64p = ctypes.POINTER(ctypes.c_double)
        rc = self.lib.gpu_prepare_layout(
            ext["char_u8"].ctypes.data_as(u8p),
            ext["char_w"].ctypes.data_as(f64p),
            len(ext["char_w"]),
            ext["w2_u8"].ctypes.data_as(u8p),
            ext["w2_w"].ctypes.data_as(f64p),
            len(ext["w2_w"]),
            ext["w3_u8"].ctypes.data_as(u8p),
            ext["w3_w"].ctypes.data_as(f64p),
            len(ext["w3_w"]),
            self.cpu.motor[1].ctypes.data_as(f32p),
            self.cpu.motor[2].ctypes.data_as(f32p),
            ext["meta"].ctypes.data_as(f64p),
        )
        if rc != 0:
            raise RuntimeError(f"gpu_prepare_layout failed: {rc}")
        if not use_overlap_bias:
            self.lib.gpu_set_bias(None)
            return
        # Compute 230-state cross-length word2<->word3/word4 overlap bias (r=0.9943 vs exact)
        fk_p1 = np.bincount(codes[:, 0], weights=self._tok_w_p1, minlength=26)
        fk_p3 = np.bincount(codes[:, 0], weights=self._tok_w_p3, minlength=26)
        w2_u8 = ext["w2_u8"]
        w2_w = ext["w2_w"]
        tot_w2 = float(w2_w.sum())
        slot_p1 = np.bincount(w2_u8[:, 1], weights=w2_w, minlength=26) / tot_w2
        slot_p3 = np.bincount(w2_u8[:, 3], weights=w2_w, minlength=26) / tot_w2
        u_bias = np.zeros(230, dtype=np.float64)
        base = 0
        for r in range(3):
            reg = TONE_REGIONS[r]
            n = len(reg)
            r_start = SLOT_REG_START[r]
            reg_phys = [KEY_TO_IDX[ch] for ch in reg]
            for s_off in range(n):
                s = r_start + s_off
                orig_phys = reg_phys[s_off]
                orig_val = 4.97 * slot_p1[s] * fk_p1[orig_phys] + 4.38 * slot_p3[s] * fk_p3[orig_phys]
                for o in range(n):
                    new_phys = reg_phys[o]
                    new_val = 4.97 * slot_p1[s] * fk_p1[new_phys] + 4.38 * slot_p3[s] * fk_p3[new_phys]
                    u_bias[base + o] = new_val - orig_val
                base += n
        self.lib.gpu_set_bias(u_bias.ctypes.data_as(f64p))

    def score_perms(self, perms_u8: np.ndarray) -> np.ndarray:
        """Score (B, 26) uint8 local-offset perms -> (B, 2) float64 [cktV52, doubleScoreV52]."""
        arr = np.ascontiguousarray(perms_u8, dtype=np.uint8)
        b = arr.shape[0]
        out = np.empty((b, 2), dtype=np.float64)
        rc = self.lib.gpu_score_perms(
            arr.ctypes.data_as(ctypes.POINTER(ctypes.c_uint8)),
            b,
            out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        )
        if rc != 0:
            raise RuntimeError(f"gpu_score_perms failed: {rc}")
        return out


def apply_slot_perm(state: dict, perm_local: np.ndarray) -> dict:
    """Apply a 26-slot within-row permutation (local offsets 0..9, 0..8, 0..6) to state's groupKeys."""
    gk = state["groupKeys"]
    new_gk = []
    for r in range(3):
        reg = TONE_REGIONS[r]
        base = SLOT_REG_START[r]
        kmap = {reg[i]: reg[int(perm_local[base + i])] for i in range(len(reg))}
        new_gk.append([kmap[k] for k in gk[r]])
    return {
        "firstKeys": list(state["firstKeys"]),
        "groupKeys": new_gk,
        "partition": list(state["partition"]),
    }


def _find_valid_column_group_tuples(state: dict, k_cols: int) -> list[tuple[int, ...]]:
    """Find all k_cols-subsets of groups (g_0..g_{k-1}) that have DISTINCT keys in every row,
    so they can be mapped 1-to-1 onto k_cols disjoint physical columns via within-row relabeling."""
    gk = state["groupKeys"]
    g_count = len(gk[0])
    # Two groups can both be column groups iff they don't share a key in ANY row.
    # For G=10, Row 0 has 10 distinct keys (always disjoint), Row 1 has 9 distinct keys (1 pair shares),
    # Row 2 has 7 distinct keys (3 merges).
    res = []
    for comb in itertools.combinations(range(g_count), k_cols):
        if (
            len({gk[0][g] for g in comb}) == k_cols
            and len({gk[1][g] for g in comb}) == k_cols
            and len({gk[2][g] for g in comb}) == k_cols
        ):
            res.append(comb)
    return res


def enumerate_samecol_perms_exact(
    state: dict,
    family: str,
    col_groups: tuple[int, ...],
) -> np.ndarray:
    """Generate ALL exact within-row permutations mapping `col_groups` (in any order)
    onto `COLUMN_FAMILIES[family]`, and permuting all remaining non-column slots freely!

    Sizes (for G=10, full 10/9/7 coverage):
      - 7 cols (qaz7/wsz7): 7! * 3! * 2! * 0! = 60,480
      - 6 cols (wsx6/vsplit6): 6! * 4! * 3! * 1! = 103,680
      - 5 cols (vsplit5/wsx5): 5! * 5! * 4! * 2! = 691,200
      - 4 cols (wsx4/wsz4): 4! * 6! * 5! * 3! = 12,441,600 (handled via chunked generator or 2-stage)
    """
    cols = COLUMN_FAMILIES[family]
    k = len(cols)
    gk = state["groupKeys"]

    # Source local indices for the k column groups in each row
    src_col = [
        [TONE_REGIONS[r].index(gk[r][g]) for g in col_groups]
        for r in range(3)
    ]
    src_rest = [
        [i for i in range(len(TONE_REGIONS[r])) if i not in src_col[r]]
        for r in range(3)
    ]

    # Target local indices for the k physical columns in each row
    tgt_col = [
        [TONE_REGIONS[r].index(cols[c][r]) for c in range(k)]
        for r in range(3)
    ]
    tgt_rest = [
        [i for i in range(len(TONE_REGIONS[r])) if i not in tgt_col[r]]
        for r in range(3)
    ]

    p_col = np.array(list(itertools.permutations(range(k))), dtype=np.uint8)
    p_r0 = np.array(list(itertools.permutations(tgt_rest[0])), dtype=np.uint8)
    p_r1 = np.array(list(itertools.permutations(tgt_rest[1])), dtype=np.uint8)
    p_r2 = np.array(list(itertools.permutations(tgt_rest[2])), dtype=np.uint8)

    n_col = len(p_col)
    n_r0 = len(p_r0)
    n_r1 = len(p_r1)
    n_r2 = len(p_r2)
    total = n_col * n_r0 * n_r1 * n_r2

    perms = np.empty((total, 26), dtype=np.uint8)

    # Vectorized Cartesian fill: (n_col, n_r0, n_r1, n_r2)
    view = perms.reshape(n_col, n_r0, n_r1, n_r2, 26)
    for r in range(3):
        base = SLOT_REG_START[r]
        tc_arr = np.array(tgt_col[r], dtype=np.uint8)
        mapped_col = tc_arr[p_col]  # (n_col, k)
        for j, s_loc in enumerate(src_col[r]):
            view[:, :, :, :, base + s_loc] = mapped_col[:, None, None, None, j]

    for j, s_loc in enumerate(src_rest[0]):
        view[:, :, :, :, SLOT_REG_START[0] + s_loc] = p_r0[None, :, None, None, j]
    for j, s_loc in enumerate(src_rest[1]):
        view[:, :, :, :, SLOT_REG_START[1] + s_loc] = p_r1[None, None, :, None, j]
    for j, s_loc in enumerate(src_rest[2]):
        view[:, :, :, :, SLOT_REG_START[2] + s_loc] = p_r2[None, None, None, :, j]

    return perms


def solve_samecol_gpu_relabel(
    space: Toned2126Space,
    cpu: FastCpu2126Scorer,
    gpu: GpuQap2126Relabeler,
    state: dict,
    family: str,
    top_k: int = 32,
    objective: str = "cktV52",
    max_col_choices: int | None = None,
    chunk_size: int = 524288,
    rng: random.Random | None = None,
) -> dict:
    """GPU-accelerated same-column within-row relabeling + exact C++ full-competition audit.

    For 7-col (60,480/choice) and 6-col (103,680/choice) and 5-col (691,200/choice):
    EXHAUSTIVELY evaluates every single permutation for each column-group choice on RTX 4060!
    For 4-col (12.44M/choice): evaluates full chunks on RTX 4060 (or beam over col_choices when
    max_col_choices is set), then runs exact C++ verification on Top-K GPU hits!
    """
    cols = COLUMN_FAMILIES[family]
    k = len(cols)
    col_choices = _find_valid_column_group_tuples(state, k)
    if not col_choices:
        return {"best": None, "totalGpuPerms": 0, "exactChecks": 0}

    gpu.prepare(space, state)
    obj_col = 0 if objective == "cktV52" else 1

    # If 4-col and many col_choices, optionally prioritize/limit col_choices
    if max_col_choices is not None and len(col_choices) > max_col_choices:
        if rng is not None:
            col_choices = list(col_choices)
            rng.shuffle(col_choices)
            col_choices = col_choices[:max_col_choices]
        else:
            col_choices = col_choices[:max_col_choices]

    # Maintain global top_k (gpu_score, perm_u8)
    best_scores = np.full(top_k, 1e9, dtype=np.float64)
    best_perms = np.zeros((top_k, 26), dtype=np.uint8)
    total_perms = 0

    def absorb_chunk(perms_chunk: np.ndarray) -> None:
        nonlocal total_perms, best_scores, best_perms
        scores = gpu.score_perms(perms_chunk)[:, obj_col]
        total_perms += len(perms_chunk)
        # Keep top_k from this chunk
        k_take = min(top_k, len(scores))
        part_idx = np.argpartition(scores, k_take - 1)[:k_take]
        cand_scores = np.concatenate([best_scores, scores[part_idx]])
        cand_perms = np.concatenate([best_perms, perms_chunk[part_idx]], axis=0)
        keep = np.argpartition(cand_scores, top_k - 1)[:top_k]
        order = keep[np.argsort(cand_scores[keep])]
        best_scores = cand_scores[order]
        best_perms = cand_perms[order]

    for cg in col_choices:
        if k >= 5:
            perms = enumerate_samecol_perms_exact(state, family, cg)
            for start in range(0, len(perms), chunk_size):
                absorb_chunk(perms[start : start + chunk_size])
        else:
            # k == 4: 4! * 6! * 5! * 3! = 12,441,600 -> iterate over 4! = 24 col orders (518,400 each!)
            gk = state["groupKeys"]
            src_col = [[TONE_REGIONS[r].index(gk[r][g]) for g in cg] for r in range(3)]
            src_rest = [[i for i in range(len(TONE_REGIONS[r])) if i not in src_col[r]] for r in range(3)]
            tgt_col = [[TONE_REGIONS[r].index(cols[c][r]) for c in range(k)] for r in range(3)]
            tgt_rest = [[i for i in range(len(TONE_REGIONS[r])) if i not in tgt_col[r]] for r in range(3)]
            p_r0 = np.array(list(itertools.permutations(tgt_rest[0])), dtype=np.uint8)  # 720
            p_r1 = np.array(list(itertools.permutations(tgt_rest[1])), dtype=np.uint8)  # 120
            p_r2 = np.array(list(itertools.permutations(tgt_rest[2])), dtype=np.uint8)  # 6
            n_sub = len(p_r0) * len(p_r1) * len(p_r2)  # 518,400
            buf = np.empty((n_sub, 26), dtype=np.uint8)
            view = buf.reshape(len(p_r0), len(p_r1), len(p_r2), 26)
            for j, s_loc in enumerate(src_rest[0]):
                view[:, :, :, SLOT_REG_START[0] + s_loc] = p_r0[:, None, None, j]
            for j, s_loc in enumerate(src_rest[1]):
                view[:, :, :, SLOT_REG_START[1] + s_loc] = p_r1[None, :, None, j]
            for j, s_loc in enumerate(src_rest[2]):
                view[:, :, :, SLOT_REG_START[2] + s_loc] = p_r2[None, None, :, j]
            for col_perm in itertools.permutations(range(k)):
                for r in range(3):
                    base = SLOT_REG_START[r]
                    for j, s_loc in enumerate(src_col[r]):
                        buf[:, base + s_loc] = tgt_col[r][col_perm[j]]
                absorb_chunk(buf)

    # Exact C++ full-competition audit on Top-K unique states
    cand_states = []
    seen = set()
    for i in range(top_k):
        if best_scores[i] >= 1e8:
            continue
        st = apply_slot_perm(state, best_perms[i])
        sk = space.state_key(st)
        if sk not in seen:
            seen.add(sk)
            cand_states.append((st, float(best_scores[i])))

    mets = cpu.eval_states(space, [c[0] for c in cand_states])
    best_idx = min(range(len(mets)), key=lambda i: mets[i][objective])
    best_st, best_gpu_score = cand_states[best_idx]
    best_met = mets[best_idx]
    return {
        "best": {
            "state": best_st,
            "metrics": best_met,
            "gpuScore": best_gpu_score,
            "memory": space.memory(best_st),
        },
        "totalGpuPerms": total_perms,
        "exactChecks": len(cand_states),
        "topK": [
            {"state": cand_states[i][0], "metrics": mets[i], "gpuScore": cand_states[i][1]}
            for i in sorted(range(len(mets)), key=lambda i: mets[i][objective])[:8]
        ],
    }


def self_test():
    set_below_normal_priority()
    space = Toned2126Space()
    state = space.load_huandao_state()
    calib = json.loads(
        (ROOT / "research/notes/2026-12-01-samecol-2126-stage0-calibration.json").read_text(encoding="utf8")
    )
    b = calib["baseline"]

    t0 = time.monotonic()
    cpu = FastCpu2126Scorer(n_threads=10)
    print(f"CPU DLL loaded in {time.monotonic() - t0:.2f}s (rows={cpu.n_rows})")

    met = cpu.eval_state(space, state)
    d52 = abs(met["cktV52"] - b["cktV52"])
    ddbl = abs(met["doubleScoreV52"] - b["doubleScoreV52"])
    d51 = abs(met["cktV51"] - b["cktV51"])
    dlp = abs(met["leftPinkyPeak"] - b["ergoSummary"]["leftPinkyPeak"])
    drp = abs(met["rightPinkyPeak"] - b["ergoSummary"]["rightPinkyPeak"])
    dsfb = abs(met["charSFB"] - b["ergoSummary"]["charSFB"])
    print(
        f"CPU parity vs JS: v52={d52:.2e}, dbl={ddbl:.2e}, v51={d51:.2e}, "
        f"lp={dlp:.2e}, rp={drp:.2e}, sfb={dsfb:.2e}"
    )
    assert d52 < 1e-12 and ddbl < 1e-12 and d51 < 1e-12 and dlp < 1e-12 and drp < 1e-12 and dsfb < 1e-12

    # Benchmark CPU batch throughput (100 evaluations)
    batch_codes = np.repeat(space.expand_codes_int(state).astype(np.uint8)[None, :, :], 100, axis=0)
    t1 = time.monotonic()
    cpu.eval_codes_raw(batch_codes)
    dt_cpu = time.monotonic() - t1
    print(f"CPU throughput (10 threads): {100 / dt_cpu:.1f} exact full evals/sec ({dt_cpu*10:.2f} ms/eval)")

    # GPU init & parity test
    t2 = time.monotonic()
    gpu = GpuQap2126Relabeler(cpu)
    gpu.prepare(space, state)
    print(f"GPU DLL loaded & prepared in {time.monotonic() - t2:.2f}s")

    # Identity permutation check
    ident = np.array(
        list(range(10)) + list(range(9)) + list(range(7)), dtype=np.uint8
    )[None, :]
    g_scores = gpu.score_perms(ident)[0]
    gd52 = abs(g_scores[0] - b["cktV52"])
    gddbl = abs(g_scores[1] - b["doubleScoreV52"])
    print(f"GPU QAP identity parity: v52={gd52:.2e}, dbl={gddbl:.2e}")
    assert gd52 < 1e-11 and gddbl < 1e-11

    # Quick GPU benchmark: exhaustive qaz7 on 冰雪鹮道!
    t3 = time.monotonic()
    res = solve_samecol_gpu_relabel(space, cpu, gpu, state, "qaz7", top_k=32)
    dt_gpu = time.monotonic() - t3
    print(
        f"GPU exhaustive qaz7 on 冰雪鹮道: {res['totalGpuPerms']:,} perms in {dt_gpu:.2f}s "
        f"({res['totalGpuPerms']/dt_gpu/1e6:.2f}M perms/s) -> "
        f"best exact CKT v5.2 = {res['best']['metrics']['cktV52']:.6f} "
        f"(gpu={res['best']['gpuScore']:.6f}, diff={res['best']['metrics']['cktV52']-res['best']['gpuScore']:+.6f})"
    )


if __name__ == "__main__":
    self_test()
