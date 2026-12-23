"""Tests for the command line interface and the output formats."""

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from testwire.cli import main
from util import write


def run_cli(*args: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(list(args))
    return code, out.getvalue()


class CliTests(unittest.TestCase):
    def make_repo(self, root: Path, with_workflow: bool = True) -> None:
        write(root, "tests/unit/test_a.py")
        write(root, "tests/manual/test_b.py")
        if with_workflow:
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest tests/unit\n")
        else:
            write(root, ".gitignore", "*.pyc\n")

    def test_text_output_and_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repo(root)
            code, output = run_cli(str(root))
            self.assertEqual(code, 1)
            self.assertIn("testwire: 2 test files, 1 workflow, 1 pytest run", output)
            self.assertIn("Orphan test files (1): no workflow runs them", output)
            self.assertIn("  tests/manual/test_b.py", output)
            self.assertTrue(output.rstrip().endswith("1 orphan test file"))
            code, output = run_cli(str(root), "--fail-on", "none")
            self.assertEqual(code, 0)

    def test_clean_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/test_a.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: python -m pytest -q\n")
            code, output = run_cli(str(root))
        self.assertEqual(code, 0)
        self.assertIn("All 1 test files are run by a workflow.", output)
        self.assertTrue(output.rstrip().endswith("0 orphan test files"))

    def test_ignore_option(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repo(root)
            code, output = run_cli(str(root), "--ignore", "tests/manual/*")
        self.assertEqual(code, 0)
        self.assertIn("Ignored by patterns (1):", output)
        self.assertIn("tests/manual/test_b.py", output)

    def test_json_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repo(root)
            code, output = run_cli(str(root), "--format", "json")
        self.assertEqual(code, 1)
        data = json.loads(output)
        self.assertEqual(data["orphans"], ["tests/manual/test_b.py"])
        self.assertTrue(data["complete"])
        self.assertEqual(data["invocations"][0]["selections"], ["tests/unit"])
        self.assertEqual(data["workflows"], [".github/workflows/ci.yml"])

    def test_github_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repo(root)
            code, output = run_cli(str(root), "--format", "github")
        self.assertEqual(code, 1)
        self.assertIn(
            "::warning file=tests/manual/test_b.py::this test file is not run by any GitHub workflow (testwire)",
            output,
        )
        self.assertIn("testwire: 1 orphan test file of 2 checked", output)

    def test_unresolved_summary_and_no_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tests/test_a.py")
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest ${{ matrix.suite }}\n",)
            code, output = run_cli(str(root), "--format", "github")
            self.assertEqual(code, 0)
            self.assertIn("::notice file=.github/workflows/ci.yml,line=4::", output)
            code, output = run_cli(str(root))
            self.assertEqual(code, 0)
            self.assertIn("Unresolved pytest commands (1)", output)
            self.assertNotIn("Orphan test files", output)

    def test_no_workflows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_repo(root, with_workflow=False)
            code, output = run_cli(str(root))
        self.assertEqual(code, 0)
        self.assertIn("No workflow files were found under .github/workflows", output)

    def test_no_test_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, ".github/workflows/ci.yml", "jobs:\n  t:\n    steps:\n      - run: pytest\n")
            code, output = run_cli(str(root))
        self.assertEqual(code, 0)
        self.assertIn("No test files match: test_*.py, *_test.py", output)

    def test_bad_path_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "nope")
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                with self.assertRaises(SystemExit) as ctx:
                    main([missing])
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("is not a directory", err.getvalue())

    def test_version(self) -> None:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as ctx:
                main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("testwire 0.1.0", out.getvalue())


if __name__ == "__main__":
    unittest.main()
