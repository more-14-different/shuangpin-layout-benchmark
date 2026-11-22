'use strict';

// A fixed-four-key, auxiliary-free cross-section. This is separate from native
// short-code routing and from the continuous two-keys-per-Han experiment.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const {execFileSync} = require('node:child_process');
const scorer = require('./score_completion_ckt_v4');
const model = require('./ckt_v4_model');
const {auxiliarySemantics} = require('./auxiliary_semantics');
const collisionCorpus = 'export_main_code_ckt_corpus.py';
const ROOT = path.resolve(__dirname, '..');
const PRODUCTION = ['UED-3158ce08b5bc', 'RC26-39a5bfdc045342cd',
  'CR-REF-7e650f7a4c', 'T2126-V52-M4-ec60a3637a99'];
const PRIOR = Object.freeze({...model.DEFAULT_COGNITIVE_PRIOR, pageSize: 6,
  firstAuxMs: 0, secondAuxMs: 0});
const MULTIPLIERS = [0, .5, 1, 2, 3, 5];
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const hash = file => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
const digest = value => crypto.createHash('sha256').update(JSON.stringify(value)).digest('hex');

function onsetScope(entry) {
  const first = entry.initialMap || {};
  if (first.Y != null && first.YU != null) return first.Y === first.YU ? 'pure-y' : 'split-y-yu';
  if (typeof entry.memoryAuditR2?.simpleYuSplit === 'boolean') return entry.memoryAuditR2.simpleYuSplit ? 'split-y-yu' : 'pure-y';
  return entry.zeroOnsetScope || null;
}

function inventory(data) {
  const entries = data.entries.filter(e => [[21, 21], [21, 26]].some(c => c.join() === e.capacity.join()) || e.id === 'B04');
  const untoned = entries.map(e => ({id: e.id, name: e.name, capacity: e.capacity,
    toned: false, scope: onsetScope(e),
    memory: {definition: 'M-R2', M: e.memoryAuditR2?.M ?? null,
      D: e.memoryAuditR2?.ordinaryDisplacedCount ?? null,
      V: e.finalMap ? [...'aeiou'].filter(c => e.finalMap[c] !== c.toUpperCase()).length : null},
    codeList: e.codeList, toneKeysByTone: e.tone}));
  const group = data.tonedContractBenchmark?.schemes || {};
  const toned = [group.snowJiandao, ...Object.values(group.research || {})].filter(Boolean).map(e => ({
    id: e.id, name: e.name, capacity: e.contract.capacity || [21, 21], toned: true,
    scope: new Set(data.pinyin.flatMap((py, i) => py.startsWith('y') ? e.tonedCodes[i].filter(Boolean).map(c => c[0]) : [])).size === 1 ? 'pure-y' : 'split-y-yu',
    memory: {definition: 'M-T1', lower: e.memory.lower, guard: e.memory.guard, D: e.memory.D},
    tonedCodes: e.tonedCodes, toneKeysByTone: e.contract.toneKeysByTone}));
  return [...untoned, ...toned];
}

function lookupFor(entry, pinyin) {
  // Validate the boundary semantics, even though no auxiliary key is emitted.
  auxiliarySemantics(entry.toneKeysByTone);
  const lookup = new Map();
  for (let i = 0; i < pinyin.length; i++) for (let tone = 1; tone <= 5; tone++) {
    const code = entry.toned ? entry.tonedCodes[i][tone - 1] : entry.codeList[i];
    if (typeof code === 'string' && code.length === 2) lookup.set(pinyin[i] + tone, code);
  }
  return lookup;
}

function encodeWord(row, length, lookup) {
  const codes = new Set();
  for (const reading of row.readings) {
    const syllables = reading.map(py => lookup.get(py));
    if (syllables.some(c => !c || c.length !== 2)) continue;
    const code = length === 2 ? syllables.join('') : length === 3
      ? syllables[0][0] + syllables[1][0] + syllables[2]
      : syllables.map(c => c[0]).join('');
    if (code.length !== 4) throw Error('expected exactly four main keys');
    codes.add(code);
  }
  return {id: `${length}:${row.word}`, text: row.word, length, weight: row.weight,
    codes: [...codes].sort()};
}

