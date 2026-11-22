'use strict';

// Expand only the memory ceiling around each frozen production layout. This
// consumes the committed four-key scores; neither the ignored HTML nor the
// external production dictionaries are needed to reproduce this report.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const assert = require('node:assert/strict');
const ROOT = path.resolve(__dirname, '..');
const SPECS = [
  {id: 'UED-3158ce08b5bc', name: '兰道与兰拼', budgets: [41, 42, 44, 48, null], displayBudgets: [41, 42, 44, null]},
  {id: 'RC26-39a5bfdc045342cd', name: '鹤道与鹤拼', budgets: [40, 42, 44, 48, null], displayBudgets: [40, 42, 44, null]},
  {id: 'CR-REF-7e650f7a4c', name: '莲道', budgets: [[21, 24], [22, 24], [24, 25], null], displayBudgets: [[21, 24], [22, 24], null]},
  {id: 'T2126-V52-M4-ec60a3637a99', name: '鹮道', budgets: [[18, 21], [20, 23], [22, 23], null], displayBudgets: [[18, 21], [20, 23], null]},
];
const MULTIPLIERS = [1, 2, 3, 5];
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
// Git checkout may translate LF to CRLF on Windows. These two provenance
// inputs are UTF-8 text, so hash their canonical Git text representation.
const canonicalTextHash = text => crypto.createHash('sha256').update(text.replace(/\r\n/g, '\n'), 'utf8').digest('hex');
const sha = file => canonicalTextHash(fs.readFileSync(file, 'utf8'));

function withinMemory(candidate, target, budget) {
  if (candidate.toned !== target.toned || !same(candidate.capacity, target.capacity)
      || candidate.scope !== target.scope || candidate.memory.definition !== target.memory.definition) return false;
  if (budget === null) return true;
  const m = candidate.memory;
  return target.toned
    ? Number.isFinite(m.lower) && Number.isFinite(m.guard) && m.lower <= budget[0] && m.guard <= budget[1]
    : Number.isFinite(m.M) && m.M <= budget;
}

function expandedMemoryComparisons(report, specs = SPECS) {
  return specs.map(spec => {
    const target = report.results.find(r => r.id === spec.id);
    assert.ok(target, 'missing production layout ' + spec.id);
    const pool = target.nativePool, coverage = target.summaries[pool].coverage;
    let originalCount;
    const rows = spec.budgets.map(budget => {
      const candidates = report.results.filter(r => withinMemory(r, target, budget)
        && same(r.summaries[pool].coverage, coverage));
      const cohort = [...new Map(candidates.map(r => [r.mappingSha256, r])).values()];
      assert.ok(cohort.some(r => r.mappingSha256 === target.mappingSha256), 'target excluded by memory ceiling');
      originalCount ??= cohort.length;
      const ranks = MULTIPLIERS.map(multiplier => {
        const score = r => {
          const value = r.summaries[pool].sensitivity.find(s => s.multiplier === multiplier);
          assert.ok(value && value.effectiveMs > 0, 'missing cost multiplier ' + multiplier);
          return value;
        };
        const sorted = cohort.map(r => ({id: r.id, memory: r.memory, ...score(r)}))
          .sort((a, b) => a.effectiveMs - b.effectiveMs || a.id.localeCompare(b.id, 'en'));
        const current = score(target), best = sorted[0];
        const differenceMs = current.effectiveMs - best.effectiveMs;
        return {multiplier, rank: 1 + sorted.filter(r => r.effectiveMs < current.effectiveMs - 1e-9).length,
          tied: sorted.filter(r => Math.abs(r.effectiveMs - current.effectiveMs) <= 1e-9).length,
          rankRatio: (1 + sorted.filter(r => r.effectiveMs < current.effectiveMs - 1e-9).length) / cohort.length,
          targetMs: current.effectiveMs, bestMs: best.effectiveMs,
          differenceMs, differenceMsPerHan: current.effectiveMsPerHan - best.effectiveMsPerHan,
          slowerThanBestPercent: 100 * differenceMs / best.effectiveMs,
          bestId: best.id, bestMemory: best.memory,
          second: sorted[1] || null};
      });
      return {budget, layoutCount: cohort.length, opponentCount: cohort.length - 1,
        addedOpponents: cohort.length - originalCount, coverage, ranks};
    });
    return {...spec, capacity: target.capacity, toned: target.toned, memory: target.memory,
      scope: target.scope, pool, rows};
  });
}

