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
          differenceFromS005Percent: 100 * (s.effectiveMs / baseline.effectiveMs - 1),
          modelWordsPerSecond: 1000 / s.effectiveMs,
          throughputRatioToS005: baseline.effectiveMs / s.effectiveMs,
          throughputGainVsS005Percent: 100 * (baseline.effectiveMs / s.effectiveMs - 1)};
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
    '表内为相对原键道的模型吞吐率提升率，计算为100×（原键道耗时÷当前方案耗时－1），越大越好；原键道为0%。模型任务吞吐率的单位是词／秒，等于1000÷模型毫秒／词。这不是耗时减少率，也不是真人实测输入速度。所有百分比直接从未舍入耗时换算。', '',
    '每列独立按耗时从低到高排序，只比较表内七种布局。每格格式为「方案名［主码是否带调＋首键×次键键域］（吞吐率提升百分比）」。带调／无调仅指双拼主码；形辅、调辅均不参与本次评分。完整CKT分、模型耗时、候选成本分解和各基线间的差值保留在JSON中。', ''];
  for (const p of result.pools) {
    lines.push(`## ${p.pool === '24' ? '二字词与四字词共池' : '二字词三字词四字词共池'}`, '',
      '| 排名 | 选重成本×1 | 选重成本×2 | 选重成本×3 | 选重成本×5 |',
      '|---:|---|---|---|---|');
    const columns = DISPLAY_MULTIPLIERS.map(multiplier => p.rows.map(row => ({row,
      cost: row.costs.find(s => s.multiplier === multiplier)}))
      .sort((a, b) => a.cost.effectiveMs - b.cost.effectiveMs || (a.row.id < b.row.id ? -1 : a.row.id > b.row.id ? 1 : 0)));
    for (let i = 0; i < p.rows.length; i++) {
      const cells = columns.map(column => {
        const {row, cost} = column[i], gain = cost.throughputGainVsS005Percent;
        const percent = Math.abs(gain) < 1e-10 ? '0.00%' : `${gain > 0 ? '+' : ''}${gain.toFixed(2)}%`;
        return `${row.name}［${row.toned ? '带调' : '无调'}${row.capacity.join('×')}］（${percent}）`;
      });
      lines.push(`| ${i + 1} | ${cells.join(' | ')} |`);
    }
    lines.push('');
  }
  lines.push('## 比较结论', '',
    '在本次两种统一四码任务、四档选重成本下，四种现行布局均优于原键道S005。默认选重成本×1时，两个词池的顺序一致：鹮道、莲道、鹤道／鹤拼、首道、兰道／兰拼、小鹤、原键道。三套传统基线中，首道始终最好，小鹤次之。', '',
    '鹮道始终为本表七种布局中最低耗时者；其相对原键道的模型吞吐率提升，在二／四字词池为+10.35%至+32.40%，在二／三／四字词池为+11.65%至+33.03%。莲道始终第二，两个词池的提升分别为+8.00%至+27.08%、+8.38%至+24.90%。两套带调布局随选重成本增加而获益更明显。', '',
    '鹤道／鹤拼在两个词池的四档成本中均优于小鹤，对首道则有七档较快；唯一反例是二／三／四字词池的×5选重成本，此时首道提升+11.07%，鹤道／鹤拼为+10.67%。', '',
    '兰道／兰拼优于原键道，但不优于首道。相对小鹤，二／四字词池在×1／×2时较快，×3／×5时较慢；加入三字词后，仅×1较快。兰道／兰拼使用21×21键域、M-R2为41；首道与小鹤使用26×26键域、M-R2分别为51与47，本次性能横比并未强制相同键域和记忆预算。', '',
    '带调布局仍保留第二个主码中的声调信息，能够降低四码主码的剩余候选成本。这个优势属于当前四码编码任务，不应解释成输入法全功能、学习难度或真人实打速度的全面支配。', '');
  lines.push('## 数据和复现', '',
    '- [完整比较数据](2026-11-22-main-code-ckt-legacy-comparison.json)包含两种词池、四档选重成本、表内排名、模型词／秒、相对原键道的吞吐率提升，以及相对首道、小鹤、原键道的毫秒差和耗时百分比差。',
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
      throughputMeaning: 'Model word tasks per second=1000/effectiveMs; ratioToS005=S005Ms/productionMs; gainPercent=100*(ratioToS005-1). Not measured end-to-end typing speed.',
      tablePresentation: 'Each multiplier column independently sorted by effectiveMs; cells show name, tone status, first-key x second-key domain and signed throughput gain versus S005.',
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
