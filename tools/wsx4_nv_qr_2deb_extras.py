"""Frozen moving-hand daily/article replay and four-code collision benchmark for
2-hop certified 2debfa94 [C] replacing T2121-WSX4-G8-M15-NV-QR, with exact parent
control against T2121-WSX4-G8-M15-BP.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from shenyun_collision_benchmark import read_word_corpus, evaluate_toned_layout

WORK = ROOT / "research/.cache/wsx4-nv-qr-2deb-r11"
SNOW = Path("G:/rime-snow-pinyin")
read = lambda p: json.loads(Path(p).read_text(encoding="utf8"))


def moving_hand():
    with zipfile.ZipFile(ROOT / "research/config/cr-anneal-inputs.zip") as bundle:
        manifest = json.loads(bundle.read("manifest.json"))
        source = bundle.read("moving_hand.py")
        assert hashlib.sha256(source).hexdigest() == manifest["files"]["moving_hand.py"]
        target = WORK / "moving_hand.py"
        target.write_bytes(source)
        (WORK / "MOVING_HAND_LICENSE").write_bytes(bundle.read("MOVING_HAND_LICENSE"))
    module = importlib.util.spec_from_file_location("wsx4_2deb_moving_hand", target)
    engine = importlib.util.module_from_spec(module)
    module.loader.exec_module(engine)
    return engine, hashlib.sha256(source).hexdigest()


def main():
    data = read(WORK / "macro-input.json")
    fixture = read(WORK / "fixture.json")
    engine, engine_hash = moving_hand()
    readings = {}
    for char, py, tone, weight, _ in data["characters"]:
        if (char, py) not in readings or weight > readings[char, py][1]:
            readings[char, py] = (tone, weight)
    indices = {p: i for i, p in enumerate(data["pinyin"])}
    result = {}
    for name, corpus in data["macroxue"]["corpora"].items():
        for variant in ("native-punctuation", "hanzi-only"):
            tokens = [
                t
                for t in corpus["tokens"]
                if variant == "native-punctuation" or "pinyin" in t
            ]
            for label, codes in (
                ("parent", data["parent"]["tonedCodes"]),
                ("candidate", fixture["tonedCodes"]),
            ):
                strokes = []
                for token in tokens:
                    if "key" in token:
                        strokes.append(token["key"])
                    else:
                        py = indices[token["pinyin"]]
                        tone = readings[token["char"], py][0]
                        code = codes[py][tone - 1]
                        assert code, token
                        strokes.append(code.lower())
                strokes = "".join(strokes)
                value = engine.evaluate(strokes, len(tokens))
                key = f"{name}|{variant}"
                if label == "parent":
                    expected = data["parent"]["macro"][key]
                    for field in ("score", "time", "hits", "chars", "total_distance"):
                        assert abs(value[field] - expected[field]) < 1e-9, (
                            key,
                            field,
                            value[field],
                            expected[field],
                        )
                else:
                    value.update(
                        contract="same frozen MX34 tone-aware two-key corpus replay",
                        toneSource="highest-weight matching R11 character reading",
                        shapeIncluded=False,
                        selectionIncluded=False,
                    )
                    result[key] = value

    paths = []
    for name in ("base", "ext", "tencent"):
        content = subprocess.check_output(
            [
                "git",
                "show",
                f"5607667979906e299c6983bf60de6bf0cb61a79d:snow_pinyin.{name}.dict.yaml",
            ],
            cwd=SNOW,
        )
        target = WORK / f"{name}.dict.yaml"
        if not target.exists():
            target.write_bytes(content)
        paths.append(target)

    corpus = read_word_corpus(
        paths,
        allowed_pinyin={data["pinyin"][i] for i in indices.values()},
        preserve_tones=True,
    )
    parent_collision = evaluate_toned_layout(
        {**fixture, "tonedCodes": data["parent"]["tonedCodes"]}, corpus
    )
    for field in (
        "fiveCutAverageCrossAffectedRate",
        "fiveCutAverageCrossFirstChoiceLossRate",
    ):
        assert (
            abs(parent_collision[field] - data["parent"]["collision"][field]) < 1e-12
        ), (field, parent_collision[field], data["parent"]["collision"][field])

    collision = evaluate_toned_layout(fixture, corpus)
    output = dict(
        macro=result,
        collision=collision,
        macroParentControl=True,
        collisionParentControl=True,
        movingHandSha256=engine_hash,
        dictHashes={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
    )
    (WORK / "extras.json").write_text(
        json.dumps(output, ensure_ascii=False) + "\n", encoding="utf8"
    )
    print(
        json.dumps(
            {
                "stage": "extras",
                "macro": {k: round(v["score"], 6) for k, v in result.items()},
                "collisionCrossAffected": collision["fiveCutAverageCrossAffectedRate"],
                "collisionFirstLoss": collision["fiveCutAverageCrossFirstChoiceLossRate"],
            }
        )
    )


if __name__ == "__main__":
    main()
