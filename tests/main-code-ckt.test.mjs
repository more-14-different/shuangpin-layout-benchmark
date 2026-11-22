import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
const {lookupFor, encodeWord, summarize, reprice, PRIOR} = require('../tools/score_main_code_ckt');
const model = require('../tools/ckt_v4_model');
const {auxiliarySemantics, toneKeysFromShapeKeys} = require('../tools/auxiliary_semantics');
const {withinBudget, compareCohort} = require('../tools/analyze_main_code_ckt');
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-10, `${a} != ${b}`);
const motor = code => ({upperMs: code === 'EFGH' ? 90 : 100});
const row = (text, length, weight, codes) => ({id: `${length}:${text}`, text, length, weight, codes});

test('standard four-key encoding preserves embedded tone and never emits auxiliary strokes', () => {
  const pinyin = ['ba', 'ma', 'da', 'na'];
  const e = {toned: false, codeList: ['BQ', 'MW', 'DE', 'NR'], toneKeysByTone: 'IVUAO'};
  const lookup = lookupFor(e, pinyin);
  const word = readings => ({word: 'fixture', weight: 1, readings});
  assert.deepEqual(encodeWord(word([['ba1', 'ma2']]), 2, lookup).codes, ['BQMW']);
  assert.deepEqual(encodeWord(word([['ba1', 'ma2', 'da3']]), 3, lookup).codes, ['BMDE']);
  assert.deepEqual(encodeWord(word([['ba1', 'ma2', 'da3', 'na4']]), 4, lookup).codes, ['BMDN']);
  const toned = {...e, toned: true, tonedCodes: [['BQ', 'BS', null, null, null], ['MW', 'MX', null, null, null]]};
  assert.deepEqual(encodeWord(word([['ba2', 'ma1']]), 2, lookupFor(toned, pinyin.slice(0, 2))).codes, ['BSMW']);
  assert.deepEqual(encodeWord(word([['ba3', 'ma1']]), 2, lookupFor(toned, pinyin.slice(0, 2))).codes, []);
  for (const toneKeysByTone of ['IVUAO', 'IEUAO']) {
    const semantics = auxiliarySemantics(toneKeysByTone);
    assert.equal(semantics.toneDigitsByShapeMeaning, '42310');
    assert.equal(toneKeysFromShapeKeys(semantics.shapeKeysByMeaning), toneKeysByTone);
    assert.deepEqual(encodeWord(word([['ba1', 'ma2']]), 2, lookupFor({...e, toneKeysByTone}, pinyin)).codes, ['BQMW']);
  }
});

test('joint word lengths compete once; no independent cross-length penalty or auxiliary charge', () => {
  const rows = [row('甲乙', 2, 6, ['ABCD']), row('丙丁戊己', 4, 3, ['ABCD']), row('庚辛', 2, 1, ['IJKL'])];
  const result = summarize(rows, motor);
  near(result.aggregate.motorMs, 100);
  near(result.aggregate.nonFirst, .3);
  near(result.aggregate.cognitiveMs, .3 * 650);
  near(result.aggregate.effectiveMs, 295);
  near(result.aggregate.crossAffected, .9);
  near(result.aggregate.crossLoss, .3);
  near(result.aggregate.effectiveMsPerHan, 2950 / 26);
  const separate = summarize(rows.filter(r => r.length === 2), motor);
  near(separate.aggregate.nonFirst, 0);
  near(separate.aggregate.cognitiveMs, 0);
});

test('multi-reading words are one candidate per bucket; best rank wins before motor tie-break', () => {
  const rows = [row('甲乙', 2, 10, ['ABCD']), row('丙丁', 2, 5, ['ABCD', 'EFGH', 'EFGH'])];
  const result = summarize(rows, motor);
  assert.equal(result.outcomes[1].rank, 1);
  assert.equal(result.outcomes[1].code, 'EFGH');
  assert.equal(result.aggregate.count, 2);
  near(result.aggregate.nonFirst, 0);
  near(result.aggregate.affected, 10 / 15);
  near(result.aggregate.motorMs, (1000 + 450) / 15);
});

