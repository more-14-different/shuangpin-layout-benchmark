'use strict';
// End-to-end lossless publisher for `qaz7_s6_m15_low_rp` (7-col, M=15/19, rp=3.16%)
// into `D:/C2D/Desktop/Code/Lua/inputMethod/shuangpin-layout-benchmark/a7_CKT_R11.html`.
//
// Stages:
//   --stage score     : Computes native CKT v5/v5.1/v5.2, ergonomics, 289,644 filterRows,
//                       M-T1 memory ledger, keyboard semantics, v52Record, and bit-exact
//                       4-corpus macroxue replay (cross-checked 0-diff vs Huandao!).
//   --stage integrate : Attaches columns (including collision), packs 289,644 filterRows
//                       into tonedFilterRowPool, preserves every unrelated section/scheme
//                       by SHA-256, syncs keymap link colors, backs up before HTML, and
//                       atomically updates a7_CKT_R11.html.

const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');

const ROOT = path.resolve(__dirname, '..');
const MAIN = path.resolve(ROOT, '../shuangpin-layout-benchmark');
const SNOW = 'D:/C2D/Documents/rime-snow-pinyin';

const model = require(path.join(MAIN, 'tools/ckt_v4_model'));
const toned = require(path.join(MAIN, 'tools/score_toned_2121_ckt_v51'));
const exp = require(path.join(MAIN, 'tools/explore_toned_2126'));
const nativeMod = require(path.join(MAIN, 'tools/score_snow_jiandao_toned_benchmark'));
const v52Mod = require(path.join(MAIN, 'tools/score_ckt_v52'));
const scorer = require(path.join(MAIN, 'tools/score_completion_ckt_v4'));
const { toneKeysFromShapeKeys, auxiliarySemantics } = require(path.join(MAIN, 'tools/auxiliary_semantics'));
const { marsFirstAtom, marsFirstAtomInitial } = require(path.join(MAIN, 'tools/mars_toned_factorization'));
const { tonedMemoryAudit } = require(path.join(MAIN, 'tools/toned_memory_audit'));
const { syncPublicationHtml } = require(path.join(MAIN, 'tools/sync_keymap_link_colors'));

const SCHEME_ID = 'T2126-QAZ7-M15-LOWRP';
const SCHEME_NAME = '21×26 带调 · 7列同列同韵 M15/19 低右小指（qaz7_s6_m15_low_rp）';
const LAYOUT_ID = 'qaz7_s6_m15_low_rp';
const POLICY = { word2: '21', word3: '12', word4: '23' };
const TONE_ROWS = { '1': 2, '2': 0, '3': 0, '4': 1, '5': 2 };
const KINDS = ['character', 'word2', 'word3', 'word4'];

const readJson = p => JSON.parse(fs.readFileSync(p, 'utf8'));
const sha256 = x => crypto.createHash('sha256').update(typeof x === 'string' || Buffer.isBuffer(x) ? x : JSON.stringify(x)).digest('hex');
const fileHash = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');

// Exact upstream macroxue staggered QWERTY hand-model engine (verified 0-diff vs Huandao in R11!)
const QWERTY = {
  q: [0, 0], w: [1, 0], e: [2, 0], r: [3, 0], t: [4, 0],
  y: [5, 0], u: [6, 0], i: [7, 0], o: [8, 0], p: [9, 0],
  a: [0, 1], s: [1, 1], d: [2, 1], f: [3, 1], g: [4, 1],
  h: [5, 1], j: [6, 1], k: [7, 1], l: [8, 1], ';': [9, 1],
  z: [0, 2], x: [1, 2], c: [2, 2], v: [3, 2], b: [4, 2],
  n: [5, 2], m: [6, 2], ',': [7, 2], '.': [8, 2], '/': [9, 2],
};
const COL_FINGER = [0, 1, 2, 3, 3, 6, 6, 7, 8, 9];
const FINGER_SPEED = [0.6, 0.9, 0.9, 1.0, 1.0, 1.0, 1.0, 0.9, 0.9, 0.6];
const HEAT_KEYS = [
  'q', 'w', 'e', 'r', 't', 'y', 'u', 'i', 'o', 'p',
  'a', 's', 'd', 'f', 'g', 'h', 'j', 'k', 'l', ';',
  'z', 'x', 'c', 'v', 'b', 'n', 'm', ',', '.', '/',
  '[', ']', '\\', "'",
];

