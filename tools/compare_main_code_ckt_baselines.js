'use strict';

const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {lookupFor, encodeWord, summarize, reprice, MULTIPLIERS} = require('./score_main_code_ckt');
const {upstreamMotor, projectedMotor} = require('./ckt_v4_model');
const {canonicalTextHash} = require('./report_main_code_ckt');
const ROOT = path.resolve(__dirname, '..');
const DISPLAY_MULTIPLIERS = [1, 2, 3, 5];
const LABELS = {S005: '原键道', B04: '首道', S004: '小鹤',
  'UED-3158ce08b5bc': '兰道／兰拼', 'RC26-39a5bfdc045342cd': '鹤道／鹤拼',
  'CR-REF-7e650f7a4c': '莲道', 'T2126-V52-M4-ec60a3637a99': '鹮道'};
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const sha = file => canonicalTextHash(fs.readFileSync(file, 'utf8'));

function verifyReplay(actual, expected) {
  assert.deepEqual(actual.coverage, expected.coverage);
  for (const field of ['count', 'totalWeight', 'totalHanWeight']) assert.equal(actual.aggregate[field], expected.aggregate[field], field);
  for (const field of ['motorMs', 'cognitiveMs', 'effectiveMs', 'effectiveMsPerHan', 'nonFirst', 'rejected', 'pages', 'affected', 'crossAffected', 'crossLoss']) {
    assert.ok(Math.abs(actual.aggregate[field] - expected.aggregate[field]) < 1e-9, field + ' frozen replay mismatch');
  }
}

function comparePool(rows, pool) {
  assert.ok(['24', '234'].includes(pool), 'unknown fixed-four word pool');
  const reference = rows.find(r => r.id === 'S005');
  assert.ok(reference, 'S005 reference required');
  const ref = reference.summaries[pool];
  for (const r of rows) assert.deepEqual(r.summaries[pool].coverage, ref.coverage, r.id + ' different word coverage');
  const normalized = rows.map(r => {
    const summary = r.summaries[pool];
    return {id: r.id, name: LABELS[r.id] || r.name, capacity: r.capacity, toned: r.toned,
      memory: r.memory, aggregate: summary.aggregate,
      costs: DISPLAY_MULTIPLIERS.map(multiplier => {
        const s = summary.sensitivity.find(s => s.multiplier === multiplier);
        const baseline = ref.sensitivity.find(s => s.multiplier === multiplier);
        assert.ok(s && baseline, 'missing cost scenario');
        return {...s, score: 10 * (s.effectiveMs / baseline.effectiveMs),
          relativeToS005Percent: 100 * s.effectiveMs / baseline.effectiveMs,
          differenceFromS005Ms: s.effectiveMs - baseline.effectiveMs,
          differenceFromS005Percent: 100 * (s.effectiveMs / baseline.effectiveMs - 1)};
      })};
  });
  for (const row of normalized) for (const [i, cost] of row.costs.entries()) {
    cost.rankWithinComparison = 1 + normalized.filter(other => other.costs[i].effectiveMs < cost.effectiveMs - 1e-9).length;
    cost.comparedLayouts = normalized.length;
    cost.rankRatio = cost.rankWithinComparison / normalized.length;
  }
  const pairwise = normalized.filter(r => !['B04', 'S004', 'S005'].includes(r.id)).map(r => ({
    id: r.id, comparisons: normalized.filter(b => ['B04', 'S004', 'S005'].includes(b.id)).map(b => ({
      baselineId: b.id, costs: r.costs.map((s, i) => ({multiplier: s.multiplier,
        differenceMs: s.effectiveMs - b.costs[i].effectiveMs,
        differencePercent: 100 * (s.effectiveMs / b.costs[i].effectiveMs - 1)}))}))}));
  return {pool, codeFamilies: pool === '24' ? ['AUAU', 'AAAA'] : ['AUAU', 'AAAU', 'AAAA'],
    coverage: ref.coverage, rows: normalized, pairwise};
}