function summarize(rows, motor, prior = PRIOR) {
  const buckets = new Map();
  const coverage = {}, counts = {};
  for (const row of rows) {
    counts[row.length] = (counts[row.length] || 0) + 1;
    if (!row.codes.length) continue;
    coverage[row.length] = (coverage[row.length] || 0) + 1;
    for (const code of new Set(row.codes)) {
      if (code.length !== 4) throw Error('only four-key main codes are supported');
      if (!buckets.has(code)) buckets.set(code, []);
      buckets.get(code).push(row);
    }
  }
  const ranks = new Map();
  for (const [code, members] of buckets) {
    members.sort((a, b) => b.weight - a.weight || (a.text < b.text ? -1 : a.text > b.text ? 1 : a.length - b.length));
    members.forEach((row, i) => {
      const choice = {code, rank: i + 1, motorMs: motor(code).upperMs,
        affected: members.length > 1, cross: new Set(members.map(r => r.length)).size > 1};
      const old = ranks.get(row.id);
      // Same rank-first, minimum-motor alternative rule as resolveCompetition.
      if (!old || choice.rank < old.rank || (choice.rank === old.rank &&
          (choice.motorMs < old.motorMs || (choice.motorMs === old.motorMs && code < old.code)))) ranks.set(row.id, choice);
    });
  }
  const fields = ['motorMs', 'cognitiveMs', 'nonFirst', 'rejected', 'pages', 'affected', 'crossAffected', 'crossLoss'];
  const blank = () => ({count: 0, totalWeight: 0, totalHanWeight: 0, ...Object.fromEntries(fields.map(k => [k, 0]))});
  const all = blank(), kinds = {}, outcomes = [];
  for (const row of rows) {
    const chosen = ranks.get(row.id);
    if (!chosen) continue;
    const {pages} = model.selectionKeystrokes(chosen.rank, prior.pageSize);
    const cognitive = model.cognitiveCost({auxCount: 0, rank: chosen.rank}, prior).totalMs;
    const affected = row.codes.every(c => buckets.get(c).length > 1);
    const cross = row.codes.every(c => new Set(buckets.get(c).map(r => r.length)).size > 1);
    const amounts = {motorMs: chosen.motorMs, cognitiveMs: cognitive, nonFirst: Number(chosen.rank > 1),
      rejected: chosen.rank - 1, pages, affected: Number(affected), crossAffected: Number(cross),
      crossLoss: Number(cross && chosen.rank > 1)};
    kinds[row.length] ||= blank();
    for (const target of [all, kinds[row.length]]) {
      target.count++; target.totalWeight += row.weight; target.totalHanWeight += row.length * row.weight;
      for (const field of fields) target[field] += row.weight * amounts[field];
    }
    outcomes.push({id: row.id, ...chosen, cognitiveMs: cognitive});
  }
  function normalized(value) {
    if (!value.totalWeight) throw Error('empty covered corpus');
    const result = {count: value.count, totalWeight: value.totalWeight, totalHanWeight: value.totalHanWeight};
    for (const field of fields) result[field] = value[field] / value.totalWeight;
    result.effectiveMs = result.motorMs + result.cognitiveMs;
    result.effectiveMsPerHan = (value.motorMs + value.cognitiveMs) / value.totalHanWeight;
    return result;
  }
  return {coverage, counts, aggregate: normalized(all), byLength: Object.fromEntries(Object.entries(kinds).map(([k, v]) => [k, normalized(v)])), outcomes};
}

function reprice(summary, multiplier) {
  const a = summary.aggregate;
  return {multiplier, motorMs: a.motorMs, cognitiveMs: multiplier * a.cognitiveMs,
    effectiveMs: a.motorMs + multiplier * a.cognitiveMs,
    effectiveMsPerHan: (a.motorMs + multiplier * a.cognitiveMs) * a.totalWeight / a.totalHanWeight};
}