function macroDist(x0, y0, x1, y1) {
  if (y0 > 0) x0 += 0.25 + (y0 - 1) * 0.5;
  if (y1 > 0) x1 += 0.25 + (y1 - 1) * 0.5;
  return Math.sqrt((x0 - x1) * (x0 - x1) + (y0 - y1) * (y0 - y1));
}

function evalMacroStrokes(strokes, chars) {
  let time = 0, eff = 0, ov = 0, sameHandHits = 0, lastCol = 0;
  let lh = [0, 0], rh = [0, 0], leftLoad = 0, rightLoad = 0;
  const sameFingerHits = new Array(16).fill(0);
  const diffFingerHits = new Array(16).fill(0);
  const heatMap = Object.fromEntries(HEAT_KEYS.map(k => [k, 0]));
  const rowLoad = [0, 0, 0];
  const fingerLoad = new Array(10).fill(0);

  for (let i = 0; i < strokes.length; i++) {
    const ch = strokes[i];
    const [x, y] = QWERTY[ch];
    const f = COL_FINGER[x];
    let x0, y0, sameHand;
    if (x < 5) {
      sameHand = lastCol < 5;
      x0 = f + lh[0];
      y0 = 1 + lh[1];
      lh = [x - f, y - 1];
      leftLoad++;
    } else {
      sameHand = lastCol >= 5;
      x0 = f + rh[0];
      y0 = 1 + rh[1];
      rh = [x - f, y - 1];
      rightLoad++;
    }
    let d = 0.2;
    if (sameHand) {
      d += macroDist(x0, y0, x, y);
      sameHandHits++;
    } else {
      ov += macroDist(x0, y0, x, y);
    }
    time += d / FINGER_SPEED[f];
    eff += d;
    heatMap[ch]++;
    rowLoad[y]++;
    fingerLoad[f]++;
    if (f === COL_FINGER[lastCol]) {
      sameFingerHits[Math.floor(d)]++;
    } else if (sameHand) {
      diffFingerHits[Math.floor(d)]++;
    }
    lastCol = x;
  }

  const hits = strokes.length;
  const totalDistance = eff + ov;
  return {
    hits,
    chars,
    time,
    effective_distance: eff,
    overlap_distance: ov,
    same_hand_hits: sameHandHits,
    same_finger_hits: sameFingerHits,
    diff_finger_hits: diffFingerHits,
    heat_map: heatMap,
    score: (chars / time) * 200,
    speed: (hits / time) * 100,
    total_distance: totalDistance,
    row_load: rowLoad,
    finger_load: fingerLoad,
    left_load: leftLoad,
    right_load: rightLoad,
    avg_time: time / hits,
    avg_distance: totalDistance / hits,
    avg_effective_distance: eff / hits,
    avg_overlap_distance: ov / hits,
    same_hand_rate: sameHandHits / hits,
    shapeIncluded: false,
    spaceIncluded: false,
    unit: 'relative hand-model cost; not ms',
    strokeSha256: crypto.createHash('sha256').update(strokes).digest('hex'),
    coverage: 1.0,
    pureDoublePinyin: true,
    selectionIncluded: false,
    toneSource: 'highest-weight matching R11 character reading for each frozen corpus char+pinyin token',
  };
}

function replayAllMacro(data, tonedCodes) {
  const pyIndex = new Map(data.pinyin.map((p, i) => [p, i]));
  const reading = new Map();
  for (const [ch, py, tone, weight] of data.characters) {
    const k = `${ch}\0${py}`;
    const prev = reading.get(k);
    if (!prev || weight > prev[1]) reading.set(k, [tone, weight]);
  }
  const out = {};
  for (const [corpusName, corpus] of Object.entries(data.macroxue.corpora)) {
    for (const variant of ['native-punctuation', 'hanzi-only']) {
      const tokens = corpus.tokens.filter(tk => variant === 'native-punctuation' || 'pinyin' in tk);
      const parts = [];
      for (const tk of tokens) {
        if ('key' in tk) {
          parts.push(tk.key);
          continue;
        }
        const py = pyIndex.get(tk.pinyin);
        const tw = reading.get(`${tk.char}\0${py}`);
        assert.ok(tw, `missing corpus tone for ${JSON.stringify(tk)}`);
        const code = tonedCodes[py][tw[0] - 1];
        assert.ok(code, `missing toned code for ${tk.pinyin} tone=${tw[0]}`);
        parts.push(code.toLowerCase());
      }
      out[`${corpusName}|${variant}`] = evalMacroStrokes(parts.join(''), tokens.length);
    }
  }
  return out;
}