function budgetLabel(budget) {
  return budget === null ? '不限M' : '≤' + (Array.isArray(budget) ? budget.join('／') : budget);
}
function percent(value) {
  if (Math.abs(value) < 1e-12) return '0';
  return value.toFixed(value < .001 ? 5 : 3) + '%';
}

function renderReport(result) {
  const groups = result.groups;
  const all = group => group.rows.find(r => r.budget === null);
  const named = groups.map(g => g.name).join('、');
  const lines = ['# 现行双拼布局无辅四码CKT评估', '',
    `${named}在扩大记忆预算后仍接近本次已收录候选的最优性能，支持保留现行主码，继续进行七辅实验。这个结论以固定四码、冻结词频及候选成本模型为条件，不等同于七辅方案已经获益。`, '',
    '## 评分口径', '',
    '- 每次只输入四个主码后选重。21×21按二字词AUAU与四字词AAAA共池；21×26再加入三字词AAAU。',
    '- 原生四键CKT包含既有错误修复当量，再加非首选判断、扫描和翻页成本。无辅码、简码、AAA提前退出、连续文本移手分、固顶、用户学习或词长平衡。',
    '- 使用base、ext、tencent三份冻结词典，各词长全局Top10000；一个词按最大记录词频计一次，合法多音读法作为备选编码。各组覆盖率相同。',
    '- 候选成本基础参数：非首选判断600毫秒、每排除一个候选50毫秒、翻页300毫秒、每页6候选；×1／×2／×3／×5同步缩放这些成本。另计选重动作的运动成本沿用现有默认值0。这些是工程情景参数。',
    '- 选重成本倍率不是辅键数量或码长：每次仍固定四个主码、零个辅键；四键CKT保持不变，只缩放同码后的判断、扫描和翻页成本。',
    '- 四套现行布局始终不变，只扩大竞争集合的M上限；D/V不另设门槛。键域、带调状态、零声母口径和覆盖率保持一致，完全相同的音节编码映射只计一个布局。',
    '- 无调使用M-R2；带调使用M-T1下界／保守值双上限，两套记忆定义不直接混排。不限M仅指本次已收录的同口径候选。',
    '- 主比较量是相对当组、当倍率第一名的额外耗时百分比，即100×（当前耗时－第一名耗时）÷第一名耗时。对手数不含当前布局，新增数相对各系列第一行；排名及毫秒／词差值保存在JSON中。', '',
    '## 扩大记忆预算后的性能', ''];
  for (const g of groups) {
    const memory = g.toned ? `${g.memory.lower}／${g.memory.guard}` : String(g.memory.M);
    lines.push(`### ${g.name}`, '',
      `现行布局为\`${g.id}\`，${g.toned ? '带调' : '无调'}${g.capacity.join('×')}，${g.memory.definition}为${memory}。`, '',
      '| 竞争者M上限 | 对手数（新增） | 选重成本×1差距 | 选重成本×2差距 | 选重成本×3差距 | 选重成本×5差距 |',
      '|---|---:|---:|---:|---:|---:|');
    for (const row of g.rows.filter(r => g.displayBudgets.some(b => same(b, r.budget)))) {
      lines.push(`| ${budgetLabel(row.budget)} | ${row.opponentCount}（${row.addedOpponents ? '+' : ''}${row.addedOpponents}） | ${row.ranks.map(r => percent(r.slowerThanBestPercent)).join(' | ')} |`);
    }
    const full = all(g);
    lines.push('', `不限M时有${full.opponentCount}个对手，四档排名为${full.ranks.map(r => `${r.rank}/${full.layoutCount}`).join('、')}；额外模型耗时依次为${full.ranks.map(r => r.differenceMs.toFixed(3)).join('、')}毫秒／词。`, '');
  }
  const lotus = groups.find(g => g.id === 'CR-REF-7e650f7a4c');
  const ibis = groups.find(g => g.id === 'T2126-V52-M4-ec60a3637a99');
  lines.push('## 选型结论', '',
    `鹮道在全部${all(ibis).layoutCount}套同口径布局中，默认差距为${percent(all(ibis).ranks[0].slowerThanBestPercent)}，候选成本×2／×3／×5均第一，是这批候选中低记忆与四码性能结合最突出的布局。`, '',
    `莲道在全部${all(lotus).layoutCount}套同口径布局中，默认差距为${percent(all(lotus).ranks[0].slowerThanBestPercent)}，×2为${percent(all(lotus).ranks[1].slowerThanBestPercent)}，×3／×5均第一。×3领先第二名仅约${(all(lotus).ranks[2].second.effectiveMs - all(lotus).ranks[2].targetMs).toFixed(3)}毫秒／词，因此该倍率下的第一名不宜解释为明显优势。`, '',
    '兰道与兰拼偏重低主码碰撞。扩大M预算会使默认排名下降，但候选成本增大后仍非常接近最优；鹤道与鹤拼在四档参数下也保持百分之几以内的差距。当前结果没有给出必须更换四套主码的明显性能理由。', '',
    '后续固定这四套主码，比较五辅与七辅的完整输入成本：补辅消歧收益、辅键运动与错误成本，以及撤掉「的／了」快捷功能的代价。不能把本次无辅四码结论当作七辅净收益结论。', '',
    '## 数据与复现', '',
    '- 原始690套固定四码结果：[2026-11-22-main-code-ckt.json](2026-11-22-main-code-ckt.json)。',
    '- 扩大M预算后的分组、对手数、每档冠军、排名、毫秒差和百分比差：[2026-11-22-main-code-ckt-expanded-memory.json](2026-11-22-main-code-ckt-expanded-memory.json)。',
    '- `just main-code-ckt-report`从已提交的四码结果重建本报告，无需外部生产目录或被忽略的HTML。',
    '- `just main-code-ckt`重新评分、验证原碰撞统计，再生成本报告；需要冻结HTML和生产词典。',
    '- `just main-code-ckt-test`验证四码竞争、候选成本、辅键语义及扩大M预算后的分组与差距计算。',
    '- 本轮原始四码评分覆盖690套布局，并对366套已有跨词长碰撞结果独立回放一致。', '');
  return lines.join('\n');
}

