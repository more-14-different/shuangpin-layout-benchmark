"""Unit tests for cold-storage verification, lookup, relocation resolution, and conflict-safe restore."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))

import cold_storage  # noqa: E402
import verify_cold_storage  # noqa: E402


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class ColdStorageTest(unittest.TestCase):
    def _build_fixture(self, tmp: Path):
        meta = tmp / 'docs/cold-storage'
        cold = tmp / 'cold-drive'
        hot = tmp / 'repo-target'
        (cold / 'operations').mkdir(parents=True)
        hot.mkdir(parents=True)

        payload_bytes = b'hello cold storage payload\n'
        payload_sha = sha256_bytes(payload_bytes)
        archive_id = '2026-11-28-main-fe5e46a'

        # Simulate a relocated batch: manifest.coldRoot still holds frozen legacy path,
        # while catalog resolves it under archives/<archive_id> and batches/<archive_id>.
        manifest = {
            'schemaVersion': 1,
            'batch': archive_id,
            'sourceRoot': str(hot),
            'coldRoot': str(cold / archive_id),
            'sourceCommit': 'fe5e46ac6f9fd367129b783d2209712929618c4d',
            'groups': [
                {
                    'group': 'demo-cache',
                    'sourceRelative': 'research/.cache/demo',
                    'coldRelative': 'payload/research/.cache/demo',
                    'purpose': 'unit-test-fixture',
                }
            ],
            'files': [
                {
                    'sourceRelative': 'research/.cache/demo/sample.txt',
                    'coldRelative': 'payload/research/.cache/demo/sample.txt',
                    'bytes': len(payload_bytes),
                    'sha256': payload_sha,
                }
            ],
        }
        manifest_raw = (json.dumps(manifest, indent=2) + '\n').encode('utf-8')
        readme_raw = b'# Test Batch\n'

        local_batch = meta / 'batches' / archive_id
        cold_batch = cold / 'archives' / archive_id
        local_batch.mkdir(parents=True)
        (cold_batch / 'payload/research/.cache/demo').mkdir(parents=True)
        (cold_batch / 'payload/research/.cache/demo/sample.txt').write_bytes(payload_bytes)

        for d in (local_batch, cold_batch):
            (d / 'manifest.json').write_bytes(manifest_raw)
            (d / 'README.md').write_bytes(readme_raw)

        catalog = {
            'schemaVersion': 1,
            'projectId': 'shuangpin-layout-benchmark',
            'coldRootHint': str(cold),
            'repositoryRootHint': str(hot),
            'entries': [
                {
                    'archiveId': archive_id,
                    'archiveRelative': f'archives/{archive_id}',
                    'metadataRelative': f'batches/{archive_id}',
                    'captureBranch': 'main',
                    'captureCommit': 'fe5e46ac6f9fd367129b783d2209712929618c4d',
                    'mode': 'move',
                    'status': 'verified-source-files-removed',
                    'fileCount': 1,
                    'logicalBytes': len(payload_bytes),
                    'metadataSha256': {
                        'manifest.json': sha256_bytes(manifest_raw),
                        'README.md': sha256_bytes(readme_raw),
                    },
                }
            ],
            'layout': {
                'newMetadataParent': 'batches',
                'newArchiveParent': 'archives',
                'coldOperationsParent': 'operations',
            },
        }
        cat_raw = (json.dumps(catalog, indent=2) + '\n').encode('utf-8')
        root_readme_raw = b'# Root Cold Index\n'
        for d in (meta, cold):
            (d / 'catalog.json').write_bytes(cat_raw)
            (d / 'README.md').write_bytes(root_readme_raw)

        return meta, cold, hot, archive_id, payload_bytes, payload_sha

    def test_verify_relocated_batch_and_locate(self):
        with tempfile.TemporaryDirectory() as td:
            meta, cold, _hot, archive_id, payload_bytes, payload_sha = self._build_fixture(Path(td))
            res = verify_cold_storage.verify(meta, cold)
            self.assertEqual(res['archives'], 1)
            self.assertEqual(res['inventoryFiles'], 1)
            self.assertTrue(res['coldMetadataChecked'])

            pay = cold_storage.verify_payload(metadata_root=meta, cold_root=cold)
            self.assertEqual(pay['verifiedFiles'], 1)
            self.assertEqual(pay['verifiedBytes'], len(payload_bytes))

            matches = cold_storage.locate_files('sample.txt', metadata_root=meta, cold_root=cold)
            self.assertEqual(len(matches), 1)
            self.assertEqual(matches[0]['archiveId'], archive_id)
            self.assertEqual(matches[0]['sha256'], payload_sha)
            self.assertIn('archives', matches[0]['coldPath'])

    def test_restore_stages_verifies_writes_receipt_and_blocks_conflicts(self):
        with tempfile.TemporaryDirectory() as td:
            meta, cold, hot, archive_id, payload_bytes, _sha = self._build_fixture(Path(td))

            # 1. Dry-run reports 1 file to restore and creates nothing
            dry = cold_storage.restore_files(
                archive_id,
                prefix='research/.cache/demo',
                metadata_root=meta,
                cold_root=cold,
                target_root=hot,
                dry_run=True,
            )
            self.assertTrue(dry['dryRun'])
            self.assertEqual(dry['toRestoreCount'], 1)
            self.assertFalse((hot / 'research/.cache/demo/sample.txt').exists())

            # 2. Real restore copies via staging, verifies hash, and mirrors receipt
            restored = cold_storage.restore_files(
                archive_id,
                prefix='research/.cache/demo',
                metadata_root=meta,
                cold_root=cold,
                target_root=hot,
            )
            self.assertEqual(restored['restoredFiles'], 1)
            target_file = hot / 'research/.cache/demo/sample.txt'
            self.assertEqual(target_file.read_bytes(), payload_bytes)
            receipt_name = restored['receiptFile']
            self.assertTrue((hot / 'research/scratch/cold-storage-operations' / receipt_name).is_file())
            self.assertTrue((cold / 'operations' / receipt_name).is_file())

            # 3. Re-running restore skips identical existing file safely
            rerun = cold_storage.restore_files(
                archive_id,
                prefix='research/.cache/demo',
                metadata_root=meta,
                cold_root=cold,
                target_root=hot,
                write_receipt=False,
            )
            self.assertEqual(rerun['restoredFiles'], 0)
            self.assertEqual(rerun['alreadyPresentIdentical'], ['research/.cache/demo/sample.txt'])

            # 4. Modifying hot file causes conflict refusal without overwriting
            target_file.write_bytes(b'modified local copy\n')
            with self.assertRaises(FileExistsError):
                cold_storage.restore_files(
                    archive_id,
                    prefix='research/.cache/demo',
                    metadata_root=meta,
                    cold_root=cold,
                    target_root=hot,
                )
            self.assertEqual(target_file.read_bytes(), b'modified local copy\n')

    def test_real_repo_catalog_offline_and_locate(self):
        res = verify_cold_storage.verify(ROOT / 'docs/cold-storage')
        self.assertGreaterEqual(res['archives'], 2)
        matches = cold_storage.locate_files('toned-2126-samecol', metadata_root=ROOT / 'docs/cold-storage')
        self.assertEqual(len(matches), 7)


if __name__ == '__main__':
    unittest.main()