function expandState(state, tokenKeys, onsetSpec, decompositionList) {
  const rootOf = d => (d.rhymeBody === '_' ? d.fullFinal : d.rhymeBody);
  const decompByPy = new Map(decompositionList.map(d => [d.pinyin, d]));
  const roots = [...new Set(decompositionList.map(rootOf))].sort();
  const rootIdx = new Map(roots.map((r, i) => [r, i]));
  const finalsByRoot = new Map(roots.map(r => [r, new Set()]));
  for (const d of decompositionList) finalsByRoot.get(rootOf(d)).add(d.fullFinal);

  const flatCodes = tokenKeys.map((tk, i) => {
    const py = tk.slice(0, -1);
    const tone = tk.slice(-1);
    const c1 = state.firstKeys[onsetSpec.tokenAtoms[i]];
    const ri = rootIdx.get(rootOf(decompByPy.get(py)));
    const g = state.partition[ri];
    const row = TONE_ROWS[tone];
    const c2 = state.groupKeys[row][g];
    return c1 + c2;
  });

  const rhymeGroups = [];
  for (let g = 0; g < state.groupKeys[0].length; g++) {
    const grpRoots = [];
    const grpFinals = [];
    for (let ri = 0; ri < roots.length; ri++) {
      if (state.partition[ri] === g) {
        grpRoots.push(roots[ri]);
        for (const f of finalsByRoot.get(roots[ri])) grpFinals.push(f);
      }
    }
    rhymeGroups.push({
      roots: grpRoots,
      finals: [...new Set(grpFinals)].sort(),
    });
  }
  return { flatCodes, rhymeGroups };
}

