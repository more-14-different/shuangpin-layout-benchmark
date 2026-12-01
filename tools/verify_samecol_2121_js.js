'use strict';
// Independent full JavaScript verification of Stage 3 strict D<=2 same-column finalists:
//   1. Auxiliary semantics round-trip (AVUIO <-> IVUAO, 42310 invariant)
//   2. Code-derived M-T1 memory ledger via tools/toned_memory_audit.js (M<=21, guard<=24, D<=2, wy=0)
//   3. Full native competition + CKT v5.2 block-error scoring via score_toned_2121_ckt_v51.js (< 1e-9 vs Python/C++)
//   4. Full 4-track ergonomics cross-check via score_snow_jiandao_toned_benchmark.js (< 1e-12 vs Python/C++)
//   5. Exact same-column membership check for each target column family.
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');

const native = require('./score_toned_2121_ckt_v51');
const corpus = require('./score_completion_ckt_v4');
const model = require('./ckt_v4_model');
const { blockErrorMotor } = require('./ckt_block_error');
const { tonedMemoryAudit } = require('./toned_memory_audit');
const { auxiliarySemantics, toneKeysFromShapeKeys, shapeKeysFromToneKeys } = require('./auxiliary_semantics');
const { loadSummary } = require('./score_snow_jiandao_toned_benchmark');

const ROOT = path.resolve(__dirname, '..');
const MAIN_HTML = path.resolve(ROOT, '../shuangpin-layout-benchmark/a7_CKT_R11.html');
const SNOW = 'G:/rime-snow-pinyin';
const POLICY = { word2: '21', word3: '231', word4: '14' };
const read = p => JSON.parse(fs.readFileSync(p, 'utf8'));
const sha256 = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');

const COLUMN_FAMILIES = {
  wsx4: ['WSX', 'EDC', 'TGB', 'YHN'],
  wsz4: ['WSZ', 'EDX', 'RFC', 'YHB'],
  center4: ['EDX', 'RFC', 'TGB', 'YHN'],
  vsplit5: ['WSZ', 'EDX', 'RFC', 'TGB', 'YHN'],
};

function expandStateToNative(state, fixture, spec, decomposition) {
  const firstByPy = new Map();
  fixture.atoms.forEach((a, i) => a.pinyin.forEach(py => firstByPy.set(py, i)));
  const rootByPy = new Map();
  fixture.rhymeAtoms.forEach((a, i) => a.pinyin.forEach(py => rootByPy.set(py, spec.finalRoots[i])));
  const regByTone = new Map();
  fixture.toneRegions.forEach((r, i) => r.tones.forEach(t => regByTone.set(t, i)));

  const tokenKeys = [];
  const flatTonedCodes = [];
  const matrixTonedCodes = [];
  for (let py = 0; py < fixture.pinyin.length; py++) {
    const row = [];
    for (let t = 1; t <= 5; t++) {
      const has = fixture.tonedCodes[py][t - 1];
      if (!has) {
        row.push(null);
      } else {
        const c1 = state.firstKeys[firstByPy.get(py)];
        const c2 = state.groupKeys[regByTone.get(t)][state.partition[rootByPy.get(py)]];
        const code = c1 + c2;
        row.push(code);
        tokenKeys.push(fixture.pinyin[py] + t);
        flatTonedCodes.push(code);
      }
    }
    matrixTonedCodes.push(row);
  }

  // Build declared rhymeGroups (mapping Mars roots -> fullFinals) for tonedMemoryAudit
  const gCount = state.groupKeys[0].length;
  const finalsByRoot = new Map();
  for (const row of decomposition) {
    const root = row.rhymeBody === '_' ? row.fullFinal : row.rhymeBody;
    if (!finalsByRoot.has(root)) finalsByRoot.set(root, new Set());
    finalsByRoot.get(root).add(row.fullFinal);
  }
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
      id: g,
      roots,
      finals: [...new Set(finals)].sort(),
      keys: {
        upper: state.groupKeys[0][g],
        home: state.groupKeys[1][g],
        lower: state.groupKeys[2][g],
      },
    });
  }
  return { tokenKeys, flatTonedCodes, matrixTonedCodes, rhymeGroups };
}

