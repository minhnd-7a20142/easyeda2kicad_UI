from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from hardware_git_manager.core import (
    CommandError,
    DubiousOwnershipError,
    GitHubProjectManager,
    discover_ignore_entries,
    get_ignore_states,
    merge_gitignore,
    scan_project,
    update_managed_gitignore,
)
from hardware_git_manager.security import (
    redact_text,
    scan_project_safety,
    validate_github_repository,
    validate_repository_name,
)


class CoreTests(unittest.TestCase):
    def test_dubious_ownership_requires_explicit_trust(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / ".git").mkdir()
            manager = GitHubProjectManager(root)
            ownership_error = CommandError(
                ["git", "status"],
                128,
                "fatal: detected dubious ownership in repository",
            )
            with patch(
                "hardware_git_manager.core.run_command",
                side_effect=[ownership_error],
            ) as mocked:
                with self.assertRaises(DubiousOwnershipError):
                    manager.git("status")

            self.assertEqual(mocked.call_count, 1)

    def test_explicit_trust_adds_only_selected_safe_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manager = GitHubProjectManager(root)
            with patch("hardware_git_manager.core.run_command", side_effect=["", ""]) as mocked:
                manager.trust_selected_repository()
            add_command = mocked.call_args_list[1].args[0]
            self.assertEqual(add_command[:5], ["git", "config", "--global", "--add", "safe.directory"])
            self.assertEqual(add_command[-1], str(root.resolve()))

    def test_dubious_ownership_is_fixed_for_non_raising_status_commands(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / ".git").mkdir()
            manager = GitHubProjectManager(root)
            with patch(
                "hardware_git_manager.core.run_command",
                return_value="fatal: detected dubious ownership",
            ):
                with self.assertRaises(DubiousOwnershipError):
                    manager.git("status", "--short", check=False)

    def test_scan_finds_external_reference_and_skips_history(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "board"
            root.mkdir()
            external = Path(temp) / "Shared.PcbLib"
            external.write_bytes(b"pcb")
            (root / "Board.SchDoc").write_bytes(b"sch")
            (root / "Board.PrjPcb").write_text(
                "[Document1]\nDocumentPath=Board.SchDoc\n"
                "[Document2]\nDocumentPath=..\\Shared.PcbLib\n",
                encoding="utf-8",
            )
            history = root / "History"
            history.mkdir()
            (history / "large.zip").write_bytes(b"x" * 1024)

            report = scan_project(root)

            self.assertEqual(len(report.project_files), 1)
            self.assertEqual(len(report.external_references), 1)
            self.assertEqual(report.external_references[0].resolved_path, external)
            self.assertEqual(report.file_count, 2)

    def test_gitignore_merge_is_idempotent(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / ".gitignore").write_text("custom.tmp\n", encoding="utf-8")
            merge_gitignore(root)
            first = (root / ".gitignore").read_text(encoding="utf-8")
            merge_gitignore(root)
            second = (root / ".gitignore").read_text(encoding="utf-8")
            self.assertEqual(first, second)
            self.assertIn("History/", second)
            self.assertIn("custom.tmp", second)

    def test_create_repository_uses_selected_public_visibility(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / ".git").mkdir()
            manager = GitHubProjectManager(root)
            with (
                patch.object(manager, "auth_status", return_value="ok"),
                patch.object(manager, "commit", return_value="committed"),
                patch.object(manager, "git", side_effect=["", ""]),
                patch.object(manager, "gh", return_value="created") as gh_mock,
            ):
                result = manager.create_repository("board", "initial", "public")

            self.assertIn("created", result)
            self.assertIn("--public", gh_mock.call_args.args)

    def test_managed_gitignore_can_toggle_and_preserves_manual_rules(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "Board.PrjPcb").write_text("[Design]\n", encoding="utf-8")
            (root / "notes.log").write_text("log", encoding="utf-8")
            (root / "History").mkdir()
            (root / ".gitignore").write_text("*.log\nmanual.cache\n", encoding="utf-8")
            entries = discover_ignore_entries(root)

            selected = {"History"}
            update_managed_gitignore(root, entries, selected)
            text = (root / ".gitignore").read_text(encoding="utf-8")
            states = get_ignore_states(root, entries)

            self.assertIn("manual.cache", text)
            self.assertIn("/History/", text)
            self.assertTrue(states["History"])
            self.assertFalse(states["notes.log"])

    def test_public_safety_scan_blocks_secret_and_personal_path(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            secret_assignment = "api_" + "key=" + "live-" + "secret-value-123"
            personal_path = "C:" + "\\Users\\someone\\project"
            (root / "settings.txt").write_text(
                f"{secret_assignment}\npath={personal_path}\n",
                encoding="utf-8",
            )
            report = scan_project_safety(root, public=True)
            categories = {item.category for item in report.blockers}
            self.assertIn("secret", categories)
            self.assertIn("personal-path", categories)

    def test_private_safety_scan_blocks_credentials_file(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "credentials.json").write_text("{}", encoding="utf-8")
            report = scan_project_safety(root, public=False)
            self.assertFalse(report.safe_to_commit)
            self.assertEqual(report.blockers[0].category, "sensitive-file")

    def test_placeholders_are_not_treated_as_real_secrets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / ".env.example").write_text("API_KEY=your_api_key_here\n", encoding="utf-8")
            report = scan_project_safety(root, public=False)
            self.assertTrue(report.safe_to_commit)

    def test_public_first_commit_blocks_personal_git_email(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(["git", "init", "-q"], cwd=root, check=True)
            personal_email = "developer" + "@" + "example.com"
            subprocess.run(["git", "config", "user.email", personal_email], cwd=root, check=True)
            (root / "README.md").write_text("Hardware project\n", encoding="utf-8")
            report = scan_project_safety(root, public=True)
            self.assertIn("commit-email", {item.category for item in report.blockers})

    def test_repository_inputs_reject_option_injection(self):
        self.assertEqual(validate_repository_name("board-r1"), "board-r1")
        self.assertEqual(validate_github_repository("owner/board-r1"), "owner/board-r1")
        with self.assertRaises(ValueError):
            validate_repository_name("--public")
        with self.assertRaises(ValueError):
            validate_github_repository("--config=bad")

    def test_redaction_masks_credentials_in_remote_url_and_output(self):
        credential = "user:" + "secret"
        token = "ghp_" + "abcdefghijklmnopqrstuvwxyz"
        value = redact_text("https://" + credential + "@github.com/o/r.git " + token)
        self.assertNotIn("user:secret", value)
        self.assertNotIn(token, value)


if __name__ == "__main__":
    unittest.main()