function runScore(htmlPath, destDir) {
  fs.mkdirSync(destDir, { recursive: true });
  const data = scorer.loadPayload(htmlPath);

  // 1. Verify our macro engine against Huandao's existing macro object in R11 HTML (0-diff!)
  const huandao = data.tonedContractBenchmark.schemes.research['T2126-V52-M4-ec60a3637a99'];
  assert.ok(huandao, 'Huandao baseline not found in R11 HTML');
  const checkMacro = replayAllMacro(data, huandao.tonedCodes);
  for (const key of Object.keys(huandao.macro)) {
    const got = checkMacro[key];
    const expM = huandao.macro[key];
    assert.equal(got.strokeSha256, expM.strokeSha256, `macro sha mismatch on ${key}`);
    assert.ok(Math.abs(got.score - expM.score) < 1e-12, `macro score mismatch on ${key}`);
    assert.ok(Math.abs(got.time - expM.time) < 1e-12, `macro time mismatch on ${key}`);
    assert.deepEqual(got.same_finger_hits, expM.same_finger_hits, `macro sf mismatch on ${key}`);
    assert.deepEqual(got.diff_finger_hits, expM.diff_finger_hits, `macro df mismatch on ${key}`);
    assert.deepEqual(got.heat_map, expM.heat_map, `macro heat mismatch on ${key}`);
    assert.deepEqual(got.finger_load, expM.finger_load, `macro finger_load mismatch on ${key}`);
    assert.deepEqual(got.row_load, expM.row_load, `macro row_load mismatch on ${key}`);
  }
  console.log('Verified bit-exact 0-diff macroxue engine parity across all 4 frozen corpora against Huandao!');

  // 2. Load qaz7_s6_m15_low_rp from verified Stage 6 bundle
  const bundlePath = path.join(ROOT, 'research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json');
  const jsVerPath = path.join(ROOT, 'research/notes/2026-12-01-samecol-2126-stage6-m16-js-verification.json');
  const bundle = readJson(bundlePath);
  const jsVer = readJson(jsVerPath);
  const cand = bundle.candidates.find(c => c.id === LAYOUT_ID);
  const candVer = jsVer.results.find(r => r.id === LAYOUT_ID);
  assert.ok(cand && candVer, `Missing ${LAYOUT_ID} in Stage 6 bundle/verification`);

  const onsetSpec = readJson(path.join(ROOT, 'research/config/toned-2126-v52-onset-atoms.json'));
  const r2Finalists = readJson(path.join(ROOT, 'research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json'));
  const inventory = readJson(path.join(ROOT, 'research/config/ckt-v51-toned-2121-seeds.json'));
  const reference = readJson(path.join(ROOT, 'research/notes/2026-11-18-ckt-v52-all-schemes.json')).references;
  const profilePath = path.join(MAIN, 'research/.cache/ckt-long-code-audit-20261118/error-profile-all-roles.json');

  const tokenKeys = r2Finalists.tokenKeys;
  const decomposition = new Map(inventory.decomposition.map(d => [d.pinyin, d]));
  const { flatCodes, rhymeGroups } = expandState(cand.state, tokenKeys, onsetSpec, inventory.decomposition);
  const tone = toneKeysFromShapeKeys('AEUIO');
  assert.equal(tone, 'IEUAO');
  assert.equal(auxiliarySemantics(tone).shapeKeysByMeaning, 'AEUIO');

  const codes = new Map(tokenKeys.map((t, i) => [t, flatCodes[i]]));
  const fixture = {
    layoutId: SCHEME_ID,
    pinyin: data.pinyin,
    toneKeysByTone: tone,
    shapeKeysByMeaning: 'AEUIO',
    soundKeys: 'BCDFGHJKLMNPQRSTVWXYZ',
    tonedCodes: data.pinyin.map(p => [1, 2, 3, 4, 5].map(t => codes.get(p + t) || null)),
  };
  const atoms = new Map();
  data.pinyin.forEach((p, i) => {
    if (!fixture.tonedCodes[i].some(Boolean)) return;
    const atom = marsFirstAtom(p);
    if (!atoms.has(atom)) atoms.set(atom, { name: atom, initial: marsFirstAtomInitial(atom), pinyin: [] });
    atoms.get(atom).pinyin.push(i);
  });
  fixture.atoms = [...atoms.values()];
  fixture.rhymeAtoms = rhymeGroups.map(group => ({
    ...group,
    name: group.roots.join('-'),
    pinyin: data.pinyin.flatMap((p, i) => (group.finals.includes(decomposition.get(p)?.fullFinal) ? [i] : [])),
  }));

  const ctx = v52Mod.context(data, SNOW, profilePath);
  const ref5 = nativeMod.v5Reference({ data, words: ctx.words, strokes: ctx.strokes, motor: ctx.legacy, snow: SNOW });

  const layoutObj = { tonedCodes: flatCodes, toneRowsByTone: TONE_ROWS, shapeKeysByMeaning: 'AEUIO' };
  const chars = toned.buildCharacterRows(layoutObj, { tokenKeys }, data, tone);
  const adaptedWords = exp.adaptWords(layoutObj, tokenKeys, data, ctx.words);
  const rows = Object.entries(POLICY).flatMap(([kind, order]) =>
    ctx.buildRowsForOrder({ capacity: [21, 26], codeList: flatCodes, tone }, data, adaptedWords, 'keytao', tone, kind, order, model)
  );
  const outcomes = [
    ...model.resolveCompetition(chars, { motorCost: ctx.legacy }),
    ...model.resolveCompetition(rows, { motorCost: ctx.legacy, lengthBalance: exp.BALANCE }),
  ];
  const tracksV51 = Object.fromEntries(KINDS.map(k => [k, ctx.summarize(outcomes.filter(o => o.kind === k))]));
  const scoreV51 = toned.normalizedScore(tracksV51, reference.v51.keytao);
  const summary5 = model.summarizeOutcomes(outcomes, { ...model.DEFAULT_COGNITIVE_PRIOR, pageSize: 6 });
  const filterRows = nativeMod.filterRows(outcomes, fixture, data, ctx.words);
  for (const row of filterRows) {
    if (row[5] === 'word3') row[2] += codes.get(row[1].split(' ')[2].replace(/0$/, '5'))[1];
  }
  assert.equal(filterRows.length, 289644);
  const occupied = new Set(flatCodes);

  const nativeResult = {
    version: 'toned-2126-samecol-r11-v1',
    id: SCHEME_ID,
    name: SCHEME_NAME,
    layoutId: LAYOUT_ID,
    publication: {
      research: true,
      source: 'research/notes/2026-12-01-samecol-2126-stage6-m16-bundle.json',
      sourceSha256: fileHash(bundlePath),
      rhymeGroups,
      toneRowsByTone: TONE_ROWS,
      description: '7列三排同列（QAZ/WSX/EDC/RFV/TGB/YHN/UJM）+2组上中同列（IKN/OLM）；M=15/19（6单根组）、D=2、wy=0；声母 k→C, s→P｜zh→K, ch→V, sh→S｜AEO→R；右小指3.16%，中排35.55%，固定冰雪鹮道辅序21/12/23。',
      policyAudit: {
        scope: 'fixed-huandao-policy-21-12-23',
        policy: ['21', '12', '23'],
        selectionTarget: 'default',
        defaultScore: candVer.cktV52,
        doubleScore: candVer.doubleScoreV52,
        fullPolicies: 1,
        broadRobustnessAudited: false,
      },
      benchmarkComputedForPolicy: POLICY,
      validation: { anchorsVerified: true, tolerance: 1e-9 },
    },
    contract: {
      main: 'tone-in-main 21x26',
      capacity: [21, 26],
      actual: [21, 26],
      rowCounts: [10, 9, 7],
      completion: 'shape-only AEUIO',
      shapeKeysByMeaning: 'AEUIO',
      toneKeysByTone: tone,
      toneDigitsByShapeMeaning: '42310',
      wordAuxiliaryPolicy: POLICY,
      oldR11IndependentToneAuxiliary: false,
    },
    memory: null,
    inventory: {
      legalTonedSyllables: codes.size,
      occupiedBuckets: occupied.size,
      capacity: 546,
      emptyBuckets: 546 - occupied.size,
      qzEmpty: !occupied.has('QZ'),
      zqEmpty: !occupied.has('ZQ'),
    },
    keyboards: {
      soundKeys: fixture.soundKeys,
      ...nativeMod.keyboardSemantics(fixture),
    },
    tonedCodes: fixture.tonedCodes,
    filterRowColumns: ['text', 'readingWithTone0', 'mainCode', 'terminalCode', 'weight', 'kind'],
    filterRows,
    ckt: {
      v5: {
        score: toned.normalizedScore(summary5, ref5),
        policy: POLICY,
        tracks: summary5,
        reference: 'S005 v5; native21x26 routing, declared fixed policy',
      },
      v51: {
        score: scoreV51,
        tracks: tracksV51,
        policy: POLICY,
        reference: 'S005 shape-only v5.1; AUAU/AAAU/AAAA, joint pools, soft-page-fill-v2',
      },
      aggregateV51: nativeMod.weightedAggregate(tracksV51, [
        'motorUpperMs', 'firstAuxRate', 'secondAuxRate', 'thirdAuxRate',
        'selectionRate', 'meanRejectedCandidates', 'meanPageActions', 'meanKeys', 'effectiveMs',
      ]),
    },
    ergonomics: nativeMod.loadSummary(outcomes),
    macro: replayAllMacro(data, fixture.tonedCodes),
  };

  nativeResult.memory = tonedMemoryAudit(nativeResult, data.pinyin, inventory.decomposition);
  assert.equal(nativeResult.memory.lower, 15);
  assert.equal(nativeResult.memory.guard, 19);
  assert.equal(nativeResult.memory.D, 2);
  assert.equal(nativeResult.memory.F, 0);

  const value = v52Mod.evaluateToned(nativeResult, ctx);
  const v52Record = {
    id: SCHEME_ID,
    name: SCHEME_NAME,
    kind: 'tone-in-main',
    contract: { ...nativeResult.contract, routes: value.routes, reference: nativeResult.ckt.v51.reference },
    v51: v52Mod.describe(value.v51, { keytao: reference.v51.keytao }),
    v52: v52Mod.describe(value.v52, { keytao: reference.v52.keytao }),
  };

  assert.ok(Math.abs(scoreV51 - candVer.cktV51) < 1e-9, `v51 mismatch: ${scoreV51} vs ${candVer.cktV51}`);
  assert.ok(Math.abs(v52Record.v52.score - candVer.cktV52) < 1e-9, `v52 mismatch: ${v52Record.v52.score} vs ${candVer.cktV52}`);
  const doubled = t => t.motorUpperMs + 2 * (t.effectiveMs - t.motorUpperMs);
  const doubleScore = 10 * (KINDS.reduce((s, k, i) => s + [1, 3, 1, 1][i] * (doubled(value.v52.keytao[k]) / doubled(reference.v52.keytao[k])) ** 4, 0) / 6) ** 0.25;
  assert.ok(Math.abs(doubleScore - candVer.doubleScoreV52) < 1e-9, `dbl mismatch: ${doubleScore} vs ${candVer.doubleScoreV52}`);

  nativeResult.ckt.v52 = {
    score: v52Record.v52.score,
    policy: POLICY,
    tracks: value.v52.keytao,
    doubleScore,
    reference: 'S005 shape-only v5.2; native21x26 routing',
  };
  nativeResult.ckt.aggregateV52 = v52Record.v52.aggregate;

  const stagedPath = path.join(destDir, 'scheme.json');
  const nativePath = path.join(destDir, 'scheme.native.json');
  fs.writeFileSync(stagedPath, JSON.stringify({ native: nativeResult, fixture, v52Record }));
  fs.writeFileSync(nativePath, JSON.stringify(nativeResult));

  console.log(JSON.stringify({
    id: SCHEME_ID,
    v5: nativeResult.ckt.v5.score,
    v51: scoreV51,
    v52: v52Record.v52.score,
    doubleScore,
    memory: [nativeResult.memory.lower, nativeResult.memory.guard, nativeResult.memory.D],
    dailyMacro: nativeResult.macro['daily|native-punctuation'].score,
    defaultMacro: nativeResult.macro['default|native-punctuation'].score,
    rows: filterRows.length,
  }, null, 2));
}

