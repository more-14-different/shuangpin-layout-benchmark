'use strict';

// Read-only Git ancestry audit. The JSON records the exact target commit being
// audited; committing that JSON later creates a descendant, not a self-reference.
const fs = require('node:fs');
const path = require('node:path');
const {execFileSync, spawnSync} = require('node:child_process');
const ROOT = path.resolve(__dirname, '..');
const git = (...args) => execFileSync('git', args, {cwd: ROOT, encoding: 'utf8'}).trim();

function main() {
  const target = process.argv[2] || 'main';
  const output = path.resolve(process.argv[3] || path.join(ROOT, 'research/notes/2026-11-22-main-branch-coverage.json'));
  const commit = git('rev-parse', '--verify', target + '^{commit}');
  const raw = git('for-each-ref', '--format=%(refname)\t%(objectname)\t%(symref)',
    'refs/heads', 'refs/remotes/origin', 'refs/remotes/gitee-audit');
  const refs = raw.split(/\r?\n/).filter(Boolean).flatMap(line => {
    const [ref, tip, symbolic] = line.split('\t');
    if (symbolic || ref === 'refs/heads/' + target || ref.endsWith('/main')) return [];
    const check = spawnSync('git', ['merge-base', '--is-ancestor', tip, commit], {cwd: ROOT, encoding: 'utf8'});
    if (check.error || ![0, 1].includes(check.status)) throw check.error || Error(check.stderr || 'Git ancestry check failed');
    const source = ref.startsWith('refs/heads/') ? 'local' : ref.startsWith('refs/remotes/origin/') ? 'github' : 'gitee';
    return [{ref, tip, source, absorbed: check.status === 0}];
  });
  const summary = Object.fromEntries(['local', 'github', 'gitee'].map(source => {
    const list = refs.filter(r => r.source === source);
    return [source, {branches: list.length, absorbed: list.filter(r => r.absorbed).length}];
  }));
  const report = {version: 'main-branch-ancestry-coverage-v1', target, auditedMainCommit: commit,
    definition: 'Every recorded branch tip must be an ancestor of the audited main commit. Main and symbolic aliases are excluded; refs are a fetched snapshot.',
    scope: 'Local branches plus fetched GitHub origin and Gitee gitee-audit heads. Historical archive compaction and conflict resolutions remain as integrated into main; ancestry is not a claim that every historical generated file is retained byte-for-byte.',
    reproduction: 'node tools/audit_main_branch_coverage.js main', summary, refs,
    allAbsorbed: refs.every(r => r.absorbed)};
  fs.mkdirSync(path.dirname(output), {recursive: true});
  fs.writeFileSync(output, JSON.stringify(report, null, 2) + '\n');
  console.log(JSON.stringify({auditedMainCommit: commit, summary, allAbsorbed: report.allAbsorbed, output}));
  if (!report.allAbsorbed) process.exitCode = 1;
}
if (require.main === module) main();
