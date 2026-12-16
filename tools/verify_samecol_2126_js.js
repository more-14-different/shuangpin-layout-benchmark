'use strict';
// Independent full JavaScript verification of 21x26 same-column-same-rhyme finalists (4~7 columns):
//   1. Auxiliary semantics round-trip (AEUIO <-> IEUAO, 42310 invariant)
//   2. Capacity & tone-row coverage: 21 first keys (BCDFGHJKLMNPQRSTVWXYZ), 10/9/7 second keys
//   3. Code-derived M-T1 memory ledger via tools/toned_memory_audit.js (M_lower<=18, M_guard<=21, D<=2, F=0)
//   4. Exact same-column-same-rhyme membership for the target 4~7 column family
//   5. Full native JS competition + CKT v5.2 (default & doubled cognitive cost) + error-table-free CKT v5.1
//      cross-checked against C++/Python (< 1e-9)
//   6. Full 4-track ergonomics cross-check via score_snow_jiandao_toned_benchmark.js (< 1e-12)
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
const { toneKeysFromShapeKeys, shapeKeysFromToneKeys, auxiliarySemantics } = require('./auxiliary_semantics');
const { tonedMemoryAudit } = require('./toned_memory_audit');

const ROOT = path.resolve(__dirname, '..');
const MAIN = path.resolve(ROOT, '../shuangpin-layout-benchmark');
const SNOW = 'D:/C2D/Documents/rime-snow-pinyin';
const KINDS = ['character', 'word2', 'word3', 'word4'];
const WEIGHTS = [1, 3, 1, 1];
const POLICY = { word2: '21', word3: '12', word4: '23' };
const TONE_ROWS = { '1': 2, '2': 0, '3': 0, '4': 1, '5': 2 };
const PHYSICAL_ROWS = ['QWERTYUIOP', 'ASDFGHJKL', 'ZXCVBNM'];
const FIRST_KEY_SET = new Set('BCDFGHJKLMNPQRSTVWXYZ');

const COLUMN_FAMILIES = {
  qaz7: ['QAZ', 'WSX', 'EDC', 'RFV', 'TGB', 'YHN', 'UJM'],
  wsz7: ['WSZ', 'EDX', 'RFC', 'TGV', 'YHB', 'UJN', 'IKM'],
  wsx6: ['WSX', 'EDC', 'RFV', 'TGB', 'YHN', 'UJM'],
  vsplit6: ['WSZ', 'EDX', 'RFC', 'TGB', 'YHN', 'UJM'],
  vsplit5: ['WSZ', 'EDX', 'RFC', 'TGB', 'YHN'],
  wsx5: ['WSX', 'EDC', 'RFV', 'TGB', 'YHN'],
  wsx4: ['WSX', 'EDC', 'TGB', 'YHN'],
  wsz4: ['WSZ', 'EDX', 'RFC', 'YHB'],
};

const read = p => JSON.parse(fs.readFileSync(p, 'utf8'));
const sha256 = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');

function expandState(state, tokenKeys, onsetSpec, decomposition) {
  const rootOf = d => (d.rhymeBody === '_' ? d.fullFinal : d.rhymeBody);
  const decompByPy = new Map(decomposition.map(d => [d.pinyin, d]));
  const roots = [...new Set(decomposition.map(rootOf))].sort();
  const rootIdx = new Map(roots.map((r, i) => [r, i]));
  const finalsByRoot = new Map(roots.map(r => [r, new Set()]));
  for (const d of decomposition) finalsByRoot.get(rootOf(d)).add(d.fullFinal);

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

  const gCount = state.groupKeys[0].length;
  const rhymeGroups = [];
  for (let g = 0; g < gCount; g++) {
    const grpRoots = [];
    const grpFinals = [];
    for (let ri = 0; ri < roots.length; ri++) {
      if (state.partition[ri] === g) {
        grpRoots.push(roots[ri]);
        for (const f of finalsByRoot.get(roots[ri])) grpFinals.push(f);
      }
    }
    rhymeGroups.push({
      id: g,
      roots: grpRoots,
      finals: [...new Set(grpFinals)].sort(),
      keys: [state.groupKeys[0][g], state.groupKeys[1][g], state.groupKeys[2][g]],
    });
  }
  return { flatCodes, rhymeGroups };
}

