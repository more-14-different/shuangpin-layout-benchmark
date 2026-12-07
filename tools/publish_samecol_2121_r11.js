'use strict';
// Generalized lossless R11 publisher for same-column-same-rhyme 21x21 toned layouts
// from `research/notes/2026-12-01-samecol-2121-frontier.json` into `a7_CKT_R11.html`.

const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');

const ROOT = path.resolve(__dirname, '..');
const MAIN = path.resolve(ROOT, '../shuangpin-layout-benchmark');

const toned = require(path.join(MAIN, 'tools/score_toned_2121_ckt_v51'));
const nativeMod = require(path.join(MAIN, 'tools/score_snow_jiandao_toned_benchmark'));
const v52Mod = require(path.join(MAIN, 'tools/score_ckt_v52'));
const scorer = require(path.join(MAIN, 'tools/score_completion_ckt_v4'));
const { toneKeysFromShapeKeys, auxiliarySemantics } = require(path.join(MAIN, 'tools/auxiliary_semantics'));
const { marsFirstAtom, marsFirstAtomInitial } = require(path.join(MAIN, 'tools/mars_toned_factorization'));
const { tonedMemoryAudit } = require(path.join(MAIN, 'tools/toned_memory_audit'));
const { syncPublicationHtml } = require(path.join(MAIN, 'tools/sync_keymap_link_colors'));
const { decodeTonedFilterPackedRows, encodeTonedFilterPackedV2 } = require(path.join(MAIN, 'tools/toned_filter_payload'));

const POLICY = { word2: '21', word3: '231', word4: '14' };
const TONE_ROWS = { '1': 2, '2': 1, '3': 1, '4': 0, '5': 2 };
const KINDS = ['character', 'word2', 'word3', 'word4'];