function render(result) {
  const lines = ['# 传统双拼与现行四套布局的无辅四码CKT比较', '',
    '比较首道双拼、小鹤双拼、原键道与兰道／兰拼、鹤道／鹤拼、莲道、鹮道。六个生产方案合为四种主码布局；同布局的形辅与调辅版本在本次无辅任务中是同一行。', '',
    '首道采用冻结B04；小鹤采用Rime double_pinyin_flypy 0.18的S004主路径，不使用macroxue变体或flypy21实验布局；原键道采用已修正的S005原版快照。三者的421项拼音映射及来源保存在独立夹具中。', '',
    '## 比较口径', '',
    '所有方案在每张表中使用完全相同的四码词池、冻结语料、候选排序、分页和成本参数。键域与记忆成本仍列作布局属性，本次不按M筛除传统对照；M-R2与M-T1不是同一记忆账。带调布局保留主码第二键中的声调信息。', '',
    '第一张表只比较二／四字词；第二张加入三字词AAAU。第二张表对21×21布局是标准四码控制任务，不是其生产环境中三字词AAA加形辅的回放。两张表均不含辅码、简码、提前退出、连续文本移手或固顶学习。', '',
    '选重成本倍率不表示辅键数量或输入码长。每次仍固定四个主码、零个辅键；无辅主码重码时，直接按候选名次选词。模型总耗时＝四键CKT＋倍率×（非首选判断＋候选扫描＋翻页成本），四键CKT不随倍率放大。', '',
    '基础选重参数为非首选判断600毫秒、每排除一个候选50毫秒、翻页300毫秒、每页6候选；首选的这项认知成本按0处理，另计选重动作的运动成本默认0。×1／×2／×3／×5是这些工程参数的敏感性分析。', '',
    '表内为相对原键道的模型耗时，原键道在各词池、各选重成本倍率下均为100%，越低越好；95%表示比原键道少耗时5%。括号内为名次／参评总数，只在表内七种布局间排名；完整CKT分和百分比差仍保存在JSON中。', ''];
  for (const p of result.pools) {
    lines.push(`## ${p.pool === '24' ? '二字词与四字词共池' : '二字词三字词四字词共池'}`, '',
      '| 布局 | 记忆项 | 选重成本×1 | 选重成本×2 | 选重成本×3 | 选重成本×5 |',
      '|---|---|---:|---:|---:|---:|');
    for (const r of p.rows) {
      const memory = r.toned ? `M-T1 ${r.memory.lower}／${r.memory.guard}` : `M-R2 ${r.memory.M}`;
      lines.push(`| ${r.name} | ${memory} | ${r.costs.map(s => `${s.relativeToS005Percent.toFixed(2)}%（${s.rankWithinComparison}/${s.comparedLayouts}）`).join(' | ')} |`);
    }
    lines.push('', '选重成本×1的分解如下，单位为模型毫秒／词；跨词长碰撞已进入候选成本，不另重复加罚分。', '',
      '| 布局 | 四键运动及既有错误当量 | 选重成本 | 合计 | 非首选率 |',
      '|---|---:|---:|---:|---:|');
    for (const r of p.rows) lines.push(`| ${r.name} | ${r.aggregate.motorMs.toFixed(3)} | ${r.aggregate.cognitiveMs.toFixed(3)} | ${r.aggregate.effectiveMs.toFixed(3)} | ${(100 * r.aggregate.nonFirst).toFixed(3)}% |`);
    lines.push('');
  }
  lines.push('## 比较结论', '',
    '在本次两种统一四码任务、四档候选成本下，四种现行布局均低于原键道S005的模型耗时。首道在三套传统基线中均最好；标准小鹤次之。', '',
    '兰道／兰拼优于原键道，但不优于首道。相对标准小鹤，二／四字词池在×1／×2时较快，×3／×5时较慢；加入三字词后，仅×1较快。这反映出M41及21×21键域约束下的运动与消歧取舍。', '',
    '鹤道／鹤拼在两个词池的四档成本中均优于小鹤，对首道则有七档较快；唯一反例是二／三／四字词池的×5成本。莲道和鹮道在两种词池、四档成本中均优于三套传统基线，其中鹮道始终为本表七种布局中最低耗时者。', '',
    '带调布局仍保留第二个主码中的声调信息，能够降低四码主码的剩余候选成本。这个优势属于当前四码编码任务，不应解释成输入法全功能、学习难度或真人实打速度的全面支配。', '');
  lines.push('## 数据和复现', '',
    '- [完整比较数据](2026-11-22-main-code-ckt-legacy-comparison.json)包含两种词池、四档候选成本，以及现行布局分别相对首道、小鹤、原键道的毫秒差和百分比差。',
    '- `just main-code-ckt-legacy`按冻结夹具补算三套传统基线，独立复算首道和原键道并校验与此前690套结果一致，然后生成本报告。',
    '- 词典缓存必须匹配原报告的三份词典哈希；没有缓存时从生产目录重建，仍须通过同一哈希检查。',
    '- 原始四套生产布局使用已提交的四码结果，未改动其主码、辅序或生产配置。', '');
  return lines.join('\n');
}

