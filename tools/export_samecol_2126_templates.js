'use strict';
// Stage 0 helper: export exact 21x26 CKT v5.2 templates directly from a7_CKT_R11.html
// and rime-snow-pinyin/snow_pinyin.base.dict.yaml, and independently verify production
// 冰雪鹮道 (T2126-V52-M4-ec60a3637a99) in native JS (CKT v5.2, v5.1, doubleScore, M-T1, ergonomics).
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');

const exp = require('./explore_toned_2126');
const toned = require('./score_toned_2121_ckt_v51');
const corpus = require('./score_completion_ckt_v4');
const model = require('./ckt_v4_model');
const native = require('./score_snow_jiandao_toned_benchmark');
const { blockErrorMotor } = require('./ckt_block_error');
const { toneKeysFromShapeKeys, auxiliarySemantics, physicalShape } = require('./auxiliary_semantics');
const { tonedMemoryAudit } = require('./toned_memory_audit');

const ROOT = path.resolve(__dirname, '..');
const MAIN = path.resolve(ROOT, '../shuangpin-layout-benchmark');
const SNOW = 'D:/C2D/Documents/rime-snow-pinyin';
const KINDS = ['character', 'word2', 'word3', 'word4'];
const WEIGHTS = [1, 3, 1, 1];

const read = p => JSON.parse(fs.readFileSync(p, 'utf8'));
const hash = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');