function main() {
  const input = path.resolve(process.argv[2] || path.join(ROOT, 'research/notes/2026-11-22-main-code-ckt.json'));
  const output = path.resolve(process.argv[3] || path.join(ROOT, 'research/notes/2026-11-22-main-code-ckt-expanded-memory.json'));
  const report = JSON.parse(fs.readFileSync(input, 'utf8'));
  const result = {version: 'main-code-ckt-expanded-memory-v1',
    contract: {comparison: 'Fixed-four main-code CKT; frozen production layouts; increase only memory ceiling without separate D/V limits.',
      milliseconds: 'frequency-weighted milliseconds per word; each group and multiplier compared to its own minimum',
      percent: '100 * (targetMs - bestMs) / bestMs',
      count: 'mapping-deduplicated opponent count excludes target; added opponents relative to original memory ceiling',
      fixed: ['key capacity', 'tone status', 'zero-onset scope', 'coverage', 'corpus', 'cognitive multiplier'],
      multipliers: MULTIPLIERS, memory: 'M-R2 and M-T1 remain separate; toned ceilings constrain lower and guard'},
    source: {file: path.relative(ROOT, input).replaceAll('\\', '/'), sha256: sha(input)},
    generatorSha256: sha(__filename), hashNormalization: 'UTF-8 text with CRLF normalized to LF',
    groups: expandedMemoryComparisons(report)};
  fs.mkdirSync(path.dirname(output), {recursive: true});
  fs.writeFileSync(output, JSON.stringify(result, null, 2) + '\n');
  const markdown = output.replace(/\.json$/, '.md');
  assert.notEqual(markdown, output, 'output must end in .json');
  fs.writeFileSync(markdown, renderReport(result));
  console.log(JSON.stringify({output, report: markdown, groups: result.groups.length}));
}
if (require.main === module) main();
module.exports = {SPECS, MULTIPLIERS, canonicalTextHash, withinMemory, expandedMemoryComparisons, renderReport};
