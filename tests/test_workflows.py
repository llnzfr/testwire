"""Tests for reading workflow YAML and picking pytest commands out of run scripts."""

import tempfile
import unittest
from pathlib import Path

from testwire.workflows import (
    find_workflow_files,
    parse_pytest_call,
    parse_run_steps,
    pytest_calls,
    split_commands,
)
from util import write

WORKFLOW = """\
name: CI
on: [push]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - name: Install
        run: |
          python -m pip install -e .
          pip install pytest
      - name: Unit tests
        run: pytest -q tests/unit  # fast
      - name: Integration
        run: pytest tests/integration
        working-directory: backend
"""


class ParseRunStepsTests(unittest.TestCase):
    def test_block_inline_and_working_directory(self) -> None:
        steps = parse_run_steps(WORKFLOW)
        scripts = [step.script for step in steps]
        self.assertEqual(
            scripts,
            [
                "python -m pip install -e .\npip install pytest",
                "pytest -q tests/unit",
                "pytest tests/integration",
            ],
        )
        self.assertEqual([step.working_directory for step in steps], [None, None, "backend"])
        self.assertEqual([step.line for step in steps], [9, 13, 15])

    def test_working_directory_before_run(self) -> None:
        text = (
            "jobs:\n"
            "  test:\n"
            "    steps:\n"
            "      - name: Tests\n"
            "        working-directory: ./backend\n"
            "        run: pytest\n"
        )
        steps = parse_run_steps(text)
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].working_directory, "./backend")
        self.assertEqual(steps[0].script, "pytest")

    def test_folded_scalar_and_quoted_inline(self) -> None:
        text = (
            "steps:\n"
            "  - run: >-\n"
            "      pytest -q\n"
            "      tests/unit\n"
            "  - run: \"pytest tests/api\"\n"
            "  - run: 'pytest tests/cli'\n"
        )
        steps = parse_run_steps(text)
        self.assertEqual([step.script for step in steps], ["pytest -q tests/unit", "pytest tests/api", "pytest tests/cli"])

    def test_working_directory_does_not_leak_to_next_step(self) -> None:
        text = (
            "steps:\n"
            "  - run: pytest tests/one\n"
            "    working-directory: one\n"
            "  - run: pytest tests/two\n"
        )
        steps = parse_run_steps(text)
        self.assertEqual([step.working_directory for step in steps], ["one", None])

    def test_block_scalar_keeps_blank_lines_and_stops_at_key(self) -> None:
        text = (
            "steps:\n"
            "  - name: Long\n"
            "    run: |\n"
            "      set -e\n"
            "\n"
            "      pytest -q\n"
            "    env:\n"
            "      CI: true\n"
        )
        steps = parse_run_steps(text)
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].script, "set -e\n\npytest -q")


class FindWorkflowFilesTests(unittest.TestCase):
    def test_workflows_and_composite_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, ".github/workflows/ci.yml", "on: push\n")
            write(root, ".github/workflows/nightly.yaml", "on: schedule\n")
            write(root, ".github/workflows/notes.txt", "ignore me\n")
            write(root, ".github/actions/setup/action.yml", "runs:\n  using: composite\n")
            write(root, ".github/actions/setup/README.md", "ignore me\n")
            rels = [path.relative_to(root).as_posix() for path in find_workflow_files(root)]
        self.assertEqual(
            rels,
            [
                ".github/actions/setup/action.yml",
                ".github/workflows/ci.yml",
                ".github/workflows/nightly.yaml",
            ],
        )

    def test_no_github_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(find_workflow_files(Path(tmp)), [])


class ShellSplittingTests(unittest.TestCase):
    def test_split_on_and_or_semicolon_keeping_quotes(self) -> None:
        commands = split_commands(
            "echo 'a && b' && pytest -q || true; python -m pytest tests/unit\n"
            "# a comment line\n"
            "pytest tests/cli  # trailing comment\n"
        )
        self.assertEqual(
            commands,
            [
                "echo 'a && b'",
                "pytest -q",
                "true",
                "python -m pytest tests/unit",
                "pytest tests/cli",
            ],
        )

    def test_backslash_line_continuation(self) -> None:
        commands = split_commands("pytest \\\n  tests/unit \\\n  -q\n")
        self.assertEqual(commands, ["pytest    tests/unit    -q"])

    def test_pipeline_parts_are_separate_commands(self) -> None:
        commands = split_commands("pytest -q tests/unit | tee pytest.log")
        self.assertEqual(commands, ["pytest -q tests/unit", "tee pytest.log"])


class ParsePytestCallTests(unittest.TestCase):
    def call(self, command: str):
        return parse_pytest_call(command, None, 1)

    def test_variants(self) -> None:
        cases = {
            "pytest": (),
            "pytest -q tests/unit": ("tests/unit",),
            "py.test tests": ("tests",),
            "python -m pytest tests": ("tests",),
            "python3.12 -m pytest -q": (),
            "/usr/bin/python3 -m pytest tests/api": ("tests/api",),
            "python -u -m pytest tests": ("tests",),
            "uv run pytest tests": ("tests",),
            "uv run --python 3.12 --with pytest pytest tests/unit": ("tests/unit",),
            "uv run --quiet pytest tests": ("tests",),
            "poetry run pytest tests": ("tests",),
            "pdm run pytest tests": ("tests",),
            "hatch run pytest tests": ("tests",),
            "CI=1 PYTHONWARNINGS=error pytest tests": ("tests",),
            "env CI=1 pytest tests": ("tests",),
            "coverage run -m pytest tests": ("tests",),
            "python -m coverage run -m pytest tests": ("tests",),
            "python -m coverage run --branch -m pytest tests": ("tests",),
        }
        for command, expected in cases.items():
            with self.subTest(command=command):
                call = self.call(command)
                self.assertIsNotNone(call, command)
                assert call is not None
                self.assertEqual(call.args, expected)

    def test_not_pytest(self) -> None:
        for command in (
            "pip install pytest",
            "pytest --version",
            "pytest -V",
            "pytest --help",
            "pytest --collect-only tests",
            "pytest --co -q",
            "echo pytest",
            "pre-commit run pytest --all-files",
            "python script.py pytest",
            "ruff check tests",
            "coverage report",
        ):
            with self.subTest(command=command):
                self.assertIsNone(self.call(command))

    def test_option_values_are_not_positionals(self) -> None:
        call = self.call(
            "pytest -k 'not slow' -m slow --cov src --cov-report term "
            "--maxfail 1 -n auto -o addopts= -r a -W ignore tests/unit tests/test_a.py::test_x"
        )
        self.assertIsNotNone(call)
        assert call is not None
        self.assertEqual(call.args, ("tests/unit", "tests/test_a.py::test_x"))

    def test_attached_option_values_and_double_dash(self) -> None:
        call = self.call("pytest -q --maxfail=2 --cov=src -knot_slow -- tests/unit")
        self.assertIsNotNone(call)
        assert call is not None
        self.assertEqual(call.args, ("tests/unit",))

    def test_parenthesised_command(self) -> None:
        call = self.call("pytest tests/unit)")
        self.assertIsNotNone(call)
        assert call is not None
        self.assertEqual(call.args, ("tests/unit",))

    def test_calls_keep_working_directory_and_line(self) -> None:
        steps = parse_run_steps(WORKFLOW)
        calls = pytest_calls(steps)
        self.assertEqual(
            [(call.args, call.working_directory) for call in calls],
            [
                (("tests/unit",), None),
                (("tests/integration",), "backend"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
