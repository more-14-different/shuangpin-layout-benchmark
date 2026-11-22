"""Verify the frozen research integration without starting searches or modifying artifacts."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def main():
    manifest = json.loads((ROOT / 'research/notes/2026-11-22-history-integration.json').read_text(encoding='utf-8'))
    evidence = json.loads((ROOT / 'docs/research-history/evidence.json').read_text(encoding='utf-8'))
    heads = [row['commit'] for row in manifest['sourceHeads']]
    expected = {row['id'] for row in evidence['commits']}
    missing = set(git('rev-list', *heads, '--not', manifest['headBefore']).decode().splitlines())
    if len(expected) != 81 or missing != expected:
        raise ValueError('frozen source heads no longer match the 81-commit audit')
    for commit in [manifest['headBefore'], manifest['mainBefore'], *heads]:
        subprocess.run(['git', 'merge-base', '--is-ancestor', commit, 'HEAD'], cwd=ROOT, check=True)
    for branch in evidence['allLocalBranches']:
        subprocess.run(['git', 'merge-base', '--is-ancestor', branch['tip'], 'HEAD'], cwd=ROOT, check=True)
    for path in manifest['preservedArchivePaths']:
        expected_bytes = git('show', manifest['headBefore'] + ':' + path)
        # Checkout policy may translate newlines; Git blobs remain authoritative.
        if git('show', 'HEAD:' + path) != expected_bytes:
            raise ValueError('existing compact archive changed: ' + path)
    for row in manifest['omittedHistoricalBulk']:
        if (ROOT / row['path']).exists():
            raise ValueError('compacted bulk restored into the working tree: ' + row['path'])
        original = git('show', row['sourceCommit'] + ':' + row['path'])
        if hashlib.sha256(original).hexdigest() != row['sha256']:
            raise ValueError('historical bulk recovery hash mismatch: ' + row['path'])
    print(json.dumps({'sourceHeads': len(heads), 'historicalCommits': len(missing),
                      'snapshotBranchesCovered': len(evidence['allLocalBranches']),
                      'preservedArchives': len(manifest['preservedArchivePaths']),
                      'recoverableBulkFiles': len(manifest['omittedHistoricalBulk']),
                      'searchStarted': False}))


if __name__ == '__main__':
    main()
