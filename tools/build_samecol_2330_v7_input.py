"""Build the self-contained 21x26 / 23x30 Huandao-family CKT 6.1 v7 atomic-input.json
directly from tracked G:/rime-snow-pinyin sources and shuangpin-layout-benchmark specs,
for exact bit-calibrated evaluation with the 30-key ckt61-stream.exe engine.

Contract (matching production 冰雪鹮道 T2126-QAZ7-M15-RP34-ER):
  - Capacity: 21x26 (4-code top, lengthBalance, ABA/SBS routes, AAA/AAAU word3)
  - Auxiliary keys (5): shapeKeysByMeaning='AEUIO', toneKeysByTone='IEUAO' (42310)
  - Tone rows: Upper (0) = tones 2/3, Home (1) = tone 4, Lower (2) = tones 1/5
  - Word auxiliary order: 21 / 12 / 42 (default; --policy-ready enables all 144 policies)
  - Profile: 21x26-toned q weights, classic-shape/classic-tone mean=10, L4 power mean
"""
from __future__ import annotations

import array
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

BENCH = Path(__file__).resolve().parents[1]
SNOW = Path(r"G:\rime-snow-pinyin")
OUT = BENCH / "research/.cache/samecol-2330-v7"
OUT.mkdir(parents=True, exist_ok=True)