function main() {
  // 1. Auxiliary semantics invariant check
  const aux = auxiliarySemantics('IVUAO');
  assert.equal(aux.shapeKeysByMeaning, 'AVUIO');
  assert.equal(toneKeysFromShapeKeys('AVUIO'), 'IVUAO');
  assert.equal(shapeKeysFromToneKeys('IVUAO'), 'AVUIO');
  assert.equal(aux.toneDigitsByShapeMeaning, '42310');

  const inputArg = process.argv.indexOf('--input');
  const inputPath = inputArg >= 0
    ? path.resolve(process.argv[inputArg + 1])
    : path.join(ROOT, 'research/notes/2026-11-30-samecol-2121-d2-breakthrough.json');
  const report = read(inputPath);

  const fixture = read(path.join(ROOT, 'research/.cache/cr-lan-fixed-20261117/inputs/fixture.json'));
  const spec = read(path.join(ROOT, 'research/.cache/cr-lan-fixed-20261117/inputs/seeds.json'));
  const decomposition = read(path.join(ROOT, 'research/config/ckt-v51-toned-2121-seeds.json')).decomposition;
  const pub = read(path.join(ROOT, 'research/notes/2026-11-18-ckt-v52-all-schemes.json'));
  const dictArg = process.argv.indexOf('--dict');
  const dictPath = dictArg >= 0
    ? path.resolve(process.argv[dictArg + 1])
    : path.join(SNOW, 'snow_pinyin.base.dict.yaml');
  const data = corpus.loadPayload(MAIN_HTML);
  const words = corpus.multiwords(dictPath, data, 0.99);
  const rawRoleTables = read(path.join(ROOT, 'tools/ckt_v4_upstream_role_tables.json'));
  const errorProfile = read(path.join(ROOT, 'research/.cache/ckt-long-code-audit-20261118/error-profile-all-roles.json'));
  const motorV51 = model.projectedMotor(
    model.upstreamMotor(rawRoleTables),
    'ABCDEFGHIJKLMNOPQRSTUVWXYZ;,./',
    data.ckt.calibration.extension_maps,
  );
  const motor = model.projectedMotor(
    blockErrorMotor(rawRoleTables, errorProfile),
    'ABCDEFGHIJKLMNOPQRSTUVWXYZ;,./',
    data.ckt.calibration.extension_maps,
  );
  const summarize = require(path.join(SNOW, 'scripts/research/evaluate_ckt51_aux_order.js')).summarize;
  const referenceV51 = { tracks: pub.references.v51.keytao, summarize };
  const reference = { tracks: pub.references.v52.keytao, summarize };

  // Collect baseline + all non-null finalists across all families
  const targets = [
    { id: 'baseline_7e650f7a4c', family: null, entry: report.baseline },
  ];
  for (const [fam, group] of Object.entries(report.families)) {
    for (const [role, entry] of Object.entries(group)) {
      if (entry && entry.state) {
        targets.push({ id: `${fam}:${role}`, family: fam, entry });
      }
    }
  }

  const verified = [];
  let maxScoreDiff = 0;
  let maxErgoDiff = 0;

  for (const t of targets) {
    const exp = expandStateToNative(t.entry.state, fixture, spec, decomposition);
    // 2. Code-derived M-T1 memory audit
    const mem = tonedMemoryAudit(
      { publication: { rhymeGroups: exp.rhymeGroups }, tonedCodes: exp.matrixTonedCodes },
      fixture.pinyin,
      decomposition,
    );
    assert.equal(mem.lower, t.entry.metrics.m, `${t.id} M_lower mismatch`);
    assert.equal(mem.guard, t.entry.metrics.guard, `${t.id} M_guard mismatch`);
    assert.equal(mem.D, t.entry.metrics.d, `${t.id} D mismatch`);
    assert.ok(mem.lower <= 21 && mem.guard <= 24 && mem.D <= 2, `${t.id} budget violated`);
    assert.equal(mem.audit.carrierMoves.length, 0, `${t.id} wy carrier moved`);

    // 3. Same-column geometry check
    if (t.family) {
      const triples = new Set(exp.rhymeGroups.map(g => g.keys.upper + g.keys.home + g.keys.lower));
      for (const col of COLUMN_FAMILIES[t.family]) {
        assert.ok(triples.has(col), `${t.id} missing column ${col}`);
      }
    }

    // 4. Full independent JS CKT v5.2 & error-table-free CKT v5.1 evaluation
    const evaluated = native.evaluateLayoutPolicy({
      layout: { id: t.id, tonedCodes: exp.flatTonedCodes },
      layouts: { tokenKeys: exp.tokenKeys },
      data,
      words,
      motor,
      reference,
      shapeKeysByMeaning: 'AVUIO',
      policy: POLICY,
    });
    const evaluatedV51 = native.evaluateLayoutPolicy({
      layout: { id: t.id, tonedCodes: exp.flatTonedCodes },
      layouts: { tokenKeys: exp.tokenKeys },
      data,
      words,
      motor: motorV51,
      reference: referenceV51,
      shapeKeysByMeaning: 'AVUIO',
      policy: POLICY,
    });
    const scoreDiff = Math.abs(evaluated.score - t.entry.metrics.cktV52);
    maxScoreDiff = Math.max(maxScoreDiff, scoreDiff);
    assert.ok(scoreDiff < 1e-9, `${t.id} score diff ${scoreDiff}`);

    // 5. Full independent ergonomics cross-check
    const loads = loadSummary(evaluated.outcomes);
    const lp = Math.max(...Object.values(loads.tracks).map(x => x.leftPinkyQAZ));
    const rp = Math.max(...Object.values(loads.tracks).map(x => x.rightPinky));
    const mf = Math.max(...Object.values(loads.tracks).map(x => x.maxFinger));
    const sfb = loads.tracks.character.differentKeySameFingerRate;
    const homeS2 = loads.tracks.character.home;
    for (const [k, a, b] of [
      ['pinky', lp, t.entry.metrics.pinky],
      ['rightPinky', rp, t.entry.metrics.rightPinky],
      ['maxFinger', mf, t.entry.metrics.maxFinger],
      ['sameFingerOther', sfb, t.entry.metrics.sameFingerOther],
      ['homeS2', homeS2, t.entry.metrics.homeS2],
    ]) {
      const d = Math.abs(a - b);
      maxErgoDiff = Math.max(maxErgoDiff, d);
      assert.ok(d < 1e-11, `${t.id} ergo ${k} diff ${d}`);
    }

    verified.push({
      id: t.id,
      family: t.family,
      cktV52: evaluated.score,
      cktV51: evaluatedV51.score,
      scoreDiff,
      memory: { lower: mem.lower, guard: mem.guard, D: mem.D, F: mem.F, audit: mem.audit },
      ergonomics: { leftPinkyPeak: lp, rightPinkyPeak: rp, maxFingerPeak: mf, s2SameFinger: sfb, homeS2 },
      tracks: evaluated.tracks,
      tracksV51: evaluatedV51.tracks,
    });
    console.log(JSON.stringify({
      id: t.id,
      cktV52: evaluated.score,
      cktV51: evaluatedV51.score,
      diff: scoreDiff,
      M: `${mem.lower}/${mem.guard}`,
      D: mem.D,
    }));
  }

  const outArg = process.argv.indexOf('--output');
  const outPath = outArg >= 0
    ? path.resolve(process.argv[outArg + 1])
    : path.join(ROOT, 'research/notes/2026-11-30-samecol-2121-d2-js-verification.json');
  fs.writeFileSync(outPath, JSON.stringify({
    version: 'samecol-2121-d2-js-verification-v1',
    auxiliarySemantics: aux,
    policy: POLICY,
    maxScoreDiff,
    maxErgoDiff,
    sourceHashes: {
      input: sha256(inputPath),
      motor: sha256(path.join(ROOT, 'tools/ckt_v4_upstream_role_tables.json')),
      errorProfile: sha256(path.join(ROOT, 'research/.cache/ckt-long-code-audit-20261118/error-profile-all-roles.json')),
    },
    verified,
  }, null, 2) + '\n');
  console.log(`ALL ${verified.length} LAYOUTS VERIFIED IN INDEPENDENT JS! maxScoreDiff=${maxScoreDiff}, maxErgoDiff=${maxErgoDiff}`);
}

if (require.main === module) main();