function runIntegrate(htmlPath, destDir) {
  const source = fs.readFileSync(htmlPath, 'utf8');
  const before = sha256(source);
  const at = source.indexOf('<script id="payload"');
  const start = source.indexOf('>', at) + 1;
  const end = source.indexOf('</script>', start);
  assert.ok(at >= 0 && end > start);

  const data = JSON.parse(zlib.gunzipSync(Buffer.from(source.slice(start, end), 'base64')));
  const pool = data.tonedFilterRowPool;
  assert.equal(pool.version, 1);
  const existing = data.tonedContractBenchmark.schemes.research;

  const protectedTop = Object.fromEntries(
    Object.entries(data)
      .filter(([k]) => !['tonedContractBenchmark', 'tonedFilterRowPool', 'cktV52'].includes(k))
      .map(([k, v]) => [k, sha256(v)])
  );
  const protectedSchemes = Object.fromEntries(
    Object.entries(existing)
      .filter(([id]) => id !== SCHEME_ID)
      .map(([id, v]) => [id, sha256(v)])
  );
  const protectedV52 = Object.fromEntries(
    Object.entries(data.cktV52.schemes)
      .filter(([id]) => id !== SCHEME_ID)
      .map(([id, v]) => [id, sha256(v)])
  );
  const originalPoolCount = pool.rows.length;
  const originalPoolHash = sha256(pool.rows);
  const index = new Map(pool.rows.map((row, i) => [JSON.stringify(row), i]));

  const raw = readJson(path.join(destDir, 'scheme.json'));
  const columns = readJson(path.join(destDir, 'scheme.columns.json'));
  const nativeObj = raw.native;
  assert.equal(nativeObj.id, SCHEME_ID);
  assert.deepEqual(data.pinyin, raw.fixture.pinyin);
  assert.equal(columns.version, 'tone-in-main-column-contracts-v3');
  assert.equal(columns.nativeId, SCHEME_ID);
  const codeDigest = sha256(JSON.stringify(nativeObj.tonedCodes));
  assert.equal(columns.tonedCodesSha256, codeDigest);
  assert.ok(columns.collision, 'Missing columns.collision');
  assert.ok(nativeObj.macro && nativeObj.macro['daily|native-punctuation'], 'Missing macro replay');
  nativeObj.columns = columns;

  const packed = nativeObj.filterRows.map(([text, reading, mainCode, terminal, weight, kind]) => {
    const descriptor = [text, reading, weight, kind];
    const sig = JSON.stringify(descriptor);
    let idx = index.get(sig);
    if (idx === undefined) {
      idx = pool.rows.length;
      pool.rows.push(descriptor);
      index.set(sig, idx);
    }
    return [idx, mainCode, terminal];
  });
  assert.equal(packed.length, 289644);
  nativeObj.filterRowsPacked = { version: 1, rows: packed };
  delete nativeObj.filterRows;

  existing[SCHEME_ID] = nativeObj;
  data.cktV52.schemes[SCHEME_ID] = raw.v52Record;

  // Preservation checks
  assert.equal(sha256(pool.rows.slice(0, originalPoolCount)), originalPoolHash, 'pool prefix altered');
  for (const [id, h] of Object.entries(protectedSchemes)) assert.equal(sha256(existing[id]), h, `unrelated research scheme ${id} altered`);
  for (const [id, h] of Object.entries(protectedV52)) assert.equal(sha256(data.cktV52.schemes[id]), h, `unrelated v52 scheme ${id} altered`);
  for (const [k, h] of Object.entries(protectedTop)) assert.equal(sha256(data[k]), h, `unrelated top-level section ${k} altered`);

  const records = Object.values(data.cktV52.schemes);
  data.cktV52.counts = {
    ...data.cktV52.counts,
    toned: records.filter(r => r.kind === 'tone-in-main').length,
    total: records.length,
  };

  let ui = source.slice(0, start) + '__SAMECOL_M15_LOWRP_PAYLOAD__' + source.slice(end);
  ui = syncPublicationHtml(ui);

  const json = JSON.stringify(data);
  assert.ok(Buffer.byteLength(json) < 500000000, 'decoded payload exceeds 500MB browser string budget');
  const output = ui.replace('__SAMECOL_M15_LOWRP_PAYLOAD__', zlib.gzipSync(json, { mtime: 0 }).toString('base64'));

  assert.equal(sha256(fs.readFileSync(htmlPath)), before, 'HTML changed concurrently');
  const backup = path.join(destDir, `before-${before.slice(0, 12)}.html`);
  if (!fs.existsSync(backup)) fs.copyFileSync(htmlPath, backup);
  const tmp = htmlPath + '.samecol-m15-lowrp.tmp';
  fs.writeFileSync(tmp, output);
  fs.renameSync(tmp, htmlPath);

  const audit = {
    version: 1,
    html: htmlPath,
    beforeSha256: before,
    afterSha256: sha256(output),
    backupPath: backup,
    decodedPayloadBytes: Buffer.byteLength(json),
    preservedResearchSchemes: Object.keys(protectedSchemes).length,
    preservedV52Schemes: Object.keys(protectedV52).length,
    preservedTopLevelSections: Object.keys(protectedTop).length,
    sharedDescriptorsBefore: originalPoolCount,
    sharedDescriptorsAfter: pool.rows.length,
    counts: data.cktV52.counts,
    published: {
      id: SCHEME_ID,
      name: SCHEME_NAME,
      layoutId: LAYOUT_ID,
      memory: { lower: nativeObj.memory.lower, guard: nativeObj.memory.guard, D: nativeObj.memory.D, F: nativeObj.memory.F },
      ckt: { v5: nativeObj.ckt.v5.score, v51: nativeObj.ckt.v51.score, v52: nativeObj.ckt.v52.score, doubleScore: nativeObj.ckt.v52.doubleScore },
      ensemble: columns.ensemble,
      dailyMacro: nativeObj.macro['daily|native-punctuation'].score,
      defaultMacro: nativeObj.macro['default|native-punctuation'].score,
      collision: columns.collision,
    },
  };
  fs.writeFileSync(path.join(destDir, 'integration-audit.json'), JSON.stringify(audit, null, 2) + '\n');
  console.log(JSON.stringify({
    html: htmlPath,
    id: SCHEME_ID,
    beforeSha256: before.slice(0, 12),
    afterSha256: audit.afterSha256.slice(0, 12),
    decodedPayloadBytes: audit.decodedPayloadBytes,
    counts: data.cktV52.counts,
    preservedResearchSchemes: audit.preservedResearchSchemes,
  }, null, 2));
}

function main() {
  const args = process.argv.slice(2);
  const stIdx = args.indexOf('--stage');
  const stage = stIdx >= 0 ? args[stIdx + 1] : 'score';
  const htmlPath = path.join(MAIN, 'a7_CKT_R11.html');
  const destDir = path.join(MAIN, 'a7_CKT_R11_integrated_materials/samecol2126-qaz7-m15-low-rp');
  if (stage === 'score') {
    runScore(htmlPath, destDir);
  } else if (stage === 'integrate') {
    runIntegrate(htmlPath, destDir);
  } else {
    throw new Error(`Unknown stage: ${stage}`);
  }
}

main();