def run_bun_extract() -> Path:
    """Use G:/rime-snow-pinyin's own TS modules to export exact Huandao singleLexicon,
    training competitors, wordTasks, shapeCodes (converted to AEUIO), and rejected texts.
    """
    helper = OUT / "_extract_v7_huandao_sources.ts"
    export_path = OUT / "_v7_huandao_extracted.json"
    helper.write_text(
        f"""
import {{ readFileSync, writeFileSync }} from "node:fs";
import {{ ckt61StandardCodes, singlePredictionMetadata }} from "{(SNOW / 'scripts/lib/benchmark-schemes.ts').as_posix()}";
import {{ readShapeCodes }} from "{(SNOW / 'scripts/固顶编译器.ts').as_posix()}";
import {{ neutralWordReadings }} from "{(SNOW / 'scripts/lib/neutral-readings.ts').as_posix()}";
const {{ trainingWords }} = require("{((SNOW / 'scripts/research/ckt61-training.js').as_posix())}");
const loader = require("{((BENCH / 'tools/score_completion_ckt_v4.js').as_posix())}");

const htmlData = loader.loadPayload("{((BENCH / 'a7_CKT_R11.html').as_posix())}");
const eligibility = {{
    commonPinyin: [...new Set(htmlData.base.map((row: any) => htmlData.pinyin[row[0]]))],
    shapeCharacters: Object.keys(htmlData.shapes.snowshape),
}};
const contract = JSON.parse(readFileSync("{((SNOW / 'scripts/data/ckt61-contract.json').as_posix())}", "utf8"));
const baseDict = readFileSync("{((SNOW / 'snow_pinyin.base.dict.yaml').as_posix())}", "utf8");
const training = trainingWords(baseDict, eligibility, neutralWordReadings(), contract.excludedScoringTargets);

const rejectedSrc = readFileSync("{((SNOW / 'lua/snow/placeholder.lua').as_posix())}", "utf8");
const rejTable = rejectedSrc.match(/local rejected_text = \\{{([\\s\\S]*?)\\n\\}}/)?.[1] || "";
const rejected = [...rejTable.matchAll(/\\["([^"]+)"\\]\\s*=\\s*true/g)].map((m) => m[1]);

const singlePolicy = JSON.parse(readFileSync("{((SNOW / 'scripts/data/ckt61-single-policy.json').as_posix())}", "utf8"));
const singleMain = JSON.parse(readFileSync("{((SNOW / 'scripts/data/ckt61-single-main-readings.json').as_posix())}", "utf8"));
const excludedSingle = new Set([...singlePolicy.excludedCharacters, ...singleMain.excludedNonSyllabic]);

const vacancySrc = readFileSync("{((SNOW / 'lua/snow/vacancy.lua').as_posix())}", "utf8");
const fbTable = vacancySrc.match(/local fallback_syllables = \\{{([\\s\\S]*?)\\n\\}}/)?.[1] || "";
const fallback = new Set([...fbTable.matchAll(/(?:\\["([^"]+)"\\]|([a-z]+))\\s*=\\s*true/g)].map((m) => m[1] || m[2]));

const textIds = new Map<string, number>();
const lexTexts: string[] = [];
const lexRows: any[] = [];
const getTextId = (s: string) => {{
    if (!textIds.has(s)) {{ textIds.set(s, lexTexts.length); lexTexts.push(s); }}
    return textIds.get(s)!;
}};

const pinyinLines = readFileSync("{((SNOW / 'snow_pinyin.dict.yaml').as_posix())}", "utf8").split(/\\r?\\n/);
let order = 0;
for (const line of pinyinLines) {{
    const [text, reading, w] = line.split("\\t");
    order++;
    if (!reading || [...text].length !== 1 || text.codePointAt(0)! < 128 || excludedSingle.has(text) || !Number.isFinite(Number(w))) continue;
    const routes = ckt61StandardCodes("huandao", text, [reading]);
    const metadata = singlePredictionMetadata("huandao", text);
    for (const main of routes.filter((r: any) => r.auxiliaryLength === 0)) {{
        const suffixes = [...new Set(routes.filter((r: any) => r.code.startsWith(main.code)).map((r: any) => r.code.slice(2)))];
        const sequences = suffixes.filter((s: any) => !suffixes.some((t: any) => t.length > s.length && t.startsWith(s)));
        lexRows.push({{
            text: getTextId(text),
            readingText: reading,
            weight: Number(w),
            order,
            sequences,
            unknown: metadata.unknownShape,
            unknownStroke: metadata.unknownStroke,
            exact: metadata.exactStrokeKeys,
            literal: false,
            occupiesBucket: !fallback.has(reading.replace(/[0-9]$/, "")),
        }});
    }}
}}
const syllables = [...new Set(lexRows.map((r) => r.readingText))].sort();
const sylIds = new Map(syllables.map((s, i) => [s, i]));
const lexEntries = lexRows.map((r) => ({{ ...r, reading: sylIds.get(r.readingText) }}));

const elementKeys = Object.fromEntries(
    readFileSync("{((SNOW / 'lua/snow/radical_jiandao.txt').as_posix())}", "utf8")
        .split(/\\r?\\n/).filter(Boolean).map((l) => l.split("\\t"))
);
const shapesMap = readShapeCodes("{((SNOW / 'snow_landao_chaifen.dict.yaml').as_posix())}", elementKeys);
// Convert source AVUIO shape codes to Huandao physical AEUIO (v -> e)
const shapeCodes: Record<string, string> = {{}};
for (const [ch, code] of shapesMap) {{
    shapeCodes[ch] = code.replaceAll("v", "e");
}}

const out = {{
    rejected,
    competitorTexts: training.competitors.map((c: any) => [c.text, c.weight, c.length]),
    wordTasks: training.tasks,
    singleLexicon: {{
        version: "single-lexical-prefix-v1",
        excludeAlphanumeric: true,
        tone: false,
        toneInSound: false,
        texts: lexTexts,
        entries: lexEntries,
    }},
    shapeCodes,
}};
writeFileSync("{export_path.as_posix()}", JSON.stringify(out));
console.log(JSON.stringify({{ lexTexts: lexTexts.length, lexEntries: lexEntries.length, wordTasks: training.tasks.length, competitors: training.competitors.length }}));
""",
        encoding="utf8",
    )
    bun_bin = shutil.which("bun") or "bun"
    res = subprocess.run(
        [bun_bin, "run", str(helper)],
        cwd=str(SNOW),
        capture_output=True,
        text=True,
        check=True,
    )
    print("Bun extract:", res.stdout.strip(), flush=True)
    return export_path


