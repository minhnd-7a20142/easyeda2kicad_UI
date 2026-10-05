from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import sys
import subprocess
import tempfile
import unittest

from werkzeug.security import generate_password_hash


ROOT = Path(__file__).resolve().parents[2]
for candidate in (ROOT / "src", ROOT / "server"):
    sys.path.insert(0, str(candidate))

from easyeda_server.config import ConfigurationError, Settings
from easyeda_server.jobs import ImportRequest, JobStore
from easyeda_server.git_sync import LibraryGitSync
from easyeda_server.web import create_app
from altium_lcsc_importer.catalog import update_catalog
from altium_lcsc_importer.converter import ConvertedPart


class FakeImporter:
    def search(self, query):
        return []


class FakeWritingImporter:
    def import_part(self, lcsc, schlib, pcblib, catalog, **kwargs):
        for path, content in (
            (schlib, b"test-schlib"),
            (pcblib, b"test-pcblib"),
            (catalog, b"test-catalog"),
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        return SimpleNamespace(status="imported", message=f"Imported {lcsc}")


class ServerTests(unittest.TestCase):
    def setUp(self):
        test_root = ROOT / "server" / "data" / "test-tmp"
        test_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=test_root)
        root = Path(self.temp.name)
        (root / "library" / ".git").mkdir(parents=True)
        self.settings = Settings(
            secret_key="x" * 40,
            username="admin",
            password_hash=generate_password_hash("correct horse battery staple", method="scrypt"),
            library_repo=root / "library",
            schlib_relative=Path("Altium/Library.SchLib"),
            pcblib_relative=Path("Altium/Library.PcbLib"),
            catalog_relative=Path("Altium/Library_Catalog.xlsx"),
            data_dir=root / "data",
            git_remote="origin",
            git_branch="main",
            git_author_name="Test Bot",
            git_author_email="test@example.invalid",
            cookie_secure=False,
            source_code_url="https://example.invalid/source",
            trusted_hosts=("localhost",),
            require_ssh_remote=False,
        )
        self.app = create_app(self.settings, importer=FakeImporter(), start_worker=False)
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp.cleanup()

    def _csrf(self):
        self.client.get("/login")
        with self.client.session_transaction() as session:
            return session["csrf_token"]

    def _login(self):
        token = self._csrf()
        return self.client.post(
            "/login",
            data={"username": "admin", "password": "correct horse battery staple", "csrf_token": token},
        )

    def test_login_and_authenticated_home(self):
        response = self._login()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_api_rejects_missing_csrf(self):
        self._login()
        response = self.client.post("/api/search", json={"query": "C2970074"})
        self.assertEqual(response.status_code, 400)

    def test_import_rejects_invalid_lcsc(self):
        self._login()
        with self.client.session_transaction() as session:
            token = session["csrf_token"]
        response = self.client.post(
            "/api/import",
            json={"lcsc": "../../bad"},
            headers={"X-CSRF-Token": token},
        )
        self.assertEqual(response.status_code, 400)

    def test_job_store_persists_queue(self):
        store = JobStore(self.settings.data_dir / "standalone.sqlite3")
        job_id = store.create(ImportRequest("C2970074", "skip", True))
        self.assertEqual(store.recent()[0]["id"], job_id)
        self.assertEqual(store.pending()[0][1].lcsc, "C2970074")

    def test_library_path_cannot_escape_repository(self):
        with self.assertRaises(ConfigurationError):
            self.settings.library_path(Path("../outside"))

    def test_catalog_uses_portable_library_paths(self):
        catalog = self.settings.library_repo / "Altium" / "Library_Catalog.xlsx"
        part = ConvertedPart(
            lcsc="C2970074",
            mpn="TEST-MPN",
            manufacturer="Test",
            description="Test part",
            symbol_name="TEST-MPN",
            footprint_name="TEST-FP",
            easyeda_uuid="symbol-uuid",
            footprint_uuid="footprint-uuid",
        )
        update_catalog(
            catalog,
            part,
            self.settings.library_repo / "Altium" / "Library.SchLib",
            self.settings.library_repo / "Altium" / "Library.PcbLib",
        )
        from openpyxl import load_workbook

        workbook = load_workbook(catalog, read_only=True)
        row = list(workbook.active.iter_rows(min_row=2, max_row=2, values_only=True))[0]
        headers = [cell.value for cell in workbook.active[1]]
        values = dict(zip(headers, row))
        workbook.close()
        self.assertEqual(values["SchLib Path"], "Library.SchLib")
        self.assertEqual(values["PcbLib Path"], "Library.PcbLib")

    def test_git_pipeline_commits_only_configured_outputs(self):
        root = Path(self.temp.name) / "git-integration"
        remote = root / "remote.git"
        working = root / "working"
        root.mkdir()

        def git(*args, cwd=None):
            return subprocess.run(
                ["git", *args], cwd=cwd, text=True, capture_output=True, check=True
            ).stdout.strip()

        git("init", "--bare", str(remote))
        git("init", "-b", "main", str(working))
        (working / "README.md").write_text("library test\n", encoding="utf-8")
        git("config", "user.name", "Test Bot", cwd=working)
        git("config", "user.email", "test@example.invalid", cwd=working)
        git("add", "--", "README.md", cwd=working)
        git("commit", "-m", "Initial test library", cwd=working)
        git("remote", "add", "origin", str(remote), cwd=working)
        git("push", "-u", "origin", "main", cwd=working)

        settings = Settings(
            **{
                **self.settings.__dict__,
                "library_repo": working,
                "data_dir": root / "data",
            }
        )
        message, commit_sha = LibraryGitSync(settings, FakeWritingImporter()).import_and_push(
            ImportRequest("C2970074", "skip", True)
        )
        self.assertIn("đã đồng bộ GitHub", message)
        self.assertEqual(len(commit_sha), 40)
        self.assertEqual(git("status", "--porcelain", cwd=working), "")
        self.assertEqual(git("rev-parse", "origin/main", cwd=working), commit_sha)


if __name__ == "__main__":
    unittest.main()