function main() {
  const args = {};
  for (let i = 2; i < process.argv.length; i++) {
    if (!process.argv[i].startsWith('--') || !process.argv[i + 1]) throw Error('expected --option value');
    args[process.argv[i].slice(2)] = process.argv[++i];
  }
  const html = path.resolve(args.html || path.join(ROOT, 'a7_CKT_R11.html'));
  const snow = path.resolve(args.snow || 'D:/C2D/Documents/rime-snow-pinyin');
  const output = path.resolve(args.output || path.join(ROOT, 'research/notes/2026-11-22-main-code-ckt.json'));
  const cache = path.resolve(args.cache || path.join(ROOT, 'research/.cache/main-code-ckt'));
  const cut = Number(args.cut || 10000);
  if (!Number.isInteger(cut) || cut < 1) throw Error('cut must be positive integer');
  fs.mkdirSync(cache, {recursive: true});
  const data = scorer.loadPayload(html), corpusPath = path.join(cache, 'corpus.json');
  execFileSync(args.python || 'python', ['-X', 'utf8', path.join(__dirname, collisionCorpus),
    '--snow', snow, '--cut', String(cut), '--output', corpusPath], {
    input: JSON.stringify(data.base.map(r => data.pinyin[r[0]])), stdio: ['pipe', 'inherit', 'inherit']});
  const corpus = read(corpusPath), snapshotPath = path.join(__dirname, 'ckt_v4_upstream_role_tables.json');
  const snapshot = read(snapshotPath);
  const motor = model.projectedMotor(model.upstreamMotor(snapshot), snapshot.keys, data.ckt.calibration.extension_maps);
  const entries = inventory(data), results = [], seen = new Map();
  for (const entry of entries) {
    const lookup = lookupFor(entry, data.pinyin);
    const mappingSha256 = digest([...lookup].sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0));
    const encoded = Object.fromEntries([2, 3, 4].map(k => [k, corpus.corpus[k].map(r => encodeWord(r, k, lookup))]));
    const summaries = {};
    for (const pool of ['24', '234']) {
      const key = mappingSha256 + '/' + pool;
      let summary = seen.get(key);
      if (!summary) {
        const raw = summarize([...pool].flatMap(k => encoded[k]), motor);
        const {outcomes, ...small} = raw;
        summary = {...small, sensitivity: MULTIPLIERS.map(m => reprice(raw, m))};
        seen.set(key, summary);
      }
      summaries[pool] = summary;
    }
    const {codeList, tonedCodes, toneKeysByTone, ...metadata} = entry;
    results.push({...metadata, mappingSha256, nativePool: entry.capacity.join() === '21,21' ? '24' : '234', summaries});
    if (results.length % 50 === 0) console.log(JSON.stringify({scored: results.length, total: entries.length}));
  }
  const reference = results.find(r => r.id === 'S005');
  if (!reference) throw Error('missing S005 reference');
  for (const r of results) for (const pool of ['24', '234']) {
    const s = r.summaries[pool], ref = reference.summaries[pool];
    s.score = 10 * s.aggregate.effectiveMs / ref.aggregate.effectiveMs;
    for (let i = 0; i < s.sensitivity.length; i++) s.sensitivity[i].score = 10 * s.sensitivity[i].effectiveMs / ref.sensitivity[i].effectiveMs;
  }
  const report = {version: 'main-code-ckt-fixed-four-v1', contract: {
    name: '无辅四码 CKT', mainCodeLength: 4, cutPerWordLength: cut,
    codes: {'2': 'AUAU', '3': 'AAAU', '4': 'AAAA'},
    primaryPools: {'21x21': '24', '21x26': '234'},
    controlPool: '234 for every layout; same three word lengths',
    routing: 'Exactly four main keys, then rank selection. No AAA early exit, no auxiliary, short code, fixed candidate, user learning, or length balancing.',
    corpus: 'Same globally ranked three Snow dictionaries as the existing collision benchmark; one word once at max recorded frequency; all eligible readings are alternatives.',
    ranking: 'Descending frozen word frequency; Unicode word order and word length tie-break. Choose lowest candidate rank, then lowest four-key motor cost.',
    motor: 'Frozen original CKT native four-key tables, including their native error/recovery allowance. No continuous-text timing or long-code model.',
    prior: PRIOR, priorStatus: 'Engineering scenario coefficients, not measured human selection times. Selection action has no separate motor charge at the inherited default of zero.',
    effectiveMs: 'Frequency-weighted four-key motor + non-first decision + rank-1 scan + pages; cross-length collisions already included in joint ranks, never added again.',
    score: '10 * effective milliseconds per word / S005 on exactly the same pool and cognitive multiplier; lower is better.',
    memory: 'Hard cohort filters, not an added time penalty; M-R2 and M-T1 remain separate.',
    sensitivityMultipliers: MULTIPLIERS,
    limitations: 'Fixed-four-code cross-section; no one-key start-time estimate and no full production 1-to-4-key routing simulation.'},
    sourceHashes: {...corpus.sourceHashes, [html]: hash(html), [snapshotPath]: hash(snapshotPath),
      [__filename]: hash(__filename), [path.join(__dirname, collisionCorpus)]: hash(path.join(__dirname, collisionCorpus)),
      [path.join(__dirname, 'ckt_v4_model.js')]: hash(path.join(__dirname, 'ckt_v4_model.js'))},
    productionIds: PRODUCTION, results};
  fs.mkdirSync(path.dirname(output), {recursive: true});
  fs.writeFileSync(output, JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify({output, layouts: results.length, uniqueMappingPools: seen.size}));
}

if (require.main === module) main();
module.exports = {PRIOR, MULTIPLIERS, inventory, lookupFor, encodeWord, summarize, reprice};
