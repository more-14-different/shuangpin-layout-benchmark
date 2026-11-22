'use strict';
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const {loadPayload} = require('./score_completion_ckt_v4');
const ROOT = path.resolve(__dirname, '..');

function withinBudget(candidate, target, exactMemory = false) {
  const a = candidate.memory, b = target.memory;
  if (candidate.toned !== target.toned || candidate.capacity.join() !== target.capacity.join() || candidate.scope !== target.scope || a.definition !== b.definition) return false;
  const keys = target.toned ? ['lower', 'guard', 'D'] : ['M', 'D', 'V'];
  if (exactMemory) return Number.isFinite(a[keys[0]]) && a[keys[0]] === b[keys[0]];
  return keys.every(k => {
    // V counts displaced members of a/e/i/o/u, so V<=5 is universal even
    // for a legacy row with no explicit finalMap. Tighter V ceilings require
    // an actual audited V value; never impute one for those comparisons.
    if (k === 'V' && b.V === 5) return true;
    return Number.isFinite(a[k]) && Number.isFinite(b[k]) && a[k] <= b[k];
  });
}

function compareCohort(results, target, exactMemory = false) {
  const pool = target.nativePool;
  const coverage = JSON.stringify(target.summaries[pool].coverage);
  const comparable = results.filter(r => withinBudget(r, target, exactMemory)
    && JSON.stringify(r.summaries[pool].coverage) === coverage);
  const cohort = [...new Map(comparable.map(r => [r.mappingSha256, r])).values()];
  const at = (r, i) => r.summaries[pool].sensitivity[i];
  const ranks = target.summaries[pool].sensitivity.map((t, i) => ({multiplier: t.multiplier,
    score: t.score, effectiveMs: t.effectiveMs, rank: 1 + cohort.filter(r => at(r, i).effectiveMs < t.effectiveMs - 1e-9).length,
    tied: cohort.filter(r => Math.abs(at(r, i).effectiveMs - t.effectiveMs) <= 1e-9).length}));
  const sorted = [...cohort].sort((a, b) => a.summaries[pool].aggregate.effectiveMs - b.summaries[pool].aggregate.effectiveMs);
  const compact = r => ({id: r.id, memory: r.memory, score: r.summaries[pool].score,
    ...r.summaries[pool].aggregate});
  const base = target.summaries[pool].aggregate;
  const fasterMotor = cohort.filter(r => r.summaries[pool].aggregate.motorMs < base.motorMs - 1e-9);
  const tradeoffs = fasterMotor.map(r => {
    const a = r.summaries[pool].aggregate, extraCognitiveMs = a.cognitiveMs - base.cognitiveMs;
    return {id: r.id, motorSavingMs: base.motorMs - a.motorMs, extraCognitiveMs,
      cognitiveMultiplierBreakEven: extraCognitiveMs > 0 ? (base.motorMs - a.motorMs) / extraCognitiveMs : null};
  });
  return {id: target.id, budget: target.memory, pool, exactMemory, layoutCount: cohort.length,
    target: compact(target), ranks, top10: sorted.slice(0, 10).map(compact),
    fasterFourKeyMotorCount: fasterMotor.length,
    fasterMotorWithMoreCognitiveCost: tradeoffs.filter(r => r.extraCognitiveMs > 0).length, tradeoffs};
}

function main() {
  const file = path.resolve(process.argv[2] || path.join(ROOT, 'research/notes/2026-11-22-main-code-ckt.json'));
  const report = JSON.parse(fs.readFileSync(file, 'utf8'));
  const html = Object.keys(report.sourceHashes).find(p => p.endsWith('.html'));
  const data = loadPayload(html);
  const frozen = new Map(data.entries.filter(e => e.fourCodeCollision).map(e => [e.id, e.fourCodeCollision]));
  for (const native of Object.values(data.tonedContractBenchmark.schemes.research)) if (native.columns?.collision) frozen.set(native.id, native.columns.collision);
  let crossCollisionReplays = 0;
  for (const r of report.results) {
    const old = frozen.get(r.id)?.cuts[String(report.contract.cutPerWordLength)];
    if (!old) continue;
    const fresh = r.summaries['234'].aggregate;
    assert.ok(Math.abs(fresh.crossAffected - old.crossAffectedRate) < 1e-12, r.id + ' cross affected mismatch');
    assert.ok(Math.abs(fresh.crossLoss - old.crossFirstChoiceLossRate) < 1e-12, r.id + ' cross loss mismatch');
    crossCollisionReplays++;
  }
  const targets = report.productionIds.map(id => {
    const r = report.results.find(r => r.id === id);
    assert.ok(r, id + ' missing');
    return r;
  });
  report.productionComparisons = targets.map(r => compareCohort(report.results, r));
  report.exactM41Comparison = compareCohort(report.results, targets[0], true);
  const reference = report.results.find(r => r.id === 'S005');
  for (const pool of ['24', '234']) {
    assert.ok(Math.abs(reference.summaries[pool].score - 10) < 1e-12);
    assert.ok(reference.summaries[pool].sensitivity.every(r => Math.abs(r.score - 10) < 1e-12));
  }
  report.validation = {crossCollisionReplays, referenceScore10WithinTolerance: true,
    cohortCoverageMustMatch: true, continuousScoreUsed: false};
  report.cohortPolicy = {deduplication: 'Full legal two-key syllable mapping; identical mappings count once.',
    exactMemory: 'Equal M-R2 M or M-T1 lower, with the same key capacity, tone status and zero-onset scope; other budget axes are not restricted.',
    budget: 'No larger audited memory/D/V values. V<=5 is universal for the five counted basic vowels even when legacy finalMap is absent; a tighter ceiling requires explicit V.'};
  report.sourceHashes[__filename] = crypto.createHash('sha256').update(fs.readFileSync(__filename)).digest('hex');
  // Keep the contract and production comparisons readable, and put one full
  // catalogue result on each line instead of committing 170k generated lines.
  const {results, ...metadata} = report;
  const packed = '[\n' + results.map(r => '    ' + JSON.stringify(r)).join(',\n') + '\n  ]';
  fs.writeFileSync(file, JSON.stringify({...metadata, results: '__CATALOGUE_ROWS__'}, null, 2)
    .replace('"__CATALOGUE_ROWS__"', packed) + '\n');
  for (const r of [...report.productionComparisons, report.exactM41Comparison]) console.log(JSON.stringify({
    id: r.id, exactMemory: r.exactMemory, n: r.layoutCount, target: r.target,
    ranks: r.ranks, fasterMotor: r.fasterFourKeyMotorCount, fasterMotorMoreCognitive: r.fasterMotorWithMoreCognitiveCost,
    first: r.top10[0]?.id}));
  console.log(JSON.stringify(report.validation));
}
if (require.main === module) main();
module.exports = {withinBudget, compareCohort};
