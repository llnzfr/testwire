"""Tests for test file discovery and workflow coverage."""

import tempfile
import unittest
from pathlib import Path

from testwire.core import analyze, match_pattern
from util import write


class AnalyzeTests(unittest.TestCase):
    def test_file_directory_and_node_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/test_a.py")
            write(root, "tests/unit/test_b.py")
            write(root, "tests/integration/test_c.py")
            write(root, "tests/other/test_d.py")
            write(
                root,
                ".github/workflows/ci.yml",
                "jobs:\n"
                "  test:\n"
                "    steps:\n"
                "      - run: pytest tests/test_a.py tests/unit tests/unit/test_b.py::test_x\n",
            )
            report = analyze(root)
        self.assertEqual(report.test_files, ("tests/integration/test_c.py", "tests/other/test_d.py", "tests/test_a.py", "tests/unit/test_b.py"))
        self.assertEqual(report.orphans, ("tests/integration/test_c.py", "tests/other/test_d.py"))
        self.assertTrue(report.complete)
        self.assertEqual(report.invocations[0].positionals, ("tests/test_a.py", "tests/unit", "tests/unit/test_b.py::test_x"))
        self.assertEqual(report.invocations[0].selections, ("tests/test_a.py", "tests/unit", "tests/unit/test_b.py"))

    def test_bare_pytest_runs_everything(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/test_a.py")
            write(root, "pkg/tests/test_b.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest -q\n")
            report = analyze(root)
        self.assertEqual(report.orphans, ())

    def test_testpaths_used_when_no_positionals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", '[tool.pytest.ini_options]\ntestpaths = ["tests/unit"]\n')
            write(root, "tests/unit/test_b.py")
            write(root, "tests/other/test_d.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest -q --maxfail=1\n")
            report = analyze(root)
        self.assertEqual(report.invocations[0].selections, ("tests/unit",))
        self.assertEqual(report.orphans, ("tests/other/test_d.py",))

    def test_positionals_override_testpaths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pytest.ini", "[pytest]\ntestpaths = tests/unit\n")
            write(root, "tests/unit/test_b.py")
            write(root, "tests/cli/test_c.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest tests/cli\n")
            report = analyze(root)
        self.assertEqual(report.orphans, ("tests/unit/test_b.py",))

    def test_working_directory_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "backend/tests/unit/test_x.py")
            write(root, "backend/tests/integration/test_y.py")
            write(root, "tests/test_root.py")
            write(
                root,
                ".github/workflows/ci.yml",
                "jobs:\n"
                "  t:\n"
                "    steps:\n"
                "      - name: Tests\n"
                "        run: pytest tests/unit\n"
                "        working-directory: backend\n",
            )
            report = analyze(root)
        self.assertEqual(report.invocations[0].selections, ("backend/tests/unit",))
        self.assertEqual(report.orphans, ("backend/tests/integration/test_y.py", "tests/test_root.py"))

    def test_bare_pytest_in_working_directory_selects_that_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "backend/tests/test_x.py")
            write(root, "tests/test_root.py")
            write(
                root,
                ".github/workflows/ci.yml",
                "jobs:\n  t:\n    steps:\n      - run: pytest\n        working-directory: backend\n",
            )
            report = analyze(root)
        self.assertEqual(report.orphans, ("tests/test_root.py",))

    def test_glob_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/test_a.py")
            write(root, "tests/unit/test_b.py")
            write(root, "tests/cli/test_c.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest 'tests/*/test_*.py'\n")
            report = analyze(root)
        self.assertEqual(report.orphans, ("tests/test_a.py",))

    def test_unresolved_shell_variable_makes_report_incomplete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/test_a.py")
            write(
                root,
                ".github/workflows/ci.yml",
                "jobs:\n"
                "  t:\n"
                "    strategy:\n"
                "      matrix:\n"
                "        suite: [unit, cli]\n"
                "    steps:\n"
                "      - run: pytest tests/${{ matrix.suite }}\n",
            )
            report = analyze(root)
        self.assertFalse(report.complete)
        self.assertEqual(report.orphans, ())
        self.assertIn("shell variable", report.unresolved[0].unresolved or "")
        self.assertEqual(report.unresolved[0].workflow, ".github/workflows/ci.yml")

    def test_missing_positional_path_is_unresolved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/test_a.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest tests/nope\n")
            report = analyze(root)
        self.assertFalse(report.complete)
        self.assertIn("path not found", report.unresolved[0].unresolved or "")

    def test_missing_testpaths_entry_is_unresolved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", '[tool.pytest.ini_options]\ntestpaths = ["missing"]\n')
            write(root, "tests/test_a.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest\n")
            report = analyze(root)
        self.assertFalse(report.complete)
        self.assertIn("testpaths entry not found", report.unresolved[0].unresolved or "")

    def test_composite_action_counts_as_a_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/unit/test_a.py")
            write(root, "tests/e2e/test_b.py")
            write(
                root,
                ".github/actions/unit/action.yml",
                "name: Unit\nruns:\n  using: composite\n  steps:\n    - run: pytest tests/unit\n      shell: bash\n",
            )
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - uses: ./.github/actions/unit\n")
            report = analyze(root)
        self.assertEqual(report.orphans, ("tests/e2e/test_b.py",))

    def test_ignore_patterns_from_cli_and_pyproject(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", '[tool.testwire]\nignore = ["tests/legacy/*"]\n')
            write(root, "tests/unit/test_a.py")
            write(root, "tests/legacy/test_old.py")
            write(root, "tests/manual/test_slow.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest tests/unit\n")
            report = analyze(root, ignore=["tests/manual/*"])
        self.assertEqual(report.ignored, ("tests/legacy/test_old.py", "tests/manual/test_slow.py"))
        self.assertEqual(report.test_files, ("tests/unit/test_a.py",))
        self.assertEqual(report.orphans, ())

    def test_custom_python_files_from_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pytest.ini", "[pytest]\npython_files = *_spec.py check_*.py\n")
            write(root, "tests/foo_spec.py")
            write(root, "tests/check_bar.py")
            write(root, "tests/test_ignored.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest tests/foo_spec.py\n")
            report = analyze(root)
        self.assertEqual(report.file_patterns, ("*_spec.py", "check_*.py"))
        self.assertEqual(report.test_files, ("tests/check_bar.py", "tests/foo_spec.py"))
        self.assertEqual(report.orphans, ("tests/check_bar.py",))

    def test_skipped_directories_and_no_workflows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/test_a.py")
            write(root, ".venv/tests/test_hidden.py")
            write(root, "node_modules/tests/test_b.py")
            write(root, "build/tests/test_c.py")
            report = analyze(root)
        self.assertEqual(report.test_files, ("tests/test_a.py",))
        self.assertEqual(report.workflows, ())
        self.assertEqual(report.orphans, ())

    def test_report_dict_is_json_friendly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/test_a.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest\n")
            report = analyze(root)
        data = report.to_dict()
        self.assertEqual(data["orphans"], [])
        self.assertTrue(data["complete"])
        self.assertEqual(data["invocations"][0]["selections"], [""])


class MatchPatternTests(unittest.TestCase):
    def test_pattern_forms(self) -> None:
        self.assertTrue(match_pattern("tests/manual/test_a.py", "tests/manual/*"))
        self.assertFalse(match_pattern("tests/unit/test_a.py", "tests/manual/*"))
        self.assertTrue(match_pattern("tests/unit/test_a.py", "test_a.py"))
        self.assertTrue(match_pattern("tests/unit/conftest.py", "tests/unit/"))
        self.assertFalse(match_pattern("tests/unitx/test_a.py", "tests/unit/"))
        self.assertFalse(match_pattern("tests/test_a.py", ""))


if __name__ == "__main__":
    unittest.main()
