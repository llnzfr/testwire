"""Tests for pytest configuration discovery (same order pytest uses)."""

import tempfile
import unittest
from pathlib import Path

from testwire.config import (
    DEFAULT_PYTHON_FILES,
    find_pytest_config,
    read_tool_ignore,
)
from util import write


class FindPytestConfigTests(unittest.TestCase):
    def test_no_config_uses_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            options = find_pytest_config(Path(tmp))
        self.assertIsNone(options.source)
        self.assertEqual(options.file_patterns, DEFAULT_PYTHON_FILES)

    def test_pyproject_ini_options(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(
                root,
                "pyproject.toml",
                "[tool.pytest.ini_options]\n"
                'testpaths = ["tests", "integration"]\n'
                'python_files = ["check_*.py"]\n',
            )
            options = find_pytest_config(root)
        self.assertEqual(options.source, "pyproject.toml")
        self.assertEqual(options.testpaths, ("tests", "integration"))
        self.assertEqual(options.file_patterns, ("check_*.py",))

    def test_pytest_ini_wins_even_when_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pytest.ini", "")
            write(root, "pyproject.toml", '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n')
            options = find_pytest_config(root)
        self.assertEqual(options.source, "pytest.ini")
        self.assertEqual(options.testpaths, ())

    def test_pytest_toml_native_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(
                root,
                "pytest.toml",
                "[pytest]\n"
                'testpaths = ["tests/unit"]\n'
                'python_files = ["*_spec.py", "test_*.py"]\n',
            )
            write(root, "pytest.ini", "[pytest]\ntestpaths = tests\n")
            options = find_pytest_config(root)
        self.assertEqual(options.source, "pytest.toml")
        self.assertEqual(options.testpaths, ("tests/unit",))
        self.assertEqual(options.python_files, ("*_spec.py", "test_*.py"))

    def test_dot_pytest_toml_and_dot_pytest_ini(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, ".pytest.toml", "[pytest]\ntestpaths = ['tests/toml']\n")
            write(root, "pytest.ini", "[pytest]\ntestpaths = tests/ini\n")
            options = find_pytest_config(root)
        self.assertEqual(options.source, ".pytest.toml")
        self.assertEqual(options.testpaths, ("tests/toml",))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, ".pytest.ini", "[pytest]\n        testpaths =\n            tests/one\n            tests/two\n")
            write(root, "pyproject.toml", '[tool.pytest.ini_options]\ntestpaths = ["tests"]\n')
            options = find_pytest_config(root)
        self.assertEqual(options.source, ".pytest.ini")
        self.assertEqual(options.testpaths, ("tests/one", "tests/two"))

    def test_tox_ini_before_setup_cfg_and_pyproject_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tox.ini", "[tox]\nenvlist = py312\n[pytest]\naddopts = -q\n")
            write(root, "setup.cfg", "[tool:pytest]\ntestpaths = tests\n")
            write(root, "pyproject.toml", "[project]\nname = 'x'\n")
            options = find_pytest_config(root)
        self.assertEqual(options.source, "tox.ini")
        self.assertEqual(options.testpaths, ())

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "setup.cfg", "[tool:pytest]\ntestpaths =\n    tests/unit\n")
            write(root, "pyproject.toml", "[project]\nname = 'x'\n")
            options = find_pytest_config(root)
        self.assertEqual(options.source, "setup.cfg")
        self.assertEqual(options.testpaths, ("tests/unit",))

    def test_pyproject_without_pytest_table_is_a_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", "[project]\nname = 'x'\n")
            options = find_pytest_config(root)
        self.assertEqual(options.source, "pyproject.toml")
        self.assertEqual(options.testpaths, ())
        self.assertEqual(options.file_patterns, DEFAULT_PYTHON_FILES)

    def test_tox_ini_without_pytest_section_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "tox.ini", "[tox]\nenvlist = py312\n")
            write(root, "setup.cfg", "[tool:pytest]\ntestpaths = tests\n")
            options = find_pytest_config(root)
        self.assertEqual(options.source, "setup.cfg")


class ToolIgnoreTests(unittest.TestCase):
    def test_reads_list_from_pyproject(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write(root, "pyproject.toml", '[tool.testwire]\nignore = ["tests/manual/*"]\n')
            self.assertEqual(read_tool_ignore(root), ("tests/manual/*",))

    def test_missing_section_or_bad_toml(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(read_tool_ignore(root), ())
            write(root, "pyproject.toml", "[tool.testwire\nignore = [")
            self.assertEqual(read_tool_ignore(root), ())


if __name__ == "__main__":
    unittest.main()
