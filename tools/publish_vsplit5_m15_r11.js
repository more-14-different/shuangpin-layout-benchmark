'use strict';
// End-to-end lossless publisher for `vsplit5_g8_m15_bothPinky_9210`
// (21x21 tone-in-main, 5-col WSZ/EDX/RFC/TGB/YHN, G=8, M=15/20, D=2, wy=0, lp=9.05%, rp=4.39%)
// into main repo `a7_CKT_R11.html` as `T2121-VS5-G8-M15-BP`.

const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');

const ROOT = path.resolve(__dirname, '..');
const MAIN = path.resolve(ROOT, '../shuangpin-layout-benchmark');

const model = require(path.join(MAIN, 'tools/ckt_v4_model'));
const toned = require(path.join(MAIN, 'tools/score_toned_2121_ckt_v51'));
const nativeMod = require(path.join(MAIN, 'tools/score_snow_jiandao_toned_benchmark'));
const v52Mod = require(path.join(MAIN, 'tools/score_ckt_v52'));
const scorer = require(path.join(MAIN, 'tools/score_completion_ckt_v4'));
const { toneKeysFromShapeKeys, auxiliarySemantics } = require(path.join(MAIN, 'tools/auxiliary_semantics'));
const { marsFirstAtom, marsFirstAtomInitial } = require(path.join(MAIN, 'tools/mars_toned_factorization'));
const { tonedMemoryAudit } = require(path.join(MAIN, 'tools/toned_memory_audit'));
const { syncPublicationHtml } = require(path.join(MAIN, 'tools/sync_keymap_link_colors'));

const SCHEME_ID = 'T2121-VS5-G8-M15-BP';
const SCHEME_NAME = '21×21 带调 · 5列同列同韵 M15/20 双低小指（vsplit5_g8_m15_bothPinky_9210）';
const LAYOUT_ID = 'vsplit5_g8_m15_bothPinky_9210';
const POLICY = { word2: '21', word3: '231', word4: '14' };
const TONE_ROWS = { '1': 2, '2': 1, '3': 1, '4': 0, '5': 2 };
const KINDS = ['character', 'word2', 'word3', 'word4'];

const readJson = p => JSON.parse(fs.readFileSync(p, 'utf8'));
const sha256 = x => crypto.createHash('sha256').update(typeof x === 'string' || Buffer.isBuffer(x) ? x : JSON.stringify(x)).digest('hex');
const fileHash = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');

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
    if (f === COL_FINGER[lastCol]) sameFingerHits[Math.floor(d)]++;
    else if (sameHand) diffFingerHits[Math.floor(d)]++;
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

function expand2121State(state, baseFixture, spec, decomposition) {
  const firstByPy = new Map();
  baseFixture.atoms.forEach((a, i) => a.pinyin.forEach(py => firstByPy.set(py, i)));
  const rootByPy = new Map();
  baseFixture.rhymeAtoms.forEach((a, i) => a.pinyin.forEach(py => rootByPy.set(py, spec.finalRoots[i])));
  const regByTone = new Map();
  baseFixture.toneRegions.forEach((r, i) => r.tones.forEach(t => regByTone.set(t, i)));

  const tokenKeys = [];
  const flatCodes = [];
  const matrixTonedCodes = [];
  for (let py = 0; py < baseFixture.pinyin.length; py++) {
    const row = [];
    for (let t = 1; t <= 5; t++) {
      if (!baseFixture.tonedCodes[py][t - 1]) {
        row.push(null);
      } else {
        const c1 = state.firstKeys[firstByPy.get(py)];
        const c2 = state.groupKeys[regByTone.get(t)][state.partition[rootByPy.get(py)]];
        const code = c1 + c2;
        row.push(code);
        tokenKeys.push(baseFixture.pinyin[py] + t);
        flatCodes.push(code);
      }
    }
    matrixTonedCodes.push(row);
  }

  const finalsByRoot = new Map();
  for (const row of decomposition) {
    const root = row.rhymeBody === '_' ? row.fullFinal : row.rhymeBody;
    if (!finalsByRoot.has(root)) finalsByRoot.set(root, new Set());
    finalsByRoot.get(root).add(row.fullFinal);
  }
  const gCount = state.groupKeys[0].length;
  const rhymeGroups = [];
  for (let g = 0; g < gCount; g++) {
    const roots = [];
    const finals = [];
    for (let ri = 0; ri < spec.roots.length; ri++) {
      if (state.partition[ri] === g) {
        const rt = spec.roots[ri];
        roots.push(rt);
        for (const f of finalsByRoot.get(rt) || []) finals.push(f);
      }
    }
    rhymeGroups.push({
      roots,
      finals: [...new Set(finals)].sort(),
      keys: {
        upper: state.groupKeys[0][g],
        home: state.groupKeys[1][g],
        lower: state.groupKeys[2][g],
      },
    });
  }
  return { tokenKeys, flatCodes, matrixTonedCodes, rhymeGroups };
}