function main() {
  // 1. Auxiliary semantics invariant check
  const aux = auxiliarySemantics('IEUAO');
  assert.equal(aux.shapeKeysByMeaning, 'AEUIO');
  assert.equal(toneKeysFromShapeKeys('AEUIO'), 'IEUAO');
  assert.equal(shapeKeysFromToneKeys('IEUAO'), 'AEUIO');
  assert.equal(aux.toneDigitsByShapeMeaning, '42310');

  const args = process.argv.slice(2);
  const inIdx = args.indexOf('--input');
  const outIdx = args.indexOf('--output');
  const inputPath = inIdx >= 0
    ? path.resolve(args[inIdx + 1])
    : path.join(ROOT, 'research/notes/2026-12-01-samecol-2126-curated-portfolio.json');
  const outputPath = outIdx >= 0
    ? path.resolve(args[outIdx + 1])
    : path.join(ROOT, 'research/notes/2026-12-01-samecol-2126-curated-js-verification.json');

  const bundle = read(inputPath);
  const onsetSpec = read(path.join(ROOT, 'research/config/toned-2126-v52-onset-atoms.json'));
  const r2Finalists = read(path.join(ROOT, 'research/notes/2026-11-19-toned-2126-v52-r2-refine-finalists.json'));
  const inv = read(path.join(ROOT, 'research/config/ckt-v51-toned-2121-seeds.json'));
  const pub = read(path.join(ROOT, 'research/notes/2026-11-18-ckt-v52-all-schemes.json'));
  const tokenKeys = r2Finalists.tokenKeys;

  const htmlPath = path.join(MAIN, 'a7_CKT_R11.html');
  const profilePath = path.join(MAIN, 'research/.cache/ckt-long-code-audit-20261118/error-profile-all-roles.json');
  const roleTablePath = path.join(MAIN, 'tools/ckt_v4_upstream_role_tables.json');
  const baseDictPath = path.join(SNOW, 'snow_pinyin.base.dict.yaml');

  const data = corpus.loadPayload(htmlPath);
  const words = corpus.multiwords(baseDictPath, data, 0.99);
  const snapshot = read(roleTablePath);
  const errorProfile = read(profilePath);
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

  let maxScoreDiff = 0;
  let maxDoubleDiff = 0;
  let maxV51Diff = 0;
  let maxErgoDiff = 0;
  const verified = [];

  for (const item of bundle.candidates) {
    const state = item.state;
    const fam = item.family;
    const { flatCodes, rhymeGroups } = expandState(state, tokenKeys, onsetSpec, inv.decomposition);

    // Check 21 first keys & 10/9/7 second keys
    const usedFirst = new Set();
    const usedRows = [new Set(), new Set(), new Set()];
    for (let i = 0; i < tokenKeys.length; i++) {
      const code = flatCodes[i];
      assert.ok(FIRST_KEY_SET.has(code[0]), `${item.id}: illegal first key ${code[0]}`);
      usedFirst.add(code[0]);
      const row = TONE_ROWS[tokenKeys[i].slice(-1)];
      assert.ok(PHYSICAL_ROWS[row].includes(code[1]), `${item.id}: tone row mismatch ${tokenKeys[i]}=${code}`);
      usedRows[row].add(code[1]);
    }
    assert.equal(usedFirst.size, 21, `${item.id}: first keys != 21`);
    assert.deepEqual(usedRows.map(s => s.size), [10, 9, 7], `${item.id}: tone row counts != [10,9,7]`);

    // Check same-column membership
    if (fam) {
      const triples = new Set(rhymeGroups.map(g => g.keys.join('')));
      for (const col of COLUMN_FAMILIES[fam]) {
        assert.ok(triples.has(col), `${item.id}: missing required column ${col} for ${fam}`);
      }
    }

    // Code-derived M-T1 memory audit
    const byToken = new Map(tokenKeys.map((t, i) => [t, flatCodes[i]]));
    const mem = tonedMemoryAudit(
      {
        publication: { rhymeGroups, toneRowsByTone: TONE_ROWS },
        tonedCodes: data.pinyin.map(py => [1, 2, 3, 4, 5].map(t => byToken.get(py + t) || null)),
      },
      data.pinyin,
      inv.decomposition,
    );
    assert.ok(mem.lower <= 18, `${item.id}: M_lower ${mem.lower} > 18`);
    assert.ok(mem.guard <= 21, `${item.id}: M_guard ${mem.guard} > 21`);
    assert.ok(mem.D <= 2, `${item.id}: D ${mem.D} > 2`);
    assert.equal(mem.F, 0, `${item.id}: F != 0`);

    // Full native JS competition for v5.2 & v5.1
    const layoutObj = { tonedCodes: flatCodes, toneRowsByTone: TONE_ROWS, shapeKeysByMeaning: 'AEUIO' };
    const chars = toned.buildCharacterRows(layoutObj, { tokenKeys }, data, 'IEUAO');
    const adapted = exp.adaptWords(layoutObj, tokenKeys, data, words);
    const entry = { capacity: [21, 26], codeList: flatCodes, tone: 'IEUAO' };
    const wordRows = Object.entries(POLICY).flatMap(([k, p]) =>
      buildRowsForOrder(entry, data, adapted, 'keytao', 'IEUAO', k, p, model)
    );
    const outV52 = [
      ...model.resolveCompetition(chars, { motorCost: motorV52 }),
      ...model.resolveCompetition(wordRows, { motorCost: motorV52, lengthBalance: exp.BALANCE }),
    ];
    const outV51 = [
      ...model.resolveCompetition(chars, { motorCost: motorV51 }),
      ...model.resolveCompetition(wordRows, { motorCost: motorV51, lengthBalance: exp.BALANCE }),
    ];

    const tracksV52 = Object.fromEntries(KINDS.map(k => [k, summarize(outV52.filter(o => o.kind === k))]));
    const tracksV51 = Object.fromEntries(KINDS.map(k => [k, summarize(outV51.filter(o => o.kind === k))]));
    const scoreV52 = toned.normalizedScore(tracksV52, refV52);
    const scoreV51 = toned.normalizedScore(tracksV51, refV51);
    let dblP = 0;
    for (let i = 0; i < 4; i++) {
      const k = KINDS[i];
      const dbl = t => t.motorUpperMs + 2 * (t.effectiveMs - t.motorUpperMs);
      dblP += WEIGHTS[i] * (dbl(tracksV52[k]) / dbl(refV52[k])) ** 4;
    }
    const doubleScoreV52 = 10 * (dblP / 6) ** 0.25;
    const ergo = native.loadSummary(outV52);

    const lpPeak = ergo.leftPinkyQAZPeak4NativeTracks.value;
    const rpPeak = Math.max(...KINDS.map(k => ergo.tracks[k].load.P));
    const minHome = Math.min(...KINDS.map(k => [...'ASDFGHJKL'].reduce((s, ch) => s + ergo.tracks[k].load[ch], 0)));
    const charSFB = ergo.tracks.character.differentKeySameFingerRate;

    if (item.metrics) {
      const d52 = Math.abs(scoreV52 - item.metrics.cktV52);
      const ddbl = Math.abs(doubleScoreV52 - item.metrics.doubleScoreV52);
      const d51 = Math.abs(scoreV51 - item.metrics.cktV51);
      const de = Math.max(
        Math.abs(lpPeak - item.metrics.leftPinkyPeak),
        Math.abs(rpPeak - item.metrics.rightPinkyPeak),
        Math.abs(minHome - item.metrics.minHome),
        Math.abs(charSFB - item.metrics.charSFB),
      );
      maxScoreDiff = Math.max(maxScoreDiff, d52);
      maxDoubleDiff = Math.max(maxDoubleDiff, ddbl);
      maxV51Diff = Math.max(maxV51Diff, d51);
      maxErgoDiff = Math.max(maxErgoDiff, de);
      assert.ok(d52 < 1e-9, `${item.id}: v52 diff ${d52}`);
      assert.ok(ddbl < 1e-9, `${item.id}: double diff ${ddbl}`);
      assert.ok(d51 < 1e-9, `${item.id}: v51 diff ${d51}`);
      assert.ok(de < 1e-12, `${item.id}: ergo diff ${de}`);
    }

    verified.push({
      id: item.id,
      family: fam,
      role: item.role,
      cktV52: scoreV52,
      doubleScoreV52,
      cktV51: scoreV51,
      memoryLower: mem.lower,
      memoryGuard: mem.guard,
      D: mem.D,
      wy: mem.audit.carrierMoves.length,
      zero: mem.audit.zeroCarrierRules,
      leftPinkyPeak: lpPeak,
      rightPinkyPeak: rpPeak,
      minHome,
      charSFB,
      word2SFB: ergo.tracks.word2.differentKeySameFingerRate,
      word3SFB: ergo.tracks.word3.differentKeySameFingerRate,
      word4SFB: ergo.tracks.word4.differentKeySameFingerRate,
      tracksV52,
      tracksV51,
      memoryAudit: mem.audit,
    });
    console.log(
      `VERIFIED ${item.id.padEnd(26)} | v52=${scoreV52.toFixed(6)} dbl=${doubleScoreV52.toFixed(6)} v51=${scoreV51.toFixed(6)} | ` +
      `M=${mem.lower}/${mem.guard} D=${mem.D} wy=${mem.audit.carrierMoves.length} | ` +
      `lp=${(lpPeak * 100).toFixed(2)}% rp=${(rpPeak * 100).toFixed(2)}% home=${(minHome * 100).toFixed(2)}% sfb=${(charSFB * 100).toFixed(2)}%`
    );
  }

  const report = {
    version: 'samecol-2126-js-verification-v1',
    verifiedCount: verified.length,
    maxScoreDiff,
    maxDoubleDiff,
    maxV51Diff,
    maxErgoDiff,
    sourceHashes: {
      input: sha256(inputPath),
      html: sha256(htmlPath),
      errorProfile: sha256(profilePath),
      roleTables: sha256(roleTablePath),
      baseDict: sha256(baseDictPath),
    },
    results: verified,
  };
  fs.writeFileSync(outputPath, JSON.stringify(report, null, 2) + '\n', 'utf8');
  console.log(
    `\nALL ${verified.length} CANDIDATES INDEPENDENTLY VERIFIED! ` +
    `maxScoreDiff=${maxScoreDiff.toExponential(2)} maxDoubleDiff=${maxDoubleDiff.toExponential(2)} ` +
    `maxV51Diff=${maxV51Diff.toExponential(2)} maxErgoDiff=${maxErgoDiff.toExponential(2)}`
  );
}

main();