function main() {
  const originalPath = path.join(ROOT, 'research/notes/2026-11-22-main-code-ckt.json');
  const fixturePath = path.join(ROOT, 'research/config/main-code-ckt-legacy-baselines.json');
  const corpusPath = path.join(ROOT, 'research/.cache/main-code-ckt/corpus.json');
  const snapshotPath = path.join(__dirname, 'ckt_v4_upstream_role_tables.json');
  const original = read(originalPath), fixture = read(fixturePath);
  const originalHtmlHash = Object.entries(original.sourceHashes).find(([file]) => file.endsWith('.html'))?.[1];
  assert.equal(fixture.sourceHtmlSha256, originalHtmlHash, 'baseline mappings must come from the same frozen catalogue');
  if (!fs.existsSync(corpusPath)) execFileSync('python', ['-X', 'utf8', path.join(__dirname, 'export_main_code_ckt_corpus.py'),
    '--snow', process.env.SNOW_ROOT || 'D:/C2D/Documents/rime-snow-pinyin',
    '--cut', String(original.contract.cutPerWordLength), '--output', corpusPath], {
    input: JSON.stringify(fixture.allowedPinyin), stdio: ['pipe', 'inherit', 'inherit']});
  const corpus = read(corpusPath);
  assert.equal(corpus.cut, original.contract.cutPerWordLength);
  assert.deepEqual([...corpus.allowedPinyin].sort(), fixture.allowedPinyin);
  for (const [file, value] of Object.entries(corpus.sourceHashes)) {
    const expected = Object.entries(original.sourceHashes).find(([p]) => path.basename(p) === path.basename(file));
    assert.ok(expected, 'unrecognized corpus dictionary');
    assert.equal(value, expected[1], 'corpus dictionary changed: ' + file);
  }
  const snapshot = read(snapshotPath);
  // All compared layouts use only native letters, so no extension projection
  // or inferred continuous/long-code timing is involved.
  const motor = projectedMotor(upstreamMotor(snapshot), snapshot.keys, {});
  const baselines = fixture.entries.map(entry => {
    const lookup = lookupFor(entry, fixture.pinyin);
    const encoded = Object.fromEntries([2, 3, 4].map(k => [k, corpus.corpus[k].map(row => encodeWord(row, k, lookup))]));
    const summaries = Object.fromEntries(['24', '234'].map(pool => {
      const raw = summarize([...pool].flatMap(k => encoded[k]), motor);
      const {outcomes, ...summary} = raw;
      return [pool, {...summary, sensitivity: MULTIPLIERS.map(m => reprice(raw, m))}];
    }));
    const {codeList, toneKeysByTone, ...metadata} = entry;
    return {...metadata, summaries};
  });
  let replayCount = 0;
  for (const r of baselines.filter(r => ['B04', 'S005'].includes(r.id))) for (const pool of ['24', '234']) {
    verifyReplay(r.summaries[pool], original.results.find(x => x.id === r.id).summaries[pool]);
    replayCount++;
  }
  const rows = ['S005', 'B04', 'S004'].map(id => baselines.find(r => r.id === id))
    .concat(original.productionIds.map(id => original.results.find(r => r.id === id)));
  const result = {version: 'main-code-ckt-legacy-comparison-v1',
    contract: {comparison: 'Every row in each pool uses the same fixed-four code families and corpus; no memory filter.',
      original: original.contract, baselineIds: ['B04', 'S004', 'S005'],
      multiplierMeaning: 'Scale only non-first selection decision, candidate scanning and page costs; never scale main-code CKT or append auxiliary keys.',
      mainKeyCount: 4, auxiliaryKeyCount: 0,
      rankMeaning: 'Rank only within the seven explicitly compared mappings at the same pool and multiplier; not a full catalogue ranking.',
      sign: 'pairwise differencePercent=100*(productionMs/baselineMs-1); negative means production layout faster',
      score: 'S005=10 separately for each common pool and cognitive multiplier; lower is better'},
    sourceHashes: Object.fromEntries([originalPath, fixturePath, corpusPath, snapshotPath, __filename,
      path.join(__dirname, 'score_main_code_ckt.js'), path.join(__dirname, 'ckt_v4_model.js')]
      .map(file => [path.relative(ROOT, file).replaceAll('\\', '/'), sha(file)])),
    hashNormalization: 'UTF-8 text with CRLF normalized to LF',
    validation: {baselineMappingIds: baselines.map(r => r.id), independentFrozenReplays: replayCount,
      sameCorpusDictionaryHashes: true, sameCoveragePerPool: true},
    pools: ['24', '234'].map(pool => comparePool(rows, pool))};
  const output = path.join(ROOT, 'research/notes/2026-11-22-main-code-ckt-legacy-comparison.json');
  fs.writeFileSync(output, JSON.stringify(result, null, 2) + '\n');
  fs.writeFileSync(output.replace(/\.json$/, '.md'), render(result));
  for (const p of result.pools) console.log(JSON.stringify({pool: p.pool,
    rows: p.rows.map(r => ({id: r.id, scores: r.costs.map(s => s.score), motor: r.aggregate.motorMs,
      cognitive: r.aggregate.cognitiveMs, nonFirst: r.aggregate.nonFirst}))}));
  console.log(JSON.stringify({output, validation: result.validation}));
}
if (require.main === module) main();
module.exports = {LABELS, DISPLAY_MULTIPLIERS, verifyReplay, comparePool, render};
