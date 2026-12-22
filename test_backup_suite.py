import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from backup_suite import create_backup, verify_backup, restore_backup, retention_plan


class BackupTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "source").mkdir()
            (p / "source" / "hello.txt").write_text("synthetic data", encoding="utf-8")
            archive = p / "sample.zip"
            create_backup(p / "source", archive)
            self.assertEqual(len(verify_backup(archive)["files"]), 1)
            restore_backup(archive, p / "restored")
            self.assertEqual((p / "restored" / "hello.txt").read_text(), "synthetic data")
            self.assertEqual(retention_plan(p, 1), [])
            with self.assertRaises(FileExistsError):
                restore_backup(archive, p / "restored")

    def test_bad_manifest(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "bad.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("files/example.txt", "test")
                z.writestr("manifest.json", json.dumps({"version": 1, "files": {"files/example.txt": {"size": 4, "sha256": "wrong"}}}))
            with self.assertRaises(ValueError):
                verify_backup(archive)

    def test_path_traversal(self):
        with tempfile.TemporaryDirectory() as td:
            archive = Path(td) / "bad.zip"
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr("../escape.txt", "test")
            with self.assertRaises(ValueError):
                verify_backup(archive)


if __name__ == "__main__":
    unittest.main()