test('rank seven pays one page and six rejected candidates; coefficients reprice exactly', () => {
  const rows = Array.from({length: 7}, (_, i) => row(`word${i}`, 2, 7 - i, ['ABCD']));
  const result = summarize(rows, motor);
  const last = result.outcomes.at(-1);
  near(last.cognitiveMs, 600 + 6 * 50 + 300);
  near(result.aggregate.pages, 1 / 28);
  near(reprice(result, 0).effectiveMs, 100);
  near(reprice(result, 2).effectiveMs, 100 + 2 * result.aggregate.cognitiveMs);
});

test('four-key native competition and cognitive accounting independently reproduce the new summary', () => {
  const rows = [row('甲乙', 2, 20, ['ABCD']), row('丙丁戊', 3, 8, ['ABCD']),
    row('己庚辛壬', 4, 5, ['ABCD', 'EFGH']), row('癸子', 2, 2, ['ABCD'])];
  const expected = model.resolveCompetition(rows.map(r => ({...r, kind: 'word' + r.length,
    baseLength: 4, stages: [{order: 4, length: 4, pool: 'four', codes: r.codes}]})), {motorCost: motor});
  const actual = summarize(rows, motor);
  const total = rows.reduce((s, r) => s + r.weight, 0);
  for (let i = 0; i < rows.length; i++) {
    assert.equal(actual.outcomes[i].rank, expected[i].rank);
    assert.equal(actual.outcomes[i].code, expected[i].code);
    assert.equal(expected[i].auxCount, 0);
  }
  near(actual.aggregate.effectiveMs, expected.reduce((s, r) => s + r.weight *
    (r.motorUpperMs + model.cognitiveCost(r, PRIOR).totalMs), 0) / total);
  assert.throws(() => summarize([row('bad', 2, 1, ['ABC'])], motor), /four-key/);
});

test('memory cohorts stay separate and candidate-cost sensitivity can reverse a four-code ranking', () => {
  const fixture = (id, M, motorMs, cognitiveMs) => ({id, memory: {definition: 'M-R2', M, D: 2, V: 5},
    toned: false, capacity: [21, 21], scope: 'pure-y', mappingSha256: id, nativePool: '24',
    summaries: {'24': {coverage: {'2': 10, '4': 10}, score: motorMs + cognitiveMs,
      aggregate: {motorMs, cognitiveMs, effectiveMs: motorMs + cognitiveMs},
      sensitivity: [0, 1, 2].map(multiplier => ({multiplier, score: motorMs + multiplier * cognitiveMs,
        effectiveMs: motorMs + multiplier * cognitiveMs}))}}});
  const target = fixture('target', 41, 100, 20), faster = fixture('faster', 41, 90, 40), lower = fixture('lower', 40, 80, 80);
  assert.equal(withinBudget(lower, target), true);
  assert.equal(withinBudget(lower, target, true), false);
  assert.equal(withinBudget({...target, toned: true}, target), false);
  assert.equal(withinBudget({...target, memory: {...target.memory, M: null}}, target), false);
  assert.equal(withinBudget({...target, memory: {...target.memory, V: null}}, target), true);
  assert.equal(withinBudget({...target, memory: {...target.memory, V: null}}, {...target, memory: {...target.memory, V: 1}}), false);
  assert.equal(withinBudget({...target, memory: {...target.memory, D: null, V: null}}, target, true), true);
  const result = compareCohort([target, faster, lower, {...faster, id: 'alias'}], target, true);
  assert.equal(result.layoutCount, 2);
  assert.deepEqual(result.ranks.map(r => r.rank), [2, 1, 1]);
  assert.equal(result.fasterMotorWithMoreCognitiveCost, 1);
  near(result.tradeoffs[0].cognitiveMultiplierBreakEven, .5);
});