def main():
    began = time.monotonic()
    ext_path = run_bun_extract()
    ext = json.loads(ext_path.read_text(encoding="utf8"))

    onsets_src = json.loads(
        (BENCH / "research/config/toned-2126-v52-onset-atoms.json").read_text(encoding="utf8")
    )
    inv_src = json.loads(
        (BENCH / "research/config/ckt-v51-toned-2121-seeds.json").read_text(encoding="utf8")
    )
    tokens_src = json.loads(
        (BENCH / "research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json").read_text(encoding="utf8")
    )
    atoms = onsets_src["atomNames"]
    atom_id = {a: i for i, a in enumerate(atoms)}
    decomp = {r["pinyin"]: r for r in inv_src["decomposition"]}
    roots = sorted({r["fullFinal"] if r["rhymeBody"] == "_" else r["rhymeBody"] for r in inv_src["decomposition"]})
    root_id = {r: i for i, r in enumerate(roots)}
    token_keys = tokens_src["tokenKeys"]
    token_atoms = onsets_src["tokenAtoms"]
    token_roots = [
        root_id[decomp[p[:-1]]["fullFinal"] if decomp[p[:-1]]["rhymeBody"] == "_" else decomp[p[:-1]]["rhymeBody"]]
        for p in token_keys
    ]
    known = {p: (a, r) for p, a, r in zip(token_keys, token_atoms, token_roots)}
    plain = {p[:-1]: (a, r) for p, (a, r) in known.items()}

    finals_map = {
        "ia": "a", "ua": "a", "io": "o", "uo": "o", "ie": "e", "ve": "e",
        "iao": "ao", "uai": "ai", "ian": "an", "uan": "an", "van": "an",
        "iang": "ang", "uang": "ang", "iong": "ong", "ueng": "eng",
        "in": "n", "uen": "en", "vn": "n", "ing": "ng", "iou": "ou", "uei": "ei",
    }
    # Huandao 21x26 / 23x30 tone rows: 2/3 -> Upper(0), 4 -> Home(1), 1/5 -> Lower(2)
    tone_rows = {"1": 2, "2": 0, "3": 0, "4": 1, "5": 2}

    cached_sound: dict[str, tuple[int, int]] = {}

    def sound(reading: str) -> tuple[int, int]:
        if reading in cached_sound:
            return cached_sound[reading]
        p = reading[:-1]
        tone = reading[-1]
        if tone == "0":
            tone = "5"
        if p == "ê":
            p = "ei"
        elif p == "ng":
            p = "eng"
        elif p == "hng":
            p = "heng"
        elif p in ("n", "m"):
            p = "en"
        elif p == "hm":
            p = "hen"
        elif p == "r" and tone == "5":
            p = "er"
        if p in plain:
            a, r = plain[p]
        else:
            if p[0] in "aeo":
                a = atom_id["zero-" + p[0].upper()]
                f = p
            else:
                m = re.match(r"^(zh|ch|sh|[a-z])(.*)$", p)
                assert m, f"bad reading {reading}"
                initial, f = m.groups()
                if initial in ("j", "q", "x") and f.startswith("u"):
                    a = atom_id[initial]
                    f = "v" + f[1:]
                elif initial in ("w", "y"):
                    a = 52 + ord(initial) - 97
                else:
                    a = atom_id[initial]
            f = {"ui": "uei", "iu": "iou", "un": "uen", "ue": "ve", "vn": "n"}.get(f, f)
            if f not in finals_map and f not in root_id:
                raise KeyError(f"unmapped final {f!r} from {reading!r} (p={p!r})")
            r = root_id[finals_map.get(f, f)]
        val = (a, 156 + tone_rows[tone] * 18 + r)
        cached_sound[reading] = val
        return val

    # Single-char targets (6,244)
    single_pol = json.loads((SNOW / "scripts/data/ckt61-single-policy.json").read_text(encoding="utf8"))
    single_main = json.loads((SNOW / "scripts/data/ckt61-single-main-readings.json").read_text(encoding="utf8"))
    excl_single = set(single_pol["excludedCharacters"]) | set(single_main["excludedNonSyllabic"])
    tygf_mass: dict[str, float] = {}
    for line in (SNOW / "scripts/data/tygf-pinyin.tsv").read_text(encoding="utf8").splitlines():
        if not line:
            continue
        ch, _py, w = line.split("\t")
        tygf_mass[ch] = tygf_mass.get(ch, 0.0) + float(w)

    shapes = ext["shapeCodes"]
    single_tasks = sorted(
        [(ch, w) for ch, w in tygf_mass.items() if w > 0 and ch not in excl_single and ch in shapes and ch in single_main["readings"]],
        key=lambda x: (-x[1], x[0]),
    )
    assert len(single_tasks) == 6244, len(single_tasks)
    assert abs(sum(w for _, w in single_tasks) - 29001603.0) < 1e-6

    # Word tasks (360,556)
    rejected = set(ext["rejected"])
    word_tasks = [w for w in ext["wordTasks"] if w["text"] not in rejected]
    word_tasks.sort(key=lambda a: (a["length"], -a["weight"], a["text"]))
    assert len(word_tasks) == 360556, len(word_tasks)

    comp_map: dict[str, tuple[float, int]] = {}
    for ch, w in single_tasks:
        comp_map[ch] = (single_main.get("competitionWeights", {}).get(ch, w), 1)
    for text, w, length in ext["competitorTexts"]:
        if text in rejected:
            continue
        if text not in comp_map or w > comp_map[text][0]:
            comp_map[text] = (w, length)

    names = sorted(comp_map.keys())
    name_ids = {s: i for i, s in enumerate(names)}
    lengths = [comp_map[s][1] for s in names]

    priority_weights = [0.0] * len(names)
    for dict_file in ["snow_pinyin.dict.yaml", "snow_pinyin.base.dict.yaml"]:
        for line in (SNOW / dict_file).read_text(encoding="utf8").splitlines():
            parts = line.split("\t")
            if len(parts) >= 3 and parts[0] in name_ids:
                try:
                    w = float(parts[2])
                except ValueError:
                    continue
                idx = name_ids[parts[0]]
                if w > priority_weights[idx]:
                    priority_weights[idx] = w

    order_indices = sorted(range(len(names)), key=lambda i: (-comp_map[names[i]][0], names[i]))
    order_arr = [0] * len(names)
    for rank, idx in enumerate(order_indices):
        order_arr[idx] = rank

    lex = ext["singleLexicon"]
    lex_text_ids = {t: i for i, t in enumerate(lex["texts"])}
    for e in lex["entries"]:
        e["sound"] = list(sound(e.pop("readingText")))

    targets = []
    weights = []
    task_lengths = []
    task_fixed = []
    lex_targets = []
    for ti, (ch, w) in enumerate(single_tasks):
        targets.append(name_ids[ch])
        weights.append(w)
        task_lengths.append(1)
        task_fixed.append(0)
        s0, s1 = sound(single_main["readings"][ch])
        lex_targets.append([ti, lex_text_ids[ch], s0, s1])
    for wt in word_tasks:
        targets.append(name_ids[wt["text"]])
        weights.append(wt["weight"])
        task_lengths.append(wt["length"])
        task_fixed.append(0)
    lex["targets"] = lex_targets

    def auxiliary(ch: str) -> tuple[int, ...]:
        return tuple(52 + ord(k) - 97 for k in shapes.get(ch, ""))

    policy_ready = "--policy-ready" in sys.argv

    def word_routes(text: str, reading: str, competitor: bool = False):
        chars = list(text)
        syllables = reading.split(" ")
        n = len(syllables)
        sounds = [sound(p) for p in syllables]
        if n == 1:
            suffix = shapes.get(text, "")
            if suffix and len(suffix) < 4:
                suffix += suffix[-1]
            aux = tuple(52 + ord(k) - 97 for k in suffix[:4])
            main = tuple(sounds[0])
        else:
            initial = tuple(s[0] for s in sounds)
            main = (
                tuple(sum((list(s) for s in sounds), []))
                if n == 2
                else initial + (sounds[2][1],)
                if n == 3
                else initial
                if n == 4
                else initial[:4] + tuple(t + 78 for t in initial[4:])
            )
            # Production Huandao 21x26 / 23x30 word auxiliary order: 21 / 12 / 42
            positions = {2: [1, 0], 3: [0, 1], 4: [3, 1]}.get(n, [])
            keys = []
            for pos in positions:
                sh = auxiliary(chars[pos])
                if not sh:
                    if not policy_ready:
                        break
                    keys.append(52)
                else:
                    keys.append(sh[0])
            aux = tuple(keys)
        routes = [(main + aux[:k], k, len(main) if n in (2, 3, 4) and k else 0) for k in range(len(aux) + 1)]
        if n == 3:
            aaa = tuple(s[0] for s in sounds)
            routes.extend((aaa + aux[:k], k, 3 if k else 0) for k in range(len(aux) + 1))
        if competitor:
            if n == 2:
                routes.append((main[:3], 0, 0))
            if n >= 5:
                routes.extend((main[:k], 0, 0) for k in range(4, len(main)))
            if n in (3, 4):
                used = [0] * n
                aux_list = []
                for pos in ([1, 0, 1, 2] if n == 3 else [1, 0, 3]):
                    sh = auxiliary(chars[pos])
                    idx = used[pos]
                    used[pos] += 1
                    if idx >= len(sh):
                        break
                    aux_list.append(sh[idx])
                    head = (sounds[0][0], aux_list[0], sounds[2][0]) + (
                        (sounds[3][0],) if n == 4 else ()
                    )
                    routes.append((head + tuple(aux_list[1:]), len(aux_list) - 1, 0))
        return routes

    signatures: dict[bytes, int] = {}
    offsets = array.array("I", [0])
    tokens_arr = array.array("B")
    word_auxiliary_positions: list[list[int]] = []

    def intern(code: tuple[int, ...], text: str = "", main: int = 0) -> int:
        key = bytes(code)
        metadata = None
        if policy_ready and main:
            shape_tokens = [auxiliary(c)[0] if auxiliary(c) else 255 for c in text]
            shape_tokens += [255] * (4 - len(shape_tokens))
            metadata = [main, len(text), *shape_tokens]
            key += bytes([255, *metadata])
        s = signatures.get(key)
        if s is None:
            s = len(signatures)
            signatures[key] = s
            tokens_arr.extend(code)
            offsets.append(len(tokens_arr))
            if metadata is not None:
                word_auxiliary_positions.append([s, *metadata])
        return s

    raw_s = array.array("I")
    raw_id = array.array("I")
    raw_w = array.array("d")
    raw_r = array.array("I")
    raw_o = array.array("I")

    rows = []
    for line_order, line in enumerate((SNOW / "snow_pinyin.base.dict.yaml").read_text(encoding="utf8").splitlines(), 1):
        row = line.split("\t")
        if len(row) < 3 or row[0] not in name_ids or row[0] in rejected:
            continue
        try:
            w = float(row[2])
        except ValueError:
            continue
        if w > 0:
            rows.append((row[0], row[1], w, line_order))

    reading_ids = {p: i for i, p in enumerate(sorted({" ".join(p.split(" ")[:3]) for _, p, _, _ in rows}))}
    print(f"Base competitor rows: {len(rows)}, reading_ids: {len(reading_ids)}", flush=True)

    aba: set[int] = set()
    for text, p, w, line_order in rows:
        target = name_ids[text]
        rid = reading_ids[" ".join(p.split(" ")[:3])]
        for code, _aux, main in word_routes(text, p, True):
            s = intern(code, text, main)
            raw_s.append(s)
            raw_id.append(target)
            raw_w.append(w)
            raw_r.append(rid)
            raw_o.append(line_order)
            if len(text) == 2 and len(code) == 3 and code[1] >= 156:
                aba.add(s)

    route_ids = array.array("I")
    route_aux = array.array("B")
    task_offsets = array.array("I", [0])
    word_idx = 0
    for ti, target in enumerate(targets):
        text = names[target]
        length = task_lengths[ti]
        if length == 1:
            readings = [single_main["readings"][text]]
        else:
            wt = word_tasks[word_idx]
            word_idx += 1
            assert wt["text"] == text
            readings = wt["readings"]
        seen = set()
        for p in readings:
            for code, aux, main in word_routes(text, p, False):
                s = intern(code, text, main)
                k = (s, aux)
                if k in seen:
                    continue
                seen.add(k)
                route_ids.append(s)
                route_aux.append(aux)
                if length == 1:
                    raw_s.append(s)
                    raw_id.append(target)
                    raw_w.append(priority_weights[target])
                    raw_r.append(0)
                    raw_o.append(order_arr[target])
        task_offsets.append(len(route_ids))

    print(f"Deduping {len(raw_s)} edges across {len(signatures)} signatures (aba={len(aba)})...", flush=True)
    si = np.frombuffer(raw_s, dtype=np.uint32)
    ids = np.frombuffer(raw_id, dtype=np.uint32)
    ws = np.frombuffer(raw_w, dtype=np.float64)
    rs = np.frombuffer(raw_r, dtype=np.uint32)
    orders = np.frombuffer(raw_o, dtype=np.uint32)
    index = np.lexsort((orders, rs, -ws, ids, si))
    sorted_s = si[index]
    sorted_ids = ids[index]
    keep = np.ones(len(index), dtype=bool)
    keep[1:] = (sorted_s[1:] != sorted_s[:-1]) | (sorted_ids[1:] != sorted_ids[:-1])
    index = index[keep]
    counts = np.bincount(si[index], minlength=len(signatures))
    co = np.concatenate(([0], np.cumsum(counts))).astype(np.uint32)

    result = {
        "version": 2,
        "id": "huandao-2330",
        "capacity": "21x26",
        "taskHash": "samecol-2330-v7-compiled",
        "order": order_arr,
        "priorityWeights": priority_weights,
        "lengths": lengths,
        "targets": targets,
        "weights": weights,
        "taskLengths": task_lengths,
        "taskFixed": task_fixed,
        "fixed": [],
        "signatureOffsets": offsets,
        "tokens": tokens_arr,
        "competitorOffsets": co,
        "competitorIds": ids[index],
        "competitionWeights": ws[index],
        "competitionReadings": rs[index],
        "competitionOrders": orders[index],
        "taskOffsets": task_offsets,
        "routeIds": route_ids,
        "routeAux": route_aux,
        "abaPrefixIds": sorted(aba),
        "abaOwners": [],
        "standardFixed": [],
        "singleLexicon": lex,
    }

    if policy_ready:
        result["wordAuxiliaryPositions"] = word_auxiliary_positions

    def encode(v):
        if isinstance(v, (array.array, np.ndarray)):
            return v.tolist()
        raise TypeError(type(v))

    out_path = OUT / ("policy-input.json" if policy_ready else "atomic-input.json")
    with out_path.open("w", encoding="utf8") as f:
        json.dump(result, f, ensure_ascii=False, separators=(",", ":"), default=encode)

    fr = json.loads((SNOW / "scripts/data/ckt61-toned-frontier-20261208.json").read_text(encoding="utf8"))
    contract = json.loads((SNOW / "scripts/data/ckt61-contract.json").read_text(encoding="utf8"))
    ref_costs = {}
    for cid in ("classic-shape", "classic-tone"):
        tr = fr["references"][cid]["tracks"]
        ref_costs[cid] = [(t["motor"] + t["cognitive"]) / t["mass"] for t in tr]
    meta = {
        "atoms": atoms,
        "roots": roots,
        "q": contract["profiles"]["21x26-toned"]["q"],
        "references": {
            "q": contract["profiles"]["21x26-toned"]["q"],
            "costs": ref_costs,
        },
        "classicRaw": fr["references"],
        "feeOrder": fr["feeOrder"],
        "baseFees": fr["baseFees"],
    }
    (OUT / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"Done in {time.monotonic() - began:.2f}s -> {out_path} ({out_path.stat().st_size / 1e6:.1f} MB)", flush=True)


if __name__ == "__main__":
    main()