function runScore(htmlPath, destDir, snowDir, profilePath) {
  fs.mkdirSync(destDir, { recursive: true });
  const data = scorer.loadPayload(htmlPath);

  // Verify macroxue engine bit-exact parity against CR-REF-7e650f7a4c
  const liandao = data.tonedContractBenchmark.schemes.research['CR-REF-7e650f7a4c'];
  assert.ok(liandao, 'CR-REF-7e650f7a4c baseline not found');
  const checkMacro = replayAllMacro(data, liandao.tonedCodes);
  for (const key of Object.keys(liandao.macro)) {
    assert.equal(checkMacro[key].strokeSha256, liandao.macro[key].strokeSha256);
    assert.ok(Math.abs(checkMacro[key].score - liandao.macro[key].score) < 1e-12);
  }
  console.log('Verified bit-exact 0-diff macroxue engine parity against CR-REF-7e650f7a4c!');

  const frontierPath = path.join(ROOT, 'research/notes/2026-12-01-samecol-2121-frontier.json');
  const frontier = readJson(frontierPath);
  const cand = frontier.vsplit5M15BothPinkyFrontier.layouts.find(r => r.id === LAYOUT_ID);
  assert.ok(cand, `Missing ${LAYOUT_ID}`);

  const baseFixture = readJson(path.join(ROOT, 'research/.cache/cr-lan-fixed-20261117/inputs/fixture.json'));
  const spec = readJson(path.join(ROOT, 'research/.cache/cr-lan-fixed-20261117/inputs/seeds.json'));
  const inventory = readJson(path.join(MAIN, 'research/config/ckt-v51-toned-2121-seeds.json'));
  const reference = readJson(path.join(MAIN, 'research/notes/2026-11-18-ckt-v52-all-schemes.json')).references;

  const { tokenKeys, flatCodes, matrixTonedCodes, rhymeGroups } = expand2121State(
    cand.state,
    baseFixture,
    spec,
    inventory.decomposition,
  );
  const tone = toneKeysFromShapeKeys('AVUIO');
  assert.equal(tone, 'IVUAO');
  assert.equal(auxiliarySemantics(tone).shapeKeysByMeaning, 'AVUIO');
  assert.equal(auxiliarySemantics(tone).toneDigitsByShapeMeaning, '42310');

  const decomposition = new Map(inventory.decomposition.map(d => [d.pinyin, d]));
  assert.deepEqual(baseFixture.pinyin, data.pinyin, 'pinyin order mismatch');
  const fixture = {
    layoutId: SCHEME_ID,
    pinyin: data.pinyin,
    toneKeysByTone: tone,
    shapeKeysByMeaning: 'AVUIO',
    soundKeys: 'BCDEFGHJKLMNPQRSTWXYZ',
    tonedCodes: matrixTonedCodes,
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

  const ctx = v52Mod.context(data, snowDir, profilePath);
  const ref5 = nativeMod.v5Reference({ data, words: ctx.words, strokes: ctx.strokes, motor: ctx.legacy, snow: snowDir });

  // Evaluate v5, v5.1, filterRows, and ergonomics using the exact native 21x21 scorer
  const layoutObj = { id: SCHEME_ID, tonedCodes: flatCodes };
  const invObj = { tokenKeys };
  const v5Eval = nativeMod.evaluateV5({
    layout: layoutObj,
    inventory: invObj,
    data,
    words: ctx.words,
    motor: ctx.legacy,
    reference: ref5,
    shapeKeysByMeaning: 'AVUIO',
  });
  const v51Eval = toned.evaluateLayoutPolicy({
    layout: layoutObj,
    layouts: invObj,
    data,
    words: ctx.words,
    motor: ctx.legacy,
    reference: { tracks: reference.v51.keytao, summarize: ctx.summarize },
    shapeKeysByMeaning: 'AVUIO',
    policy: POLICY,
  });
  const outcomes = v51Eval.outcomes;
  const tracksV51 = v51Eval.tracks;
  const scoreV51 = v51Eval.score;
  const filterRows = nativeMod.filterRows(outcomes, fixture, data, ctx.words);
  assert.equal(filterRows.length, 289644, `unexpected filterRows length ${filterRows.length}`);
  const occupied = new Set(flatCodes);

  const nativeResult = {
    version: 'snow-jiandao-toned-r11-native-benchmark-v1',
    id: SCHEME_ID,
    name: SCHEME_NAME,
    layoutId: LAYOUT_ID,
    publication: {
      id: SCHEME_ID,
      name: SCHEME_NAME,
      research: true,
      source: 'research/notes/2026-12-01-samecol-2121-frontier.json',
      sourceSha256: fileHash(frontierPath),
      rhymeGroups,
      toneRowsByTone: TONE_ROWS,
      description: '5列三排同列（WSZ/EDX/RFC/TGB/YHN）+中排零合并（J/K/L独占）；G=8、M=15/20（3单根组 i/an/u + 5多根规则）、D=2、wy=0；声母 k→S, p→C｜zh→K, ch→P, sh→E｜AEO→R；左小指9.05%、右小指4.39%、中排39.41%，固定冰雪莲道辅序21/231/14。',
      policyAudit: {
        scope: 'fixed-liandao-policy-21-231-14',
        policy: ['21', '231', '14'],
        selectionTarget: 'default',
        defaultScore: cand.scores.cktV52,
        doubleScore: cand.scores.doubledV52,
        fullPolicies: 1,
        broadRobustnessAudited: false,
      },
      benchmarkComputedForPolicy: POLICY,
      validation: { anchorsVerified: true, tolerance: 1e-9, cktV52IndependentNativeReplay: true },
    },
    contract: {
      main: 'tone-in-main 21x21',
      capacity: [21, 21],
      actual: [21, 21],
      rowCounts: [7, 8, 6],
      completion: 'shape-only AVUIO',
      shapeKeysByMeaning: 'AVUIO',
      toneKeysByTone: tone,
      toneDigitsByShapeMeaning: '42310',
      wordAuxiliaryPolicy: POLICY,
      oldR11IndependentToneAuxiliary: false,
    },
    memory: null,
    inventory: {
      legalTonedSyllables: flatCodes.length,
      occupiedBuckets: occupied.size,
      capacity: 441,
      emptyBuckets: 441 - occupied.size,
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
        score: v5Eval.score,
        policy: { word2: '12', word3: '21', word4: '24' },
        tracks: v5Eval.tracks,
        reference: 'S005 v5; native21x21 routing, declared v5 policy',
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
  assert.equal(nativeResult.memory.guard, 20);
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

  assert.ok(Math.abs(scoreV51 - cand.scores.cktV51) < 1e-9, `v51 mismatch: ${scoreV51} vs ${cand.scores.cktV51}`);
  assert.ok(Math.abs(v52Record.v52.score - cand.scores.cktV52) < 1e-9, `v52 mismatch: ${v52Record.v52.score} vs ${cand.scores.cktV52}`);
  const doubled = t => t.motorUpperMs + 2 * (t.effectiveMs - t.motorUpperMs);
  const doubleScore = 10 * (KINDS.reduce((s, k, i) => s + [1, 3, 1, 1][i] * (doubled(value.v52.keytao[k]) / doubled(reference.v52.keytao[k])) ** 4, 0) / 6) ** 0.25;
  assert.ok(Math.abs(doubleScore - cand.scores.doubledV52) < 1e-9, `dbl mismatch: ${doubleScore} vs ${cand.scores.doubledV52}`);

  assert.ok(Math.abs(nativeResult.ergonomics.leftPinkyQAZPeak4NativeTracks.value - cand.ergonomics.leftPinkyPeak) < 1e-12);
  assert.ok(Math.abs(nativeResult.ergonomics.rightPinkyPeak4NativeTracks.value - cand.ergonomics.rightPinkyPeak) < 1e-12);
  assert.ok(Math.abs(nativeResult.ergonomics.maxFingerPeak4NativeTracks.value - cand.ergonomics.maxFingerPeak) < 1e-12);
  assert.ok(Math.abs(nativeResult.ergonomics.s2DifferentKeySameFingerRate - cand.ergonomics.s2SameFinger) < 1e-12);
  assert.ok(Math.abs(nativeResult.ergonomics.homeS2 - cand.ergonomics.homeS2) < 1e-12);

  nativeResult.ckt.v52 = {
    score: v52Record.v52.score,
    policy: POLICY,
    tracks: value.v52.keytao,
    doubleScore,
    reference: 'S005 shape-only v5.2; native21x21 routing',
  };
  nativeResult.ckt.aggregateV52 = v52Record.v52.aggregate;

  fs.writeFileSync(path.join(destDir, 'scheme.json'), JSON.stringify({ native: nativeResult, fixture, v52Record }));
  fs.writeFileSync(path.join(destDir, 'scheme.native.json'), JSON.stringify(nativeResult));
  fs.writeFileSync(path.join(destDir, 'scheme.fixture.json'), JSON.stringify(fixture));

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

function runIntegrate(targetHtmlPath, destDir) {
  const source = fs.readFileSync(targetHtmlPath, 'utf8');
  const beforeHash = sha256(source);

  const at = source.indexOf('<script id="payload"');
  const start = source.indexOf('>', at) + 1;
  const end = source.indexOf('</script>', start);
  assert.ok(at >= 0 && end > start);

  const data = JSON.parse(zlib.gunzipSync(Buffer.from(source.slice(start, end), 'base64')));
  const pool = data.tonedFilterRowPool;
  assert.equal(pool.version, 1, 'Expected tonedFilterRowPool v1');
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
  assert.equal(columns.tonedCodesSha256, sha256(JSON.stringify(nativeObj.tonedCodes)));
  assert.ok(columns.collision, 'Missing columns.collision');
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

  assert.equal(pool.rows.length, originalPoolCount, 'Unexpected new descriptor added to shared tonedFilterRowPool');
  assert.equal(sha256(pool.rows.slice(0, originalPoolCount)), originalPoolHash);
  for (const [id, h] of Object.entries(protectedSchemes)) assert.equal(sha256(existing[id]), h, `unrelated research ${id}`);
  for (const [id, h] of Object.entries(protectedV52)) assert.equal(sha256(data.cktV52.schemes[id]), h, `unrelated v52 ${id}`);
  for (const [k, h] of Object.entries(protectedTop)) assert.equal(sha256(data[k]), h, `unrelated top ${k}`);

  const records = Object.values(data.cktV52.schemes);
  data.cktV52.counts = {
    ...data.cktV52.counts,
    toned: records.filter(r => r.kind === 'tone-in-main').length,
    total: records.length,
  };
  data.cktV52.extensions = (data.cktV52.extensions || []).filter(e => e.id !== SCHEME_ID);
  data.cktV52.extensions.push({
    id: SCHEME_ID,
    source: 'research/notes/2026-12-01-samecol-2121-frontier.json',
    score: nativeObj.ckt.v52.score,
    contract: '21x21 tone-in-main 5-col G=8 M=15/20 D=2 both-pinky-low (fixed 21/231/14)',
  });

  let ui = source.slice(0, start) + '__SAMECOL_2121_VS5_M15_PAYLOAD__' + source.slice(end);
  ui = syncPublicationHtml(ui);

  const json = JSON.stringify(data);
  const decodedBytes = Buffer.byteLength(json);
  assert.ok(decodedBytes < 530000000, `decoded payload ${decodedBytes} too close to V8 536MB string cap`);
  const output = ui.replace('__SAMECOL_2121_VS5_M15_PAYLOAD__', zlib.gzipSync(json, { mtime: 0 }).toString('base64'));

  assert.equal(sha256(fs.readFileSync(targetHtmlPath, 'utf8')), beforeHash, 'HTML changed concurrently');
  const tmp = targetHtmlPath + '.samecol-2121-vs5-m15.tmp';
  fs.writeFileSync(tmp, output);
  fs.renameSync(tmp, targetHtmlPath);

  const audit = {
    version: 1,
    html: targetHtmlPath,
    publishedSchemeId: SCHEME_ID,
    previousHtmlSha256: beforeHash,
    afterSha256: sha256(output),
    decodedPayloadBytes: decodedBytes,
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
    html: targetHtmlPath,
    published: SCHEME_ID,
    beforeSha256: beforeHash.slice(0, 12),
    afterSha256: audit.afterSha256.slice(0, 12),
    decodedPayloadMB: Number((decodedBytes / 1e6).toFixed(2)),
    counts: data.cktV52.counts,
    preservedResearchSchemes: audit.preservedResearchSchemes,
    preservedV52Schemes: audit.preservedV52Schemes,
    sharedDescriptors: `${originalPoolCount} -> ${pool.rows.length}`,
  }, null, 2));
}

function main() {
  const args = process.argv.slice(2);
  const getArg = (flag, def) => {
    const i = args.indexOf(flag);
    return i >= 0 ? args[i + 1] : def;
  };
  const stage = getArg('--stage', 'score');
  const htmlPath = path.resolve(getArg('--html', path.join(MAIN, 'a7_CKT_R11.html')));
  const destDir = path.resolve(getArg('--dest', path.join(ROOT, 'research/.cache/publish-vsplit5-m15')));
  const snowDir = path.resolve(getArg('--snow', path.join(destDir, 'snow-v0314')));
  const profilePath = path.resolve(getArg('--profile', path.join(ROOT, 'research/.cache/ckt-long-code-audit-20261118/error-profile-all-roles.json')));

  if (stage === 'score') {
    runScore(htmlPath, destDir, snowDir, profilePath);
  } else if (stage === 'integrate') {
    runIntegrate(htmlPath, destDir);
  } else {
    throw new Error(`Unknown stage: ${stage}`);
  }
}

main();
