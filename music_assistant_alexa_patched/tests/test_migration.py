import importlib.util
import io
import json
from pathlib import Path
import sqlite3
import tarfile
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("migration", Path(__file__).resolve().parents[1] / "import_backup.py")
migration = importlib.util.module_from_spec(spec)
spec.loader.exec_module(migration)


def add(archive, name, content):
    member = tarfile.TarInfo(name)
    member.size = len(content)
    archive.addfile(member, io.BytesIO(content))


class MigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.backup = self.root / "backup.tar"
        self.data = self.root / "data"
        self.data.mkdir()
        (self.data / "options.json").write_text('{"safe_mode":false}')
        db = self.root / "library.db"
        with sqlite3.connect(db) as con:
            con.execute("CREATE TABLE example (name TEXT)")
            con.execute("INSERT INTO example VALUES ('demo')")
        self.db = db.read_bytes()

    def make_backup(self, bad=None, wrong=False):
        inner = io.BytesIO()
        with tarfile.open(fileobj=inner, mode="w:gz") as archive:
            add(archive, "data/settings.json", b'{"providers":{}}')
            add(archive, "data/library.db", self.db)
            add(archive, "data/.alexa/example", b"private-token")
            add(archive, "data/options.json", b'{"safe_mode":true}')
            add(archive, "data/.cache/cache", b"excluded")
            if bad == "traversal":
                add(archive, "data/../../outside", b"bad")
            if bad == "symlink":
                member = tarfile.TarInfo("data/link")
                member.type = tarfile.SYMTYPE
                member.linkname = "/etc/passwd"
                archive.addfile(member)
        with tarfile.open(self.backup, "w") as archive:
            add(archive, "./backup.json", json.dumps({"addons":[{"slug":migration.SOURCE_SLUG,
                "version":"9.9" if wrong else migration.SOURCE_VERSION}]}).encode())
            add(archive, "./" + migration.SOURCE_SLUG + ".tar.gz", inner.getvalue())

    def test_import_and_no_second_import(self):
        self.make_backup()
        self.assertTrue(migration.import_backup(self.backup, self.data))
        self.assertFalse(migration.import_backup(self.backup, self.data))
        self.assertEqual((self.data / ".alexa/example").read_bytes(), b"private-token")
        self.assertEqual((self.data / "options.json").read_text(), '{"safe_mode":false}')
        self.assertFalse((self.data / ".cache").exists())
        self.assertEqual((self.data / ".alexa/example").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.data / "library.db").read_bytes(), self.db)

    def test_wrong_version_no_writes(self):
        self.make_backup(wrong=True)
        with self.assertRaises(ValueError):
            migration.import_backup(self.backup, self.data)
        self.assertEqual(list(self.data.iterdir()), [self.data / "options.json"])

    def test_path_traversal_and_symlinks_rejected(self):
        for bad in ("traversal", "symlink"):
            self.make_backup(bad=bad)
            with self.assertRaises(ValueError):
                migration.import_backup(self.backup, self.data)
            self.assertEqual(list(self.data.iterdir()), [self.data / "options.json"])

    def test_no_overwrite(self):
        self.make_backup()
        (self.data / "settings.json").write_text("existing")
        with self.assertRaises(ValueError):
            migration.import_backup(self.backup, self.data)
        self.assertEqual((self.data / "settings.json").read_text(), "existing")

    def test_missing_backup(self):
        with self.assertRaises(ValueError):
            migration.import_backup(self.backup, self.data)
