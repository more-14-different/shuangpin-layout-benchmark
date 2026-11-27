"""Read-only catalog/metadata validation; payload hashing stays batch-specific."""
import argparse
import hashlib
import json
from pathlib import Path, PureWindowsPath

ROOT = Path(__file__).resolve().parents[1]
METADATA = ROOT / 'docs/cold-storage'


def child(root, relative):
    # Check Windows syntax too, even when verification runs on another OS.
    win = PureWindowsPath(relative)
    if not relative or win.drive or win.root or '..' in win.parts:
        raise ValueError('Unsafe relative path: ' + relative)
    base = root.resolve()
    path = (base / relative).resolve()
    if path == base or not path.is_relative_to(base):
        raise ValueError('Path escapes root: ' + relative)
    return path


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def verify(metadata, cold=None):
    catalog = read(metadata / 'catalog.json')
    if catalog['schemaVersion'] != 1:
        raise ValueError('Unsupported catalog version')
    if cold is not None:
        for name in ['catalog.json', 'README.md']:
            if (metadata / name).read_bytes() != (cold / name).read_bytes():
                raise ValueError('Root metadata differs: ' + name)
    ids = set()
    locations = set()
    total = 0
    for entry in catalog['entries']:
        ident = entry['archiveId'].casefold()
        if ident in ids:
            raise ValueError('Duplicate archive ID: ' + ident)
        ids.add(ident)
        local = child(metadata, entry['metadataRelative'])
        target = child(cold or metadata, entry['archiveRelative'])
        if str(target).casefold() in locations:
            raise ValueError('Duplicate archive location: ' + str(target))
        locations.add(str(target).casefold())
        if 'manifest.json' not in entry['metadataSha256']:
            raise ValueError('Missing manifest hash: ' + ident)
        for name, expected in entry['metadataSha256'].items():
            paths = [child(local, name)]
            if cold is not None:
                paths.append(child(target, name))
            for path in paths:
                if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                    raise ValueError('Metadata hash mismatch: ' + str(path))
        manifest = read(local / 'manifest.json')
        if manifest['batch'] != entry['archiveId']:
            raise ValueError('Manifest batch mismatch: ' + ident)
        if manifest['sourceCommit'] != entry['captureCommit']:
            raise ValueError('Capture commit mismatch: ' + ident)
        files = manifest['files']
        if len(files) != entry['fileCount'] or sum(r['bytes'] for r in files) != entry['logicalBytes']:
            raise ValueError('Inventory totals mismatch: ' + ident)
        sources = set()
        destinations = set()
        for row in files:
            source = child(ROOT, row['sourceRelative'])
            destination = child(target, row['coldRelative'])
            for path, seen in [(source, sources), (destination, destinations)]:
                key = str(path).casefold()
                if key in seen:
                    raise ValueError('Duplicate file path: ' + str(path))
                seen.add(key)
        total += len(files)
    return {'archives': len(ids), 'inventoryFiles': total, 'coldMetadataChecked': cold is not None,
            'payloadHashed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cold-root', type=Path, help='Also verify mirrored metadata on the mounted cold drive')
    args = parser.parse_args()
    print(json.dumps(verify(METADATA, args.cold_root)))


if __name__ == '__main__':
    main()
