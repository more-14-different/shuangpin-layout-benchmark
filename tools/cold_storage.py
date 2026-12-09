"""Cold-storage catalog lookup, relocated-safe payload verification, and conflict-safe restore."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import secrets
import shutil
import sys
import tempfile
from pathlib import Path

from verify_cold_storage import METADATA as DEFAULT_METADATA, ROOT as DEFAULT_ROOT, child, read as read_json


def utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def load_catalog(metadata_root: Path = DEFAULT_METADATA) -> dict:
    return read_json(metadata_root / 'catalog.json')


def resolve_cold_root(catalog: dict, cold_root: Path | None) -> Path:
    if cold_root is not None:
        return cold_root.resolve()
    return Path(catalog['coldRootHint']).resolve()


def iter_batches(catalog: dict, metadata_root: Path = DEFAULT_METADATA, batch_filter: str | None = None):
    wanted = batch_filter.casefold() if batch_filter else None
    matched = 0
    for entry in catalog['entries']:
        if wanted is not None and entry['archiveId'].casefold() != wanted:
            continue
        matched += 1
        meta_dir = child(metadata_root, entry['metadataRelative'])
        manifest = read_json(meta_dir / 'manifest.json')
        yield entry, meta_dir, manifest
    if wanted is not None and matched == 0:
        raise ValueError(f'Unknown archiveId: {batch_filter}')


def locate_files(
    query: str = '',
    *,
    metadata_root: Path = DEFAULT_METADATA,
    cold_root: Path | None = None,
    batch_filter: str | None = None,
) -> list[dict]:
    catalog = load_catalog(metadata_root)
    cold = resolve_cold_root(catalog, cold_root)
    needle = query.replace('\\', '/').casefold()
    results = []
    for entry, _meta_dir, manifest in iter_batches(catalog, metadata_root, batch_filter):
        archive_dir = child(cold, entry['archiveRelative'])
        groups_by_prefix = [
            (g['sourceRelative'].rstrip('/') + '/', g)
            for g in manifest.get('groups', [])
        ]
        for row in manifest['files']:
            src_rel = row['sourceRelative']
            if needle and needle not in src_rel.casefold() and needle not in row['sha256'].casefold():
                continue
            cold_path = child(archive_dir, row['coldRelative'])
            group_info = None
            for prefix, g in groups_by_prefix:
                if src_rel == g['sourceRelative'] or src_rel.startswith(prefix):
                    group_info = g
                    break
            results.append({
                'archiveId': entry['archiveId'],
                'captureCommit': entry['captureCommit'],
                'sourceRelative': src_rel,
                'coldRelative': row['coldRelative'],
                'coldPath': str(cold_path),
                'bytes': row['bytes'],
                'sha256': row['sha256'],
                'group': row.get('group') or (group_info.get('group') if group_info else None),
                'purpose': group_info.get('purpose') if group_info else None,
            })
    return results


def verify_payload(
    *,
    metadata_root: Path = DEFAULT_METADATA,
    cold_root: Path | None = None,
    batch_filter: str | None = None,
) -> dict:
    catalog = load_catalog(metadata_root)
    cold = resolve_cold_root(catalog, cold_root)
    checked_batches = []
    total_files = 0
    total_bytes = 0
    for entry, _meta_dir, manifest in iter_batches(catalog, metadata_root, batch_filter):
        archive_dir = child(cold, entry['archiveRelative'])
        batch_files = 0
        batch_bytes = 0
        for row in manifest['files']:
            path = child(archive_dir, row['coldRelative'])
            if not path.is_file():
                raise FileNotFoundError(f"Missing payload file: {path}")
            actual_size = path.stat().st_size
            if actual_size != row['bytes']:
                raise ValueError(f"Size mismatch for {row['coldRelative']}: expected {row['bytes']}, got {actual_size}")
            actual_sha = sha256_file(path)
            if actual_sha != row['sha256']:
                raise ValueError(f"SHA-256 mismatch for {row['coldRelative']}: expected {row['sha256']}, got {actual_sha}")
            batch_files += 1
            batch_bytes += actual_size
        checked_batches.append({
            'archiveId': entry['archiveId'],
            'archiveDir': str(archive_dir),
            'files': batch_files,
            'bytes': batch_bytes,
        })
        total_files += batch_files
        total_bytes += batch_bytes
    return {
        'coldRoot': str(cold),
        'batches': checked_batches,
        'verifiedFiles': total_files,
        'verifiedBytes': total_bytes,
    }


def _normalize_prefix(prefix: str | None) -> str:
    if not prefix:
        return ''
    return prefix.replace('\\', '/').strip('/')


def restore_files(
    batch_id: str,
    *,
    prefix: str | None = None,
    metadata_root: Path = DEFAULT_METADATA,
    cold_root: Path | None = None,
    target_root: Path = DEFAULT_ROOT,
    dry_run: bool = False,
    write_receipt: bool = True,
) -> dict:
    catalog = load_catalog(metadata_root)
    cold = resolve_cold_root(catalog, cold_root)
    target = target_root.resolve()
    norm_prefix = _normalize_prefix(prefix)

    batches = list(iter_batches(catalog, metadata_root, batch_id))
    entry, _meta_dir, manifest = batches[0]
    archive_dir = child(cold, entry['archiveRelative'])

    selected = []
    for row in manifest['files']:
        src_rel = row['sourceRelative']
        if not norm_prefix or src_rel == norm_prefix or src_rel.startswith(norm_prefix + '/'):
            selected.append(row)
    if not selected:
        raise ValueError(f"No files in batch {batch_id} matched prefix {prefix!r}")

    conflicts = []
    identical = []
    to_restore = []
    for row in selected:
        dst = child(target, row['sourceRelative'])
        if dst.exists():
            if not dst.is_file():
                conflicts.append({'sourceRelative': row['sourceRelative'], 'reason': 'target-is-not-file'})
                continue
            existing_sha = sha256_file(dst)
            if existing_sha == row['sha256'] and dst.stat().st_size == row['bytes']:
                identical.append(row['sourceRelative'])
            else:
                conflicts.append({
                    'sourceRelative': row['sourceRelative'],
                    'reason': 'hash-mismatch',
                    'expectedSha256': row['sha256'],
                    'actualSha256': existing_sha,
                })
        else:
            to_restore.append(row)

    if conflicts:
        raise FileExistsError(
            'Refusing to overwrite conflicting target files: '
            + json.dumps(conflicts, ensure_ascii=False)
        )

    if dry_run:
        return {
            'dryRun': True,
            'archiveId': entry['archiveId'],
            'prefix': norm_prefix or '*',
            'targetRoot': str(target),
            'toRestoreCount': len(to_restore),
            'toRestoreBytes': sum(r['bytes'] for r in to_restore),
            'alreadyPresentIdentical': len(identical),
            'conflicts': 0,
        }

    run_id = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(4)
    restored_rows = []
    if to_restore:
        staging_parent = target / 'research/scratch'
        staging_parent.mkdir(parents=True, exist_ok=True)
        staging_dir = Path(tempfile.mkdtemp(prefix=f'.restore-staging-{run_id}-', dir=staging_parent))
        try:
            # Phase 1: Stage & hash-verify every file from cold payload before touching working tree
            staged_pairs = []
            for row in to_restore:
                cold_file = child(archive_dir, row['coldRelative'])
                if not cold_file.is_file():
                    raise FileNotFoundError(f"Missing cold payload file: {cold_file}")
                staged_file = child(staging_dir, row['sourceRelative'])
                staged_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cold_file, staged_file)
                if staged_file.stat().st_size != row['bytes'] or sha256_file(staged_file) != row['sha256']:
                    raise ValueError(f"Staged restore verification failed: {row['sourceRelative']}")
                staged_pairs.append((staged_file, child(target, row['sourceRelative']), row))

            # Phase 2: Move verified files from staging into target working tree
            for staged_file, final_dst, row in staged_pairs:
                if final_dst.exists():
                    raise FileExistsError(f"Target appeared during staging: {final_dst}")
                final_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(staged_file), str(final_dst))
                restored_rows.append({
                    'sourceRelative': row['sourceRelative'],
                    'coldRelative': row['coldRelative'],
                    'bytes': row['bytes'],
                    'sha256': row['sha256'],
                })
        finally:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)

    result = {
        'kind': 'cold-storage-restore-receipt',
        'runId': run_id,
        'restoredAt': utc_now(),
        'archiveId': entry['archiveId'],
        'archiveRelative': entry['archiveRelative'],
        'manifestSha256': entry['metadataSha256']['manifest.json'],
        'prefix': norm_prefix or '*',
        'coldRoot': str(cold),
        'targetRoot': str(target),
        'restoredFiles': len(restored_rows),
        'restoredBytes': sum(r['bytes'] for r in restored_rows),
        'alreadyPresentIdentical': identical,
        'files': restored_rows,
    }

    if write_receipt:
        raw = (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
        fname = f'restore-{run_id}.json'
        local_ops = target / 'research/scratch/cold-storage-operations'
        local_ops.mkdir(parents=True, exist_ok=True)
        (local_ops / fname).write_bytes(raw)
        cold_ops = cold / catalog.get('layout', {}).get('coldOperationsParent', 'operations')
        if cold_ops.exists() and cold_ops.is_dir():
            (cold_ops / fname).write_bytes(raw)
        result['receiptFile'] = fname

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--metadata-root', type=Path, default=DEFAULT_METADATA, help='Path to docs/cold-storage')
    parser.add_argument('--cold-root', type=Path, default=None, help='Override catalog coldRootHint')
    sub = parser.add_subparsers(dest='command', required=True)

    p_loc = sub.add_parser('locate', help='Locate files across all cataloged cold batches')
    p_loc.add_argument('query', nargs='?', default='', help='Substring to match sourceRelative or sha256')
    p_loc.add_argument('--batch', default=None, help='Restrict lookup to one archiveId')
    p_loc.add_argument('--limit', type=int, default=50, help='Max rows to print in text mode (0 = unlimited)')
    p_loc.add_argument('--json', action='store_true', dest='as_json', help='Emit JSON')

    p_ver = sub.add_parser('verify-payload', help='Verify cold payload SHA-256 via catalog archiveRelative')
    p_ver.add_argument('--batch', default=None, help='Specific archiveId; omit or pass --all for all batches')
    p_ver.add_argument('--all', action='store_true', dest='verify_all', help='Verify all cataloged batches')

    p_res = sub.add_parser('restore', help='Stage, hash-verify, and conflict-safely restore files from cold storage')
    p_res.add_argument('--batch', required=True, help='archiveId to restore from')
    p_res.add_argument('--prefix', default=None, help='Relative path or directory prefix inside sourceRelative')
    p_res.add_argument('--target-root', type=Path, default=DEFAULT_ROOT, help='Repository root to restore into')
    p_res.add_argument('--dry-run', action='store_true', help='Preview restore plan and conflict checks without copying')

    args = parser.parse_args(argv)

    if args.command == 'locate':
        rows = locate_files(args.query, metadata_root=args.metadata_root, cold_root=args.cold_root, batch_filter=args.batch)
        if args.as_json:
            print(json.dumps({'count': len(rows), 'matches': rows}, ensure_ascii=False, indent=2))
        else:
            shown = rows if args.limit <= 0 else rows[: args.limit]
            for r in shown:
                mb = r['bytes'] / 1048576
                print(f"[{r['archiveId']}] {r['sourceRelative']} ({mb:.2f} MiB, sha256={r['sha256'][:12]}) -> {r['coldPath']}")
            if len(rows) > len(shown):
                print(f"... ({len(rows) - len(shown)} more matches; pass --limit 0 or --json for all)")
            elif not rows:
                print('No matching archived files found.')
        return 0

    if args.command == 'verify-payload':
        batch = None if args.verify_all or not args.batch else args.batch
        report = verify_payload(metadata_root=args.metadata_root, cold_root=args.cold_root, batch_filter=batch)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    if args.command == 'restore':
        report = restore_files(
            args.batch,
            prefix=args.prefix,
            metadata_root=args.metadata_root,
            cold_root=args.cold_root,
            target_root=args.target_root,
            dry_run=args.dry_run,
        )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == '__main__':
    raise SystemExit(main())