function main() {
  const htmlPath = path.join(MAIN, 'a7_CKT_R11.html');
  const profilePath = path.join(MAIN, 'research/.cache/ckt-long-code-audit-20261118/error-profile-all-roles.json');
  const roleTablePath = path.join(MAIN, 'tools/ckt_v4_upstream_role_tables.json');
  const baseDictPath = path.join(SNOW, 'snow_pinyin.base.dict.yaml');
  const huandaoMapPath = path.join(SNOW, 'config/snow-zhudao-mapping.json');
  const pubPath = path.join(ROOT, 'research/notes/2026-11-18-ckt-v52-all-schemes.json');
  const r2FinalistsPath = path.join(ROOT, 'research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json');
  const invPath = path.join(ROOT, 'research/config/ckt-v51-toned-2121-seeds.json');

  const data = corpus.loadPayload(htmlPath);
  const words = corpus.multiwords(baseDictPath, data, 0.99);
  const snapshot = read(roleTablePath);
  const errorProfile = read(profilePath);
  const pub = read(pubPath);
  const r2Finalists = read(r2FinalistsPath);
  const huandaoCfg = read(huandaoMapPath);
  const inv = read(invPath);

  const tokenKeys = r2Finalists.tokenKeys;
  assert.equal(tokenKeys.length, 1407);

  // Verify snow-zhudao-mapping.json referenceTonedCodes match R2 D1 finalist 100%
  const d1 = r2Finalists.layouts.find(l => l.id === 'T2126-V52-R2-ec60a3637a99');
  assert.ok(d1, 'Missing T2126-V52-R2-ec60a3637a99 in R2 finalists');
  assert.equal(huandaoCfg.id, 'T2126-V52-M4-ec60a3637a99');
  for (let i = 0; i < tokenKeys.length; i++) {
    const tk = tokenKeys[i];
    const prodCode = huandaoCfg.referenceTonedCodes[tk];
    assert.ok(prodCode, 'Missing token in snow-zhudao-mapping.json: ' + tk);
    assert.equal(prodCode.toUpperCase(), d1.tonedCodes[i], 'Code mismatch at ' + tk);
  }
  console.log('1,407 referenceTonedCodes match production snow-zhudao-mapping.json 100%!');

  // Auxiliary semantics round-trip check
  const aux = auxiliarySemantics('IEUAO');
  assert.equal(aux.shapeKeysByMeaning, 'AEUIO');
  assert.equal(toneKeysFromShapeKeys('AEUIO'), 'IEUAO');
  assert.equal(aux.toneDigitsByShapeMeaning, '42310');

  // Export exact templates.bin (10 int32s per row, matching audit_toned_2126_v52.js)
  const byToken = new Map(tokenKeys.map((t, i) => [t, i]));
  const common = new Set(data.base.map(([i]) => i));
  const records = [];
  const tokenOf = (py, t) => {
    const i = byToken.get(data.pinyin[py] + (t === 0 ? 5 : t));
    assert.notEqual(i, undefined);
    return i;
  };
  for (const [text, py, t, weight, isCommon] of data.characters) {
    if (!isCommon || !(weight > 0) || corpus.FIXED_ONE_KEY.has(text) || !common.has(py)) continue;
    const shape = physicalShape(data.shapes.snowshape[text], 'IEUAO');
    if (shape.length < 2) continue;
    records.push({
      id: `c:${text}:${py}`,
      kind: 0,
      weight,
      tokens: [tokenOf(py, t)],
      aux: [...shape.slice(0, 2)],
    });
  }
  for (const kind of KINDS.slice(1)) {
    words[kind].forEach((w, i) => {
      records.push({
        id: `${kind === 'word2' ? 'w2' : kind}:${i}`,
        kind: KINDS.indexOf(kind),
        weight: w.weight,
        tokens: w.py.map((py, j) => tokenOf(py, w.tones[j])),
        aux: [...w.text].map(c => physicalShape(data.shapes.snowshape[c], 'IEUAO')[0]),
      });
    });
  }
  records.sort((a, b) => b.weight - a.weight || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));

  const packed = new Int32Array(records.length * 10);
  let at = 0;
  for (const r of records) {
    assert.ok(Number.isInteger(r.weight) && r.weight <= 2147483647);
    packed[at++] = r.kind;
    packed[at++] = r.weight;
    for (let j = 0; j < 4; j++) packed[at++] = r.tokens[j] ?? -1;
    for (let j = 0; j < 4; j++) packed[at++] = r.aux[j] ? r.aux[j].charCodeAt(0) - 65 : -1;
  }

  const outDir = path.join(ROOT, 'research/.cache/toned-2126-samecol');
  fs.mkdirSync(outDir, { recursive: true });
  const bytes = Buffer.from(packed.buffer);
  const binPath = path.join(outDir, 'templates.bin');
  fs.writeFileSync(binPath, bytes);

  // Also run independent native JS evaluation of 冰雪鹮道 for CKT v5.2 and v5.1
  const motorV52 = model.projectedMotor(
    blockErrorMotor(snapshot, errorProfile),
    snapshot.keys,
    data.ckt.calibration.extension_maps,
  );
  const motorV51 = model.projectedMotor(
    model.upstreamMotor(snapshot),
    snapshot.keys,
    data.ckt.calibration.extension_maps,
  );
  const summarize = require(path.join(SNOW, 'scripts/research/evaluate_ckt51_aux_order.js')).summarize;
  const buildRowsForOrder = require(path.join(SNOW, 'scripts/research/evaluate_ckt_v4_word_aux_order.js')).buildRowsForOrder;
  const refV52 = pub.references.v52.keytao;
  const refV51 = pub.references.v51.keytao;

  const policy = { word2: '21', word3: '12', word4: '23' };
  const tone = 'IEUAO';
  const chars = toned.buildCharacterRows(d1, { tokenKeys }, data, tone);
  const adapted = exp.adaptWords(d1, tokenKeys, data, words);
  const entry = { capacity: [21, 26], codeList: d1.tonedCodes, tone };
  const wordRows = Object.entries(policy).flatMap(([k, p]) =>
    buildRowsForOrder(entry, data, adapted, 'keytao', tone, k, p, model)
  );

  const outcomesV52 = [
    ...model.resolveCompetition(chars, { motorCost: motorV52 }),
    ...model.resolveCompetition(wordRows, { motorCost: motorV52, lengthBalance: exp.BALANCE }),
  ];
  const outcomesV51 = [
    ...model.resolveCompetition(chars, { motorCost: motorV51 }),
    ...model.resolveCompetition(wordRows, { motorCost: motorV51, lengthBalance: exp.BALANCE }),
  ];

  const tracksV52 = Object.fromEntries(KINDS.map(k => [k, summarize(outcomesV52.filter(o => o.kind === k))]));
  const tracksV51 = Object.fromEntries(KINDS.map(k => [k, summarize(outcomesV51.filter(o => o.kind === k))]));
  const scoreV52 = toned.normalizedScore(tracksV52, refV52);
  const scoreV51 = toned.normalizedScore(tracksV51, refV51);
  let dblPower = 0;
  for (let i = 0; i < 4; i++) {
    const k = KINDS[i];
    const dbl = t => t.motorUpperMs + 2 * (t.effectiveMs - t.motorUpperMs);
    dblPower += WEIGHTS[i] * (dbl(tracksV52[k]) / dbl(refV52[k])) ** 4;
  }
  const doubleScoreV52 = 10 * (dblPower / 6) ** 0.25;
  const ergo = native.loadSummary(outcomesV52);

  const byTokenMap = new Map(tokenKeys.map((t, i) => [t, d1.tonedCodes[i]]));
  const mem = tonedMemoryAudit(
    {
      publication: { rhymeGroups: d1.rhymeGroups, toneRowsByTone: d1.toneRowsByTone },
      tonedCodes: data.pinyin.map(py => [1, 2, 3, 4, 5].map(t => byTokenMap.get(py + t) || null)),
    },
    data.pinyin,
    inv.decomposition,
  );

  assert.ok(Math.abs(scoreV52 - d1.score) < 1e-9, `v52 drift: ${scoreV52} vs ${d1.score}`);
  assert.ok(Math.abs(doubleScoreV52 - d1.doubleScore) < 1e-9, `double drift: ${doubleScoreV52} vs ${d1.doubleScore}`);
  assert.equal(mem.lower, 18);
  assert.equal(mem.guard, 21);
  assert.equal(mem.D, 2);

  const meta = {
    version: 1,
    rows: records.length,
    columns: 10,
    sha256: crypto.createHash('sha256').update(bytes).digest('hex'),
    sourceHashes: {
      html: hash(htmlPath),
      errorProfile: hash(profilePath),
      roleTables: hash(roleTablePath),
      baseDict: hash(baseDictPath),
      huandaoConfig: hash(huandaoMapPath),
    },
    referenceV52: refV52,
    referenceV51: refV51,
    baseline: {
      id: huandaoCfg.id,
      r2Id: d1.id,
      policy,
      cktV52: scoreV52,
      doubleScoreV52,
      cktV51: scoreV51,
      memoryLower: mem.lower,
      memoryGuard: mem.guard,
      D: mem.D,
      memoryAudit: mem.audit,
      tracksV52,
      tracksV51,
      ergonomics: ergo,
    },
  };
  fs.writeFileSync(path.join(outDir, 'templates.json'), JSON.stringify(meta, null, 2) + '\n');
  console.log('Exported', records.length, 'template rows, sha256=', meta.sha256);
  console.log('冰雪鹮道 baseline verified:', {
    cktV52: scoreV52,
    doubleScoreV52,
    cktV51: scoreV51,
    M: `${mem.lower}/${mem.guard}`,
    D: mem.D,
    leftPinky: ergo.leftPinkyQAZPeak4NativeTracks.value,
    rightPinky: Math.max(...KINDS.map(k => ergo.tracks[k].load.P)),
  });
}

main();