const SPECS = {
  'T2121-VS5-G8-M15-BP': {
    layoutId: 'vsplit5_g8_m15_bothPinky_9210',
    name: '21×21 带调 · 5列同列同韵 M15/20 双低小指（vsplit5_g8_m15_bothPinky_9210）',
    description: '5列三排同列（WSZ/EDX/RFC/TGB/YHN）+中排零合并（J/K/L独占）；G=8、M=15/20（3单根组 i/an/u + 5多根规则）、D=2、wy=0；声母 k→S, p→C｜zh→K, ch→P, sh→E｜AEO→R；左小指9.05%、右小指4.39%、中排39.41%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 5-col G=8 M=15/20 D=2 both-pinky-low (fixed 21/231/14)',
  },
  'T2121-WSX4-G9-M17-BP': {
    layoutId: 'wsx4_m17_bothPinky_9159',
    name: '21×21 带调 · 4列同列同韵 M17/22 双低小指（wsx4_m17_bothPinky_9159）',
    description: '4列指法对齐（WSX/EDC/TGB/YHN）；G=9、M=17/22（5单根+4多根规则，430桶）、D=2、wy=0；声母 k→C, p→S｜zh→K, ch→P, sh→E｜AEO→R；左小指9.03%、右小指4.72%、单指峰值26.30%、同指5.71%、中排38.86%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 4-col wsx4 G=9 M=17/22 D=2 both-pinky-low (fixed 21/231/14)',
  },
  'T2121-WSX4-G9-M18-BP': {
    layoutId: 'wsx4_m18_r5_9159',
    name: '21×21 带调 · 4列同列同韵 M18/22 双低小指（wsx4_m18_r5_9159）',
    description: '4列指法对齐（WSX/EDC/TGB/YHN）；G=9、M=18/22（4单根+5多根规则，434桶）、D=2、wy=0；声母 k→C, p→S｜zh→K, ch→P, sh→E｜AEO→R；左小指9.03%、右小指4.72%、单指峰值26.45%、同指5.64%、中排38.87%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 4-col wsx4 G=9 M=18/22 D=2 both-pinky-low (fixed 21/231/14)',
  },
  'T2121-WSZ4-G9-M16-BP': {
    layoutId: 'wsz4_m16_bothPinky_9183',
    name: '21×21 带调 · 4列同列同韵 M16/22 双低小指（wsz4_m16_bothPinky_9183）',
    description: '4列三排同列（WSZ/EDX/RFC/YHB）；G=9、M=16/22（6单根 ao/i/u/ang/an/a + 3多根规则，429桶）、D=2、wy=0；声母 k→C, p→S｜zh→K, ch→P, sh→E｜AEO→R；左小指9.03%、右小指4.76%、单指峰值25.73%、同指5.57%、中排38.79%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 4-col wsz4 G=9 M=16/22 D=2 both-pinky-low (fixed 21/231/14)',
  },
  'T2121-WSX4-G9-M16-D1': {
    layoutId: 'wsx4_d1_m16_bp_9198',
    name: '21×21 带调 · 4列同列同韵 D1 M16/21 双低小指（wsx4_d1_m16_bp_9198）',
    description: '4列指法对齐（WSX/EDC/TGB/YHN）；仅移1个常规声母 k→S（D=1, wy=0），G=9、M=16/21（5单根+4多根规则，430桶）；zh→K, ch→P, sh→E｜AEO→R；左小指9.05%、右小指5.22%、单指峰值26.28%、同指5.02%、中排39.51%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 4-col wsx4 G=9 M=16/21 D=1 both-pinky-low (fixed 21/231/14)',
  },
  'T2121-FREE0-G8-M15-BP': {
    layoutId: 'free0_m15_bp_9160',
    name: '21×21 带调 · 0列极速 M15/20 436桶 双低小指（free0_m15_bp_9160）',
    description: '0列无约束极限方案（436满占桶！）；G=8、M=15/20（3高兼容单根 i/a/an + 5互补多根规则）、D=2、wy=0；声母 k→C, p→S｜zh→K, ch→P, sh→E｜AEO→R；CKT v5.2=9.1599、2x=8.9008、左小指9.03%、右小指4.41%、中排38.86%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 0-col G=8 M=15/20 D=2 436-bucket both-pinky-low (fixed 21/231/14)',
  },
  'T2121-WSX5P-G8-M15-BP': {
    layoutId: 'wsx5_plm_m15_bp_9188',
    name: '21×21 带调 · 5列不绑Z M15/20 双低小指（wsx5_plm_m15_bp_9188）',
    description: '不绑左小指Z的新5列同列同韵（WSX/EDC/TGB/YHN/PLM）+中排零合并；G=8、M=15/20（3单根 i/an/u + 5多根规则，426桶）、D=2、wy=0；声母 k→C, p→S｜zh→K, ch→P, sh→E｜AEO→R；左小指9.04%、右小指4.39%、单指峰值26.24%、同指5.47%、中排38.77%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 5-col wsx5_plm G=8 M=15/20 D=2 both-pinky-low (fixed 21/231/14)',
  },
  'T2121-WSX5P-G8-M15-RP64': {
    layoutId: 'wsx5_plm_m15_rp64_9163',
    name: '21×21 带调 · 5列不绑Z M15/20 低左指高速（wsx5_plm_m15_rp64_9163）',
    description: '不绑左小指Z的新5列同列同韵（WSX/EDC/TGB/YHN/PLM）+中排零合并；G=8、M=15/20（3单根 i/an/u + 5多根规则，422桶）、D=2、wy=0；声母 k→R, p→S｜zh→P, ch→E, sh→K｜AEO→C；CKT v5.2=9.1625、左小指9.05%、右小指6.37%、单指峰值26.02%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 5-col wsx5_plm G=8 M=15/20 D=2 low-lp zh=P (fixed 21/231/14)',
  },
  'T2121-WSX4-G8-M15-BP': {
    layoutId: 'wsx4_m15_bp_9175',
    name: '21×21 带调 · 4列同列同韵 M15/20 双低小指极速（wsx4_m15_bp_9175）',
    description: '经典4列指法对齐（WSX/EDC/TGB/YHN）+中排零合并；G=8、M=15/20（3单根 i/u/an + 5多根规则，426桶）、D=2、wy=0；声母 k→C, p→S｜zh→K, ch→P, sh→E｜AEO→R；CKT v5.2=9.1751、2x=8.9208、左小指9.035%、右小指4.716%、单指峰值26.26%、同指5.98%、中排38.78%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 4-col wsx4 G=8 M=15/20 D=2 both-pinky-low speed champion (fixed 21/231/14)',
  },
  'T2121-WEP4-G8-M15-BP': {
    layoutId: 'wsx_edc_yhn_plm4_m15_bp_9180',
    name: '21×21 带调 · 4列PLM同韵 M15/20 双低小指（wsx_edc_yhn_plm4_m15_bp_9180）',
    description: '4列同列同韵（WSX/EDC/YHN/PLM，释放TGB）+中排零合并；G=8、M=15/20（3单根 i/u/an + 5多根规则，426桶）、D=2、wy=0；声母 k→C, p→S｜zh→K, ch→P, sh→E｜AEO→R；CKT v5.2=9.1798、2x=8.9294、左小指9.040%、右小指4.389%、单指峰值26.24%、同指5.51%、中排38.77%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 4-col wsx_edc_yhn_plm4 G=8 M=15/20 D=2 both-pinky-low (fixed 21/231/14)',
  },
  'T2121-WSX4-G8-M15-SFB': {
    layoutId: 'wsx4_m15_sfb_9182',
    name: '21×21 带调 · 4列同列同韵 M15/20 低小指低同指（wsx4_m15_sfb_9182）',
    description: '经典4列指法对齐（WSX/EDC/TGB/YHN）+中排零合并；G=8、M=15/20（3单根 i/u/an + 5多根规则，426桶）、D=2、wy=0；声母 k→C, p→S｜zh→K, ch→P, sh→E｜AEO→R；CKT v5.2=9.1822、2x=8.9294、左小指9.040%、右小指4.390%、单指峰值26.24%、同指5.39%、中排38.77%，固定冰雪莲道辅序21/231/14。',
    contractNote: '21x21 tone-in-main 4-col wsx4 G=8 M=15/20 D=2 both-pinky-low low-sfb (fixed 21/231/14)',
  },
};

