import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
const {withinMemory, expandedMemoryComparisons, renderReport, canonicalTextHash} = require('../tools/report_main_code_ckt');
const report = require('../research/notes/2026-11-22-main-code-ckt.json');
const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-10, `${a} != ${b}`);

test('report provenance is stable across Windows and Git newline conventions', () => {
  assert.equal(canonicalTextHash('主码\nCKT\n'), canonicalTextHash('主码\r\nCKT\r\n'));
  assert.notEqual(canonicalTextHash('主码\nCKT\n'), canonicalTextHash('主码\nCKT'));
});

test('expanding only memory admits higher D/V but never mixes tone or key domain', () => {
  const target = {toned: false, capacity: [21, 21], scope: 'pure-y', memory: {definition: 'M-R2', M: 41, D: 2, V: 5}};
  const competitor = {...target, memory: {definition: 'M-R2', M: 42, D: 9, V: 5}};
  assert.equal(withinMemory(competitor, target, 41), false);
  assert.equal(withinMemory(competitor, target, 42), true);
  assert.equal(withinMemory({...competitor, toned: true}, target, null), false);
  assert.equal(withinMemory({...competitor, capacity: [21, 26]}, target, null), false);
  assert.equal(withinMemory({...competitor, scope: 'split-y-yu'}, target, null), false);
  const toned = {...target, toned: true, memory: {definition: 'M-T1', lower: 18, guard: 21}};
  assert.equal(withinMemory({...toned, memory: {...toned.memory, lower: 19, guard: 24}}, toned, [20, 23]), false);
});

test('frozen four-code results reproduce expanded counts and all four multipliers', () => {
  const groups = expandedMemoryComparisons(report);
  assert.deepEqual(groups.map(g => g.rows.at(-1).layoutCount), [318, 302, 24, 9]);
  assert.deepEqual(groups.map(g => g.rows.at(-1).opponentCount), [317, 301, 23, 8]);
  assert.deepEqual(groups.map(g => g.rows.at(-1).addedOpponents), [205, 56, 14, 6]);
  assert.deepEqual(groups.map(g => g.rows.at(-1).ranks.map(r => r.rank)), [[131, 66, 13, 7], [38, 15, 13, 31], [9, 3, 1, 1], [2, 1, 1, 1]]);
  for (const g of groups) {
    for (let i = 1; i < g.rows.length; i++) assert.ok(g.rows[i].layoutCount >= g.rows[i - 1].layoutCount);
    for (const row of g.rows) for (const r of row.ranks) {
      near(r.differenceMs, r.targetMs - r.bestMs);
      near(r.slowerThanBestPercent, 100 * (r.targetMs / r.bestMs - 1));
      near(r.rankRatio, r.rank / row.layoutCount);
      assert.ok(r.differenceMs >= 0);
    }
  }
  near(groups[0].rows.at(-1).ranks[0].slowerThanBestPercent, 1.7677104351502715);
  near(groups[3].rows.at(-1).ranks[0].slowerThanBestPercent, .10493735951864203);
  const text = renderReport({groups});
  assert.equal((text.match(/\| 竞争者M上限/g) || []).length, 4);
  assert.ok(text.includes('0.00049%'));
  assert.ok(text.includes('0.038毫秒／词'));
  assert.ok(text.includes('D/V不另设门槛'));
});
