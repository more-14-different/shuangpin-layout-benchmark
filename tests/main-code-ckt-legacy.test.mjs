import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
const {lookupFor} = require('../tools/score_main_code_ckt');
const {comparePool, verifyReplay, render} = require('../tools/compare_main_code_ckt_baselines');
const {auxiliarySemantics, toneKeysFromShapeKeys} = require('../tools/auxiliary_semantics');
const fixture = require('../research/config/main-code-ckt-legacy-baselines.json');
const original = require('../research/notes/2026-11-22-main-code-ckt.json');
const result = require('../research/notes/2026-11-22-main-code-ckt-legacy-comparison.json');
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} != ${b}`);

test('legacy fixtures identify standard Rime Xiaohe and retain complete two-key auxiliary-free mappings', () => {
  assert.deepEqual(fixture.entries.map(e => e.id), ['B04', 'S004', 'S005']);
  assert.equal(fixture.allowedPinyin.length, 399);
  for (const entry of fixture.entries) {
    assert.equal(entry.codeList.length, fixture.pinyin.length);
    const lookup = lookupFor(entry, fixture.pinyin);
    for (const py of fixture.allowedPinyin) assert.equal(lookup.get(py + '1')?.length, 2, entry.id + '/' + py);
    const semantics = auxiliarySemantics(entry.toneKeysByTone);
    assert.equal(semantics.toneDigitsByShapeMeaning, '42310');
    assert.equal(toneKeysFromShapeKeys(semantics.shapeKeysByMeaning), entry.toneKeysByTone);
  }
  const xiaohe = fixture.entries.find(e => e.id === 'S004');
  assert.equal(xiaohe.source, 'Rime double_pinyin_flypy 0.18');
  const lookup = lookupFor(xiaohe, fixture.pinyin);
  assert.equal(lookup.get('ai1'), 'AI');
  assert.equal(lookup.get('shi4'), 'UI');
  assert.equal(lookup.get('weng1'), 'WG');
});

test('normalization always uses the same word pool and rejects coverage differences', () => {
  const rows = ['S005', 'B04'].map(id => original.results.find(r => r.id === id));
  const twoFour = comparePool(rows, '24'), all = comparePool(rows, '234');
  assert.ok(twoFour.rows[0].costs.every(s => s.score === 10));
  assert.ok(all.rows[0].costs.every(s => s.score === 10));
  assert.ok(twoFour.rows[0].costs.every(s => s.rankWithinComparison === 2 && s.comparedLayouts === 2));
  assert.ok(twoFour.rows[1].costs.every(s => s.rankWithinComparison === 1 && s.comparedLayouts === 2));
  near(twoFour.rows[1].costs[0].score, 9.564987424417453);
  near(all.rows[1].costs[0].score, 9.445613881486791);
  const invalid = structuredClone(rows);
  invalid[1].summaries['24'].coverage['2']--;
  assert.throws(() => comparePool(invalid, '24'), /different word coverage/);
  assert.throws(() => comparePool(rows, 'native'), /unknown fixed-four word pool/);
  const changed = structuredClone(rows[0].summaries['24']);
  changed.aggregate.cognitiveMs++;
  assert.throws(() => verifyReplay(changed, rows[0].summaries['24']), /frozen replay mismatch/);
});

test('seven-layout artifact retains explicit cost tradeoffs and pairwise percentage denominators', () => {
  assert.equal(result.validation.independentFrozenReplays, 4);
  for (const p of result.pools) {
    assert.equal(p.rows.length, 7);
    const reference = p.rows.find(r => r.id === 'S005');
    assert.ok(reference.costs.every(s => s.score === 10));
    for (const r of p.rows) for (const [i, s] of r.costs.entries()) {
      near(s.score, 10 * s.effectiveMs / reference.costs[i].effectiveMs);
      near(s.effectiveMs, r.aggregate.motorMs + s.multiplier * r.aggregate.cognitiveMs);
      assert.equal(s.comparedLayouts, 7);
      assert.equal(s.rankWithinComparison, 1 + p.rows.filter(other => other.costs[i].effectiveMs < s.effectiveMs - 1e-9).length);
      near(s.rankRatio, s.rankWithinComparison / s.comparedLayouts);
      near(s.modelWordsPerSecond, 1000 / s.effectiveMs);
      near(s.throughputRatioToS005, reference.costs[i].effectiveMs / s.effectiveMs);
      near(s.throughputGainVsS005Percent, 100 * (reference.costs[i].effectiveMs / s.effectiveMs - 1));
    }
    for (const r of p.pairwise) {
      const current = p.rows.find(row => row.id === r.id);
      for (const baseline of r.comparisons) {
        const control = p.rows.find(row => row.id === baseline.baselineId);
        for (const [i, s] of baseline.costs.entries()) near(s.differencePercent,
          100 * (current.costs[i].effectiveMs / control.costs[i].effectiveMs - 1));
      }
    }
  }
  const pool = result.pools.find(p => p.pool === '234');
  const get = id => pool.rows.find(r => r.id === id);
  assert.ok(get('RC26-39a5bfdc045342cd').costs[0].effectiveMs < get('B04').costs[0].effectiveMs);
  assert.ok(get('RC26-39a5bfdc045342cd').costs[3].effectiveMs > get('B04').costs[3].effectiveMs);
  assert.ok(render(result).includes('第二张表对21×21布局是标准四码控制任务'));
  assert.ok(render(result).includes('每次仍固定四个主码、零个辅键'));
  assert.ok(render(result).includes('选重成本×5'));
});

test('report has exactly two independently ranked throughput tables with tone and key domains', () => {
  const text = render(result);
  assert.equal((text.match(/^\| 排名 \|/gm) || []).length, 2);
  assert.equal((text.match(/^\|---:/gm) || []).length, 2);
  assert.equal((text.match(/^\| 7 \| 原键道［无调21×21］（0\.00%）/gm) || []).length, 2);
  assert.ok(text.includes('鹮道［带调21×26］（+33.03%）'));
  assert.ok(text.includes('莲道［带调21×21］（+27.08%）'));
  assert.ok(text.includes('小鹤［无调26×26］（+10.56%）'));
  assert.ok(text.includes('鹤道／鹤拼［无调21×26］（+10.67%）'));
  assert.ok(text.includes('| 3 | 鹤道／鹤拼［无调21×26］（+8.18%） | 鹤道／鹤拼［无调21×26］（+9.10%） | 鹤道／鹤拼［无调21×26］（+9.77%） | 首道［无调26×26］（+11.07%） |'));
  assert.ok(text.includes('模型吞吐率提升率'));
});
