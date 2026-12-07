"""Frozen moving-hand (macroxue) and four-code collision replay for FINAL_M2_D2_CGX."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "research/.cache/final-m2-d2-cgx-r11"
SNOW = Path("D:/C2D/Documents/rime-snow-pinyin")
DICT_COMMIT = "5607667979906e299c6983bf60de6bf0cb61a79d"

sys.path.insert(0, str(ROOT / "tools"))
from shenyun_collision_benchmark import evaluate_layout, read_word_corpus


def load_moving_hand():
    with zipfile.ZipFile(ROOT / "research/config/cr-anneal-inputs.zip") as bundle:
        manifest = json.loads(bundle.read("manifest.json"))
        source = bundle.read("moving_hand.py")
        assert hashlib.sha256(source).hexdigest() == manifest["files"]["moving_hand.py"]
        target = WORK / "moving_hand.py"
        target.write_bytes(source)
        (WORK / "MOVING_HAND_LICENSE").write_bytes(bundle.read("MOVING_HAND_LICENSE"))
    spec = importlib.util.spec_from_file_location("cgx_moving_hand", target)
    engine = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(engine)
    return engine, hashlib.sha256(source).hexdigest()


def evaluate_macroxue(engine, macro_data: dict, pinyin: list[str], entry: dict) -> dict:
    py_idx = {p: i for i, p in enumerate(pinyin)}
    output = {}
    for corpus_name, corpus in macro_data["corpora"].items():
        for variant in ("native-punctuation", "hanzi-only"):
            tokens = [
                t for t in corpus["tokens"]
                if variant == "native-punctuation" or "pinyin" in t
            ]
            strokes = "".join(
                t["key"] if "key" in t else entry["codeList"][py_idx[t["pinyin"]]].lower()
                for t in tokens
            )
            result = engine.evaluate(strokes, len(tokens))
            result["strokeSha256"] = hashlib.sha256(strokes.encode("utf-8")).hexdigest()
            result["coverage"] = 1.0
            result["extendedKeyHits"] = sum(result["heat_map"][k] for k in "[]\\'")
            result["pureDoublePinyin"] = True
            control = macro_data["fullPinyinControl"][f"{corpus_name}|{variant}"]
            result["fullPinyinScoreRatio"] = result["score"] / control["score"]
            output[f"{corpus_name}|{variant}"] = result
    return output


def main() -> None:
    inp = json.loads((WORK / "extras-input.json").read_text(encoding="utf-8"))
    pinyin = inp["pinyin"]
    macro_data = inp["macroxue"]
    rc26 = inp["rc26"]
    candidate = inp["candidate"]

    engine, engine_hash = load_moving_hand()

    # 1. Macroxue control verification on RC26-39a5bfdc045342cd (must be 0.0 diff)
    rc26_mx = evaluate_macroxue(engine, macro_data, pinyin, rc26)
    max_mx_diff = 0.0
    for key, val in rc26_mx.items():
        expected = inp["rc26MacroStored"][key]
        for field in ("score", "time", "hits", "chars", "total_distance", "fullPinyinScoreRatio"):
            max_mx_diff = max(max_mx_diff, abs(val[field] - expected[field]))
        assert val["strokeSha256"] == expected["strokeSha256"], (key, "strokeSha256")
    assert max_mx_diff < 1e-12, f"macroxue RC26 control mismatch: {max_mx_diff}"

    cand_mx = evaluate_macroxue(engine, macro_data, pinyin, candidate)

    # 2. Four-code collision control verification on RC26-39a5bfdc045342cd (must be 0.0 diff)
    dict_paths = []
    for name in ("base", "ext", "tencent"):
        target = WORK / f"{name}.dict.yaml"
        if not target.exists():
            content = subprocess.check_output(
                ["git", "show", f"{DICT_COMMIT}:snow_pinyin.{name}.dict.yaml"],
                cwd=SNOW,
            )
            target.write_bytes(content)
        dict_paths.append(target)

    corpus = read_word_corpus(dict_paths, allowed_pinyin=set(pinyin))
    rc26_coll = evaluate_layout(rc26, pinyin, corpus)
    stored_coll = rc26["fourCodeCollision"]
    max_coll_diff = 0.0
    for cut, cv in rc26_coll["cuts"].items():
        for field in ("crossAffectedRate", "crossFirstChoiceLossRate", "totalWeight"):
            max_coll_diff = max(max_coll_diff, abs(cv[field] - stored_coll["cuts"][str(cut)][field]))
    assert max_coll_diff < 1e-12, f"fourCodeCollision RC26 control mismatch: {max_coll_diff}"

    cand_coll = evaluate_layout(candidate, pinyin, corpus)

    output = {
        "macroxue": cand_mx,
        "fourCodeCollision": cand_coll,
        "rc26Control": {
            "macroxueMaxDiff": max_mx_diff,
            "fourCodeCollisionMaxDiff": max_coll_diff,
        },
        "movingHandSha256": engine_hash,
        "dictHashes": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in dict_paths},
    }
    (WORK / "extras.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "stage": "extras",
        "macroxueDailyNative": cand_mx["daily|native-punctuation"]["score"],
        "rc26Control": output["rc26Control"],
        "fourCodeCross5Cut": cand_coll["fiveCutAverageCrossAffectedRate"],
    }))


if __name__ == "__main__":
    main()
