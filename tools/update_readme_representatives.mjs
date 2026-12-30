import {readFileSync, writeFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import path from 'node:path';

const require = createRequire(import.meta.url);
const {score} = require('./integrate_completion_ckt_v4.js');
const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const results = JSON.parse(readFileSync(path.join(root, 'docs', 'CKT_v4_ALL_SCHEMES_RESULTS.json'), 'utf8'));
const generated = {
  representatives: {
    start: '<!-- README_REPRESENTATIVES:START（由 tools/update_readme_representatives.mjs 生成，请勿手改） -->',
    end: '<!-- README_REPRESENTATIVES:END -->',
  },
  adoption: {
    start: '<!-- README_ADOPTION:START（由 tools/update_readme_representatives.mjs 生成，请勿手改） -->',
    end: '<!-- README_ADOPTION:END -->',
  },
};

const historical = [
  ['SNF4-M37-AE-12', 'NF4', '21×26', '37/4/0', '399', '9.9692 / 10.6046 / 9.0590', '67.855'],
  ['R2-21X21-M38-01', 'R2', '21×21', '38/0/5', '373', '10.7153 / 10.7618 / 9.6446', '86.832'],
  ['R3-21X21-M43-06', 'R3', '21×21', '43/0/5', '373', '10.6631 / 10.6797 / 9.5851', '95.221'],
  ['R4-21X21-M41-07', 'R4', '21×21', '41/0/5', '373', '10.3236 / 10.7454 / 9.4286', '88.827'],
  ['R5-21X26-M39-09', 'R5', '21×26', '39/3/2', '399', '10.0252 / 10.6172 / 9.0640', '68.716'],
  ['R6-21X26-M42-16', 'R6', '21×26', '42/1/5', '399', '10.3905 / 10.6906 / 9.4175', '70.856'],
  ['R7-21X21-M40-01', 'R7', '21×21', '40/0/5', '373', '10.3619 / 10.7235 / 9.4840', '87.031'],
  ['R8-21X21-M40-01', 'R8', '21×21', '40/0/5', '373', '10.4131 / 10.7489 / 9.4988', '82.038'],
  ['R9-21X26-M37-05', 'R9', '21×26', '37/4/0', '399', '9.9382 / 10.5892 / 9.0343', '67.490'],
  ['R10-21X26-M39-08', 'R10', '21×26', '39/5/0', '399', '9.9167 / 10.5691 / 9.0195', '67.324'],
  ['R11-21X26-M39-05', 'R11 冻结', '21×26', '39/5/0', '399', '9.9158 / 10.5724 / 9.0241', '67.215'],
];

const postR11 = [
  {
    label: 'P3-Finetune-best',
    stage: 'P3 · 21×21 低温微调',
    domain: '21×21', mdv: '40/0/5', unique: '—', cktV4: 9.420200447339049,
    evidence: ['97b58a868caab6734afd150b687ecc2e0a8333bf', 'research/milestones/finetune/finetune-batch-04-gen-0100.json'],
  },
  {
    label: 'U357-21X21-M40-D0',
    stage: 'P4 · ProdGate／初代',
    domain: '21×21', mdv: '40/0/5', unique: '357', cktV4: 9.716420811869073,
    ensemble: '10.4733 / 10.8046 / 9.5129', completion: '89.917',
    evidence: ['11713b652cd6a2350d8bf6d0a16d3383d8f0038f', 'research/notes/2026-10-29-prodgate-directed-repair-final-report.md'],
  },
  {
    label: 'P5-Wide-best',
    stage: 'P5 · 21×26 宽域速度极值',
    domain: '21×26', mdv: '≤46/≤10/≤1', unique: '—', cktV4: 8.949768349178292,
    evidence: ['dc3b0ca4852d923f2384385910e3907eeb766d6e', 'research/seeds/ckt-v4/low-disp-20261026-gen0400/manifest.json'],
  },
  {
    label: 'P6-D1-Speed',
    stage: 'P6 · D≤1 速度极值',
    domain: '21×26', mdv: '37/1/1', unique: '—', cktV4: 9.167862,
    evidence: ['7a7e154f3f7d0c86653ee15e755ccd72e866e5e2', 'research/milestones/strict-d0/2026-10-30-strict-d0-production-closure-report.md'],
  },
  {
    label: 'Overall-17',
    stage: 'P6 · 低记忆均衡／初代',
    domain: '21×26', mdv: '36/1/1', unique: '399', cktV4: 9.185254321702468,
    ensemble: '10.8219 / 10.6847 / 9.5341', completion: '75.672',
    evidence: ['7a7e154f3f7d0c86653ee15e755ccd72e866e5e2', 'research/milestones/strict-d0/2026-10-30-strict-d0-production-closure-report.md'],
  },
  {
    label: 'P8-D3-Speed',
    stage: 'P8 · D≤3 速度极值',
    domain: '21×26', mdv: '38/3/1', unique: '—', cktV4: 9.050693,
    evidence: ['70545d9f182a97700f7b404e18487fb12738ce01', 'research/milestones/m40-d3/2026-10-31-m40-d3-production-final-report.md'],
  },
  {
    label: 'P8-D3-V0',
    stage: 'P8 · 基础元音原位极值',
    domain: '21×26', mdv: '38/3/0', unique: '—', cktV4: 9.073755,
    evidence: ['70545d9f182a97700f7b404e18487fb12738ce01', 'research/milestones/m40-d3/2026-10-31-m40-d3-production-final-report.md'],
  },
  {
    label: 'P8-v2-D3-Speed',
    stage: 'P8-v2 · 21×26 极速饱和',
    domain: '21×26', mdv: '39/3/1', unique: '399', cktV4: 9.040617,
    evidence: ['7ab6982', 'research/milestones/m40-d3-v2/2026-11-08-m40-d3-v2-production-final-report.md'],
  },
  {
    label: 'D3/V1 旗舰',
    stage: '2026-11 · 21×26 历史旗舰',
    domain: '21×26', mdv: '40/3/1', unique: '399', cktV4: 9.083575,
    evidence: ['ea30b89', 'research/notes/2026-11-09-d3v1-ckt-v51-soft-balance-aux-order-robustness.md'],
  },
  {
    label: 'QZ-e8f37a',
    stage: '2026-11 · 21×21 历史旗舰',
    domain: '21×21', mdv: '42/2/5', unique: '345', cktV4: 9.560735,
    evidence: ['ee5d9ba', 'research/notes/2026-11-09-e8f37a-ckt-v51-aux-order-robustness.md'],
  },
];

const targets = [
  {file: 'README.md', forge: 'github'},
  {file: 'README_CN.md', forge: 'gitee'},
];

function repoUrl(forge, repo, ref = 'main', file = '') {
  const hosts = {
    github: {host: 'https://github.com', benchmark: 'more-14-different/shuangpin-layout-benchmark', rime: 'ChenZhu-Xie/rime-snow-pinyin'},
    gitee: {host: 'https://gitee.com', benchmark: 'xie-chenzhu/shuangpin-layout-benchmark', rime: 'xie-chenzhu/rime-snow-pinyin'},
  };
  const source = hosts[forge];
  return `${source.host}/${source[repo]}/blob/${ref}/${file}`;
}

function markdownLink(label, url) {
  return `[${label}](${url})`;
}

function historicalCktV4(id) {
  const row = results.schemes[id];
  if (!row || !results.schemes.S005) throw new Error(`CKT v4 结果缺少方案：${id}`);
  return score(row.modes, results.schemes.S005.modes, results.cognitiveDefaults).toFixed(6);
}

function representativeSection(forge) {
  const rows = historical.map(([id, stage, domain, mdv, unique, ensemble, completion]) =>
    `| \`${id}\` | ${stage} | ${domain} | ${mdv} | ${unique} | ${historicalCktV4(id)} | ${ensemble} | ${completion} |`);
  for (const row of postR11) {
    const [ref, file] = row.evidence;
    const label = markdownLink(`\`${row.label}\``, repoUrl(forge, 'benchmark', ref, file));
    rows.push(`| ${label} | ${row.stage} | ${row.domain} | ${row.mdv} | ${row.unique} | ${row.cktV4.toFixed(6)} | ${row.ensemble ?? '—'} | ${row.completion ?? '—'} |`);
  }
  return [
    generated.representatives.start,
    '',
    `本表保留历史 ${markdownLink('CKT v4', repoUrl(forge, 'benchmark', 'main', 'docs/CKT_v4_SPEC.md'))} 成绩（越低越好，S005＝10），从冻结结果重算 NF4—R11，并列出早期速度极值、生产门禁方案和当时的实战均衡点。当前采用状态见下方「实战采用」；不以历史分数替代当前 CKT v5.2／CKT 6.1 v7。CKT v4 与历史「补全 CKT ms」不是同一数值轴；「—」表示未按旧指标补算。`,
    '',
    '| 方案 | 阶段／定位 | 键域 | M/D/V | U | CKT v4 ↓ | A7E-v5 / v4 / v6 ↓ | 补全 CKT ms ↓ |',
    '|---|---|---:|---:|---:|---:|---:|---:|',
    ...rows,
    '',
    `另一个带调研究代表 ${markdownLink('Pindu11-D11', repoUrl(forge, 'benchmark', 'ec47304', 'research/notes/2026-11-09-ckt-v51-toned-2121-pindu11-lowmd.md'))} 的 9.559142 是 **shape-only CKT v5.1**，记忆为该研究口径下的规则下界／守门值 24/26，437 是固定 11→7 韵列投影空间的带调占桶上界。这三项均不并入上表的 CKT v4、无调 M-R2 或 Common399 U 列。`,
    '',
    `P3/P5/P6/P8/P8-v2 的“速度极值”用于标记已探索地形，不等于可直接采用的生产方案；可投产性还需看人体工学门禁、重码和记忆成本。完整层级、状态规模与负结果见 ${markdownLink('R11 后探索总览', repoUrl(forge, 'benchmark', 'main', 'docs/POST_R11_EXPLORATION.md'))}。`,
    '',
    generated.representatives.end,
  ].join('\n');
}

function adoptionSection(forge) {
  const rimeReadme = (anchor = '') =>
    repoUrl(forge, 'rime', 'main', (forge === 'gitee' ? 'README_CN.md' : 'README.md') + (anchor ? `#${anchor}` : ''));
  const link = (label, repo, file) => markdownLink(label, repoUrl(forge, repo, 'main', file));
  const layouts = [
    ['10aaf1dda23f', '无调 21×21', [['冰雪兰道', 'snow_landao'], ['冰雪兰拼', 'snow_lanpin']], 'research/config/untoned-2121-wsx4-nv-qr-frontier.json', 'docs/landao.md'],
    ['cde16cd0e256', '无调 23×23', [['冰雪竹道', 'snow_zhudao'], ['冰雪竹拼', 'snow_zhupin']], 'research/config/untoned-2323-d1-ksl-mnemonic-pareto-ckt61-v7.json', 'docs/zhu.md'],
    ['FINAL_M2_D2_CGX', '无调 21×26', [['冰雪鹤道', 'snow_hedao'], ['冰雪鹤拼', 'snow_hepin']], 'research/config/untoned-2126-final-m2-d2-cgx.json', 'docs/hedao.md'],
    ['T2121-WSX4-G8-M15-NV-QR', '带调 21×21', [['冰雪莲道', 'snow_liandao']], 'research/config/toned-2121-wsx4-nv-qr.json', 'docs/liandao.md'],
    ['T2323-WSX5P-G9-M14-D1', '带调 23×23', [['冰雪柳道', 'snow_liudao']], 'research/config/toned-2323-wsx5p-g9-m14-d1.json', 'docs/liudao.md'],
    ['T2330-COL10-M11-D1-RP75', '带调 23×30', [['冰雪蝉道', 'snow_chandao']], 'research/config/toned-2330-col10-m11-d1-rp75.json', 'docs/chandao.md'],
    ['T2126-QAZ7-M15-RP34-ER', '带调 21×26', [['冰雪鹮道', 'snow_huandao']], 'research/config/toned-2126-qaz7-m15-er.json', 'docs/huandao.md'],
  ];
  const rows = layouts.map(([id, domain, schemes, source, implementation]) => {
    const names = schemes.map(([name, schema]) => link(name, 'rime', `${schema}.schema.yaml`)).join('／');
    const sourceLabels = {
      '10aaf1dda23f': '同族研究前沿',
      cde16cd0e256: '研究前沿 C1',
      'T2121-WSX4-G8-M15-NV-QR': '研究配置 2debfa94',
      'T2323-WSX5P-G9-M14-D1': '研究配置 ec5d877c',
      'T2330-COL10-M11-D1-RP75': '研究配置 65d506a4',
    };
    const research = link(sourceLabels[id] ?? '研究配置', 'benchmark', source);
    const snapshot = id === '10aaf1dda23f'
      ? `${link('精确生产快照', 'rime', 'docs/shenyun-10aaf1dda23f-source.json')} · `
      : '';
    return `| \`${id}\` | ${domain} | ${names} | ${research} | ${snapshot}${link('生产实现与辅序', 'rime', implementation)} |`;
  });
  return [
    generated.adoption.start,
    '',
    '<a id="production-layouts"></a>',
    '',
    `截至 2026-12-30，${markdownLink('rime-snow-pinyin 的当前布局说明', rimeReadme('current-layouts'))} 采用本项目的 **7 份布局、10 套生产双拼方案**。三份无调布局各由形辅和调辅两套方案共用，四份带调布局各用于一套形辅方案。`,
    '',
    '| 布局标识 | 编码范围 | 当前采用方案 | 研究来源 | 运行仓库 |',
    '|---|---|---|---|---|',
    ...rows,
    '',
    `当前模型比较见 ${markdownLink('运行仓库 README 的完整 benchmark', rimeReadme('current-benchmark'))}；实际编码、简码、选词与按键回放见 ${markdownLink('研究报告与审计资料', rimeReadme('research-evidence'))}。本仓库保存搜索方法、前沿与冻结配置；运行仓库保存生产路由、辅序及实际输入评测，两边的合同和指标版本需分别核对。`,
    '',
    `运行仓库的${link('5500 字实测总榜', 'rime', 'reports/5500字_生产方案键频总榜.md')}按批次列出十四套冰雪方案的实际按键，包含辅码、空格、Shift、标点与选重。这里的${link('连续双拼移手分', 'benchmark', 'docs/continuous-shuangpin.md')}按每字两个声韵键建模，两者的统计单位和输入任务不同。`,
    '',
    `经典${link('冰雪键道', 'rime', 'snow_jiandao.schema.yaml')}与${link('冰雪三拼', 'rime', 'snow_sanpin.schema.yaml')}仍随运行仓库发布，但不计入上表十套衍生方案。D3/V1、QZ-e8f37a、Overall-17 与 U357 是历史采用阶段，来源和成绩保留在上表之前的历史性能节，不再指向已经移除的初代 schema 或旧 README 锚点。`,
    '',
    '`10aaf1dda23f` 不在上述同族前沿 JSON 的候选集合中；其精确码表、辅序和来源哈希以运行仓库的生产快照为准。',
    '',
    '布局来源与实装链接跟随两仓库的 `main`；精确复现版本应查看配置中的来源提交、数据哈希及对应报告。',
    '',
    generated.adoption.end,
  ].join('\n');
}

function replaceSection(markdown, heading, body, trailingAnchors = []) {
  const newline = markdown.includes('\r\n') ? '\r\n' : '\n';
  const normalized = markdown.replaceAll('\r\n', '\n');
  const lines = normalized.split('\n');
  const start = lines.findIndex(line => line.trim() === heading);
  if (start < 0) throw new Error(`README 缺少章节：${heading}`);
  const end = lines.findIndex((line, index) => index > start
    && (/^##\s+/.test(line) || trailingAnchors.some(anchor => anchor.test(line))));
  const stop = end < 0 ? lines.length : end;
  const replacement = [lines[start], '', ...body.split('\n'), ''];
  return [...lines.slice(0, start), ...replacement, ...lines.slice(stop)].join(newline);
}

function render(markdown, forge) {
  let output = replaceSection(markdown, '## 代表方案性能', representativeSection(forge));
  output = replaceSection(output, '## 实战采用', adoptionSection(forge), [/^下载：/, /^\[\^/]);
  return output.endsWith('\n') ? output : `${output}\n`;
}

function main() {
  const check = process.argv.includes('--check');
  let changed = false;
  for (const target of targets) {
    const filename = path.join(root, target.file);
    const before = readFileSync(filename, 'utf8');
    const after = render(before, target.forge);
    if (before === after) continue;
    changed = true;
    if (!check) writeFileSync(filename, after, 'utf8');
    console.error(`${check ? '需要更新' : '已更新'} ${target.file}`);
  }
  if (check && changed) process.exitCode = 1;
  if (!changed) console.log('README 代表方案与实战采用章节已是最新。');
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) main();

export {render, replaceSection};
