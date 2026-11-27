"""Verify archive bytes, or restored files under a repository root."""
import argparse
import hashlib
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--root', type=Path, help='Archive batch root; defaults to manifest coldRoot')
parser.add_argument('--restored-root', type=Path, help='Verify restored repository instead of cold payload')
args = parser.parse_args()
manifest = json.loads(Path(__file__).with_name('manifest.json').read_text(encoding='utf8'))
root = (args.restored_root or args.root or Path(manifest['coldRoot'])).resolve()
for row in manifest['files']:
    rel = row['sourceRelative'] if args.restored_root else row['coldRelative']
    path = (root / rel).resolve()
    if not path.is_relative_to(root):
        raise ValueError('Path escapes root: ' + rel)
    if path.stat().st_size != row['bytes']:
        raise ValueError('Size mismatch: ' + rel)
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != row['sha256']:
            raise ValueError('Hash mismatch: ' + rel)
print(f"Verified {len(manifest['files'])} files under {root}")