const readJson = p => JSON.parse(fs.readFileSync(p, 'utf8'));
const sha256 = x => crypto.createHash('sha256').update(typeof x === 'string' || Buffer.isBuffer(x) ? x : JSON.stringify(x)).digest('hex');
const fileHash = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');

function findFrontierCandidate(frontier, layoutId) {
  for (const val of Object.values(frontier)) {
    const arr = Array.isArray(val) ? val : (val && (val.layouts || val.siblings));
    if (Array.isArray(arr)) {
      const hit = arr.find(x => x && x.id === layoutId);
      if (hit) return hit;
    }
  }
  return null;
}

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

function runScore(ids, htmlPath, destDir, inputsDir, snowDir, profilePath) {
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

  const frontierPath = path.join(ROOT, 'research/notes/2026-12-01-samecol-2121-frontier.json');
  const frontier = readJson(frontierPath);
  const frontierHash = fileHash(frontierPath);
  const baseFixture = readJson(path.join(inputsDir, 'fixture.json'));
  const spec = readJson(path.join(inputsDir, 'seeds.json'));
  const inventory = readJson(path.join(MAIN, 'research/config/ckt-v51-toned-2121-seeds.json'));
  const reference = readJson(path.join(MAIN, 'research/notes/2026-11-18-ckt-v52-all-schemes.json')).references;
  const decomposition = new Map(inventory.decomposition.map(d => [d.pinyin, d]));
  assert.deepEqual(baseFixture.pinyin, data.pinyin, 'pinyin order mismatch');

  const tone = toneKeysFromShapeKeys('AVUIO');
  assert.equal(tone, 'IVUAO');
  assert.equal(auxiliarySemantics(tone).shapeKeysByMeaning, 'AVUIO');
  assert.equal(auxiliarySemantics(tone).toneDigitsByShapeMeaning, '42310');

  const ctx = v52Mod.context(data, snowDir, profilePath);
  const ref5 = nativeMod.v5Reference({ data, words: ctx.words, strokes: ctx.strokes, motor: ctx.legacy, snow: snowDir });

  // Verify CKT v5.2 error-profile bit-exact parity against frontier baseline (9.13228954...) & published T2121-VS5-G8-M15-BP
  const liandaoV52Check = v52Mod.describe(v52Mod.evaluateToned(liandao, ctx).v52, { keytao: reference.v52.keytao });
  assert.ok(Math.abs(liandaoV52Check.score - frontier.baseline.scores.cktV52) < 1e-12, `liandao v5.2 drift: ${liandaoV52Check.score} vs ${frontier.baseline.scores.cktV52}`);
  const vs5Pub = data.tonedContractBenchmark.schemes.research['T2121-VS5-G8-M15-BP'];
  if (vs5Pub) {
    const vs5Check = v52Mod.describe(v52Mod.evaluateToned(vs5Pub, ctx).v52, { keytao: reference.v52.keytao });
    assert.ok(Math.abs(vs5Check.score - vs5Pub.ckt.v52.score) < 1e-12, `T2121-VS5-G8-M15-BP v5.2 drift: ${vs5Check.score} vs ${vs5Pub.ckt.v52.score}`);
  }
  console.log(`Verified 0-diff macroxue & v5.2 parity (liandao=${liandaoV52Check.score.toFixed(9)})`);

  const summary = [];
  for (const schemeId of ids) {
    const meta = SPECS[schemeId];
    assert.ok(meta, `Unknown schemeId: ${schemeId}`);
    const cand = findFrontierCandidate(frontier, meta.layoutId);
    assert.ok(cand, `Missing layout ${meta.layoutId} in frontier JSON`);

    const { tokenKeys, flatCodes, matrixTonedCodes, rhymeGroups } = expand2121State(
      cand.state,
      baseFixture,
      spec,
      inventory.decomposition,
    );

    const fixture = {
      layoutId: schemeId,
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

    const layoutObj = { id: schemeId, tonedCodes: flatCodes };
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
      id: schemeId,
      name: meta.name,
      layoutId: meta.layoutId,
      publication: {
        id: schemeId,
        name: meta.name,
        research: true,
        source: 'research/notes/2026-12-01-samecol-2121-frontier.json',
        sourceSha256: frontierHash,
        rhymeGroups,
        toneRowsByTone: TONE_ROWS,
        description: meta.description,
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
    assert.equal(nativeResult.memory.lower, cand.memory.lower, `${schemeId} M_lower mismatch`);
    assert.equal(nativeResult.memory.guard, cand.memory.guard, `${schemeId} M_guard mismatch`);
    assert.equal(nativeResult.memory.D, cand.memory.D, `${schemeId} D mismatch`);
    assert.equal(nativeResult.memory.F, 0, `${schemeId} F != 0`);

    const value = v52Mod.evaluateToned(nativeResult, ctx);
    const v52Record = {
      id: schemeId,
      name: meta.name,
      kind: 'tone-in-main',
      contract: { ...nativeResult.contract, routes: value.routes, reference: nativeResult.ckt.v51.reference },
      v51: v52Mod.describe(value.v51, { keytao: reference.v51.keytao }),
      v52: v52Mod.describe(value.v52, { keytao: reference.v52.keytao }),
    };

    assert.ok(Math.abs(scoreV51 - cand.scores.cktV51) < 1e-5, `${schemeId} v51 mismatch: ${scoreV51} vs ${cand.scores.cktV51}`);
    assert.ok(Math.abs(v52Record.v52.score - cand.scores.cktV52) < 1e-9, `${schemeId} v52 mismatch: ${v52Record.v52.score} vs ${cand.scores.cktV52}`);
    const doubled = t => t.motorUpperMs + 2 * (t.effectiveMs - t.motorUpperMs);
    const doubleScore = 10 * (KINDS.reduce((s, k, i) => s + [1, 3, 1, 1][i] * (doubled(value.v52.keytao[k]) / doubled(reference.v52.keytao[k])) ** 4, 0) / 6) ** 0.25;
    assert.ok(Math.abs(doubleScore - cand.scores.doubledV52) < 1e-9, `${schemeId} dbl mismatch: ${doubleScore} vs ${cand.scores.doubledV52}`);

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

    const subDir = path.join(destDir, schemeId);
    fs.mkdirSync(subDir, { recursive: true });
    fs.writeFileSync(path.join(subDir, 'scheme.json'), JSON.stringify({ native: nativeResult, fixture, v52Record }));
    fs.writeFileSync(path.join(subDir, 'scheme.native.json'), JSON.stringify(nativeResult));
    fs.writeFileSync(path.join(subDir, 'scheme.fixture.json'), JSON.stringify(fixture));

    const item = {
      id: schemeId,
      layoutId: meta.layoutId,
      v5: nativeResult.ckt.v5.score,
      v51: scoreV51,
      v52: v52Record.v52.score,
      doubleScore,
      memory: [nativeResult.memory.lower, nativeResult.memory.guard, nativeResult.memory.D],
      occupiedBuckets: occupied.size,
      dailyMacro: nativeResult.macro['daily|native-punctuation'].score,
      defaultMacro: nativeResult.macro['default|native-punctuation'].score,
      rows: filterRows.length,
    };
    summary.push(item);
    console.log('SCORED:', JSON.stringify(item));
  }
  fs.writeFileSync(path.join(destDir, 'scored-summary.json'), JSON.stringify(summary, null, 2) + '\n');
}

function packFilterRows(filterRows, pool, index) {
  return filterRows.map(([text, reading, mainCode, terminal, weight, kind]) => {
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
}

function runIntegrate(ids, targetHtmlPath, destDir) {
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
  const idSet = new Set(ids);

  const originalPoolCount = pool.rows.length;
  const originalPoolHash = sha256(pool.rows);
  const index = new Map(pool.rows.map((row, i) => [JSON.stringify(row), i]));

  // Losslessly compact non-CR research schemes (T2121-* / T2126-* / CR-LAN-f19a0ad1dc)
  // into filterRowsPacked v2 while leaving all older CR-* schemes bit-exact as v1,
  // giving >90 MB headroom below V8's 536.87 MB string limit with verified SHA-256 round-trip parity.
  const compactedV2Ids = [];
  for (const [id, nativeObj] of Object.entries(existing)) {
    if (idSet.has(id)) continue;
    const shouldCompactV2 = !nativeObj.filterRowsPacked || id.startsWith('T2121-') || id.startsWith('T2126-') || id === 'CR-LAN-f19a0ad1dc';
    if (!shouldCompactV2) continue;
    if (nativeObj.filterRowsPacked?.version === 2) continue;
    const origRows = nativeObj.filterRows
      ? nativeObj.filterRows
      : decodeTonedFilterPackedRows(nativeObj.filterRowsPacked, pool);
    const origRowsHash = sha256(origRows);
    const { filterRows: _fr, filterRowsPacked: _fp, ...metaBefore } = nativeObj;
    const metaHashBefore = sha256(metaBefore);
    const v2 = encodeTonedFilterPackedV2(origRows, pool, index);
    assert.equal(pool.rows.length, originalPoolCount, `Compacting ${id} added unexpected pool descriptors`);
    const roundTrip = decodeTonedFilterPackedRows(v2, pool);
    assert.equal(sha256(roundTrip), origRowsHash, `Lossless v2 round-trip failed for ${id}`);
    nativeObj.filterRowsPacked = v2;
    delete nativeObj.filterRows;
    const { filterRowsPacked: _p2, ...metaAfter } = nativeObj;
    assert.equal(sha256(metaAfter), metaHashBefore, `Metadata mutated while compacting ${id}`);
    compactedV2Ids.push(id);
  }

  const protectedTop = Object.fromEntries(
    Object.entries(data)
      .filter(([k]) => !['tonedContractBenchmark', 'tonedFilterRowPool', 'cktV52'].includes(k))
      .map(([k, v]) => [k, sha256(v)])
  );
  const protectedSchemes = Object.fromEntries(
    Object.entries(existing)
      .filter(([id]) => !idSet.has(id))
      .map(([id, v]) => [id, sha256(v)])
  );
  const protectedV52 = Object.fromEntries(
    Object.entries(data.cktV52.schemes)
      .filter(([id]) => !idSet.has(id))
      .map(([id, v]) => [id, sha256(v)])
  );

  const publishedDetails = [];
  for (const schemeId of ids) {
    const meta = SPECS[schemeId];
    assert.ok(meta, `Unknown schemeId: ${schemeId}`);
    const subDir = path.join(destDir, schemeId);
    const raw = readJson(path.join(subDir, 'scheme.json'));
    const columns = readJson(path.join(subDir, 'scheme.columns.json'));
    const nativeObj = raw.native;
    assert.equal(nativeObj.id, schemeId);
    assert.deepEqual(data.pinyin, raw.fixture.pinyin);
    assert.equal(columns.version, 'tone-in-main-column-contracts-v3');
    assert.equal(columns.nativeId, schemeId);
    assert.equal(columns.tonedCodesSha256, sha256(JSON.stringify(nativeObj.tonedCodes)));
    assert.ok(columns.collision, `Missing columns.collision for ${schemeId}`);
    nativeObj.columns = columns;

    const origHash = sha256(nativeObj.filterRows);
    const packedV2 = encodeTonedFilterPackedV2(nativeObj.filterRows, pool, index);
    assert.equal(sha256(decodeTonedFilterPackedRows(packedV2, pool)), origHash, `v2 round-trip failed for ${schemeId}`);
    nativeObj.filterRowsPacked = packedV2;
    delete nativeObj.filterRows;

    existing[schemeId] = nativeObj;
    data.cktV52.schemes[schemeId] = raw.v52Record;

    data.cktV52.extensions = (data.cktV52.extensions || []).filter(e => e.id !== schemeId);
    data.cktV52.extensions.push({
      id: schemeId,
      source: 'research/notes/2026-12-01-samecol-2121-frontier.json',
      score: nativeObj.ckt.v52.score,
      contract: meta.contractNote,
    });

    publishedDetails.push({
      id: schemeId,
      name: meta.name,
      layoutId: meta.layoutId,
      memory: { lower: nativeObj.memory.lower, guard: nativeObj.memory.guard, D: nativeObj.memory.D, F: nativeObj.memory.F },
      ckt: { v5: nativeObj.ckt.v5.score, v51: nativeObj.ckt.v51.score, v52: nativeObj.ckt.v52.score, doubleScore: nativeObj.ckt.v52.doubleScore },
      ensemble: columns.ensemble,
      dailyMacro: nativeObj.macro['daily|native-punctuation'].score,
      defaultMacro: nativeObj.macro['default|native-punctuation'].score,
      collision: columns.collision,
    });
  }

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

  let ui = source.slice(0, start) + '__SAMECOL_2121_BATCH_PAYLOAD__' + source.slice(end);
  // Sync inline restoreTonedFilterPayload in HTML so browser decodes both v1 and v2 seamlessly!
  const payloadSrc = fs.readFileSync(path.join(MAIN, 'tools/toned_filter_payload.js'), 'utf8');
  const inlineHelper = payloadSrc
    .replace(/^'use strict';\r?\n/, '')
    .replace(/\r?\nif\(typeof module!=='undefined'\)module\.exports=.*$/s, '')
    .trim();
  if (!ui.includes(inlineHelper)) {
    const fnStart = ui.indexOf('function restoreTonedFilterPayload(data)');
    assert.ok(fnStart >= 0, 'Missing inline restoreTonedFilterPayload in HTML');
    const endRe = /delete data\.tonedFilterRowPool;return data;\r?\n\}/g;
    endRe.lastIndex = fnStart;
    const mEnd = endRe.exec(ui);
    assert.ok(mEnd, 'Missing end of inline restoreTonedFilterPayload in HTML');
    const prevHelperStart = ui.indexOf('function decodeTonedFilterPackedRows', Math.max(0, fnStart - 2000));
    const replaceFrom = prevHelperStart >= 0 && prevHelperStart < fnStart ? prevHelperStart : fnStart;
    ui = ui.slice(0, replaceFrom) + inlineHelper + ui.slice(mEnd.index + mEnd[0].length);
  }
  ui = syncPublicationHtml(ui);

  const json = JSON.stringify(data);
  const decodedBytes = Buffer.byteLength(json);
  assert.ok(decodedBytes < 525000000, `decoded payload ${decodedBytes} too close to V8 536MB string cap`);
  const output = ui.replace('__SAMECOL_2121_BATCH_PAYLOAD__', zlib.gzipSync(json, { mtime: 0 }).toString('base64'));

  assert.equal(sha256(fs.readFileSync(targetHtmlPath, 'utf8')), beforeHash, 'HTML changed concurrently');
  const tmp = targetHtmlPath + '.samecol-2121-batch.tmp';
  fs.writeFileSync(tmp, output);
  fs.renameSync(tmp, targetHtmlPath);

  const audit = {
    version: 3,
    html: targetHtmlPath,
    publishedSchemeIds: ids,
    compactedToV2Ids: compactedV2Ids,
    previousHtmlSha256: beforeHash,
    afterSha256: sha256(output),
    decodedPayloadBytes: decodedBytes,
    preservedResearchSchemes: Object.keys(protectedSchemes).length,
    preservedV52Schemes: Object.keys(protectedV52).length,
    preservedTopLevelSections: Object.keys(protectedTop).length,
    sharedDescriptorsBefore: originalPoolCount,
    sharedDescriptorsAfter: pool.rows.length,
    counts: data.cktV52.counts,
    published: publishedDetails,
  };
  fs.writeFileSync(path.join(destDir, 'integration-audit.json'), JSON.stringify(audit, null, 2) + '\n');
  console.log(JSON.stringify({
    html: targetHtmlPath,
    published: ids,
    compactedToV2Count: compactedV2Ids.length,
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
  const ids = getArg('--ids', 'T2121-WSX4-G9-M17-BP,T2121-WSX4-G9-M18-BP,T2121-WSZ4-G9-M16-BP,T2121-WSX4-G9-M16-D1')
    .split(',')
    .map(s => s.trim())
    .filter(Boolean);
  const htmlPath = path.resolve(getArg('--html', path.join(MAIN, 'a7_CKT_R11.html')));
  const destDir = path.resolve(getArg('--dest', path.join(ROOT, 'research/.cache/publish-batch4')));
  const inputsDir = path.resolve(getArg('--inputs', path.join(destDir, 'inputs')));
  const snowDir = path.resolve(getArg('--snow', path.join(destDir, 'snow-v0314')));
  const profilePath = path.resolve(getArg('--profile', path.join(destDir, 'error-profile-all-roles.json')));

  if (stage === 'score') {
    runScore(ids, htmlPath, destDir, inputsDir, snowDir, profilePath);
  } else if (stage === 'integrate') {
    runIntegrate(ids, htmlPath, destDir);
  } else {
    throw new Error(`Unknown stage: ${stage}`);
  }
}

main();
