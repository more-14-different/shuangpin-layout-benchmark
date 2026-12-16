import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import test from 'node:test';
import {render} from '../tools/update_readme_representatives.mjs';

const root = fileURLToPath(new URL('..', import.meta.url));

test('README representative/adoption generator is idempotent', () => {
  const result = spawnSync(process.execPath, ['tools/update_readme_representatives.mjs', '--check'], {
    cwd: root,
    encoding: 'utf8',
  });
  assert.equal(result.status, 0, `${result.stdout}\n${result.stderr}`);
});

test('generator patches legacy sections while preserving a footer', () => {
  const legacy = [
    '# 示例',
    '',
    '## 代表方案性能',
    '',
    '旧表',
    '',
    '## 实战采用',
    '',
    '旧方案',
    '',
    '下载：保留',
    '',
    '[^keep]: 保留',
    '',
  ].join('\n');
  const output = render(legacy, 'github');
  assert.match(output, /README_REPRESENTATIVES:START/);
  assert.match(output, /README_ADOPTION:START/);
  assert.match(output, /\| CKT v4 ↓ \|/);
  assert.match(output, /下载：保留/);
  assert.match(output, /\[\^keep\]: 保留/);
  assert.doesNotMatch(output, /旧表|旧方案/);
});

test('v5.1 toned results and same-family frontiers are not mislabeled as v4 or exact production sources', () => {
  const output = render('## 代表方案性能\n\n## 实战采用\n', 'github');
  const representativeRows = output.split('\n').filter(line => line.startsWith('|'));
  assert.ok(!representativeRows.some(line => line.includes('Pindu11-D11')));
  assert.match(output, /9\.559142 是 \*\*shape-only CKT v5\.1\*\*/);
  const productionRow = output.split('\n').find(line => line.startsWith('| `10aaf1dda23f`'));
  assert.match(productionRow, /同族研究前沿/);
  assert.match(productionRow, /精确生产快照.*docs\/shenyun-10aaf1dda23f-source\.json/);
});
