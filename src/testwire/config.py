"""Read the pytest configuration that decides test file names and test paths."""

from __future__ import annotations

import configparser
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PYTHON_FILES = ("test_*.py", "*_test.py")
PYTEST_CONFIG_ORDER = (
    "pytest.toml",
    ".pytest.toml",
    "pytest.ini",
    ".pytest.ini",
    "pyproject.toml",
    "tox.ini",
    "setup.cfg",
)
TOML_NAMES = ("pytest.toml", ".pytest.toml")
INI_NAMES = ("pytest.ini", ".pytest.ini")


@dataclass(frozen=True)
class PytestOptions:
    """The options testwire needs from the file pytest would read."""

    source: str | None = None
    python_files: tuple[str, ...] = ()
    testpaths: tuple[str, ...] = ()

    @property
    def file_patterns(self) -> tuple[str, ...]:
        return self.python_files or DEFAULT_PYTHON_FILES


def _read_toml(path: Path) -> dict:
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        return {}


def _read_ini(path: Path, section: str) -> dict[str, str] | None:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str  # type: ignore[assignment]
    try:
        parser.read(path, encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError, configparser.Error):
        return None
    if not parser.has_section(section):
        return None
    return dict(parser.items(section))


def _as_list(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return tuple(part for part in value.split() if part)
    if isinstance(value, (list, tuple)):
        return tuple(str(part) for part in value if str(part).strip())
    return ()


def _pick(options: dict, source: str) -> PytestOptions:
    return PytestOptions(
        source=source,
        python_files=_as_list(options.get("python_files", ())),
        testpaths=_as_list(options.get("testpaths", ())),
    )


def find_pytest_config(root: Path) -> PytestOptions:
    """Return options from the config file pytest itself picks, in pytest's order.

    pytest.toml, .pytest.toml, pytest.ini and .pytest.ini win by existing, even
    when empty. pyproject.toml counts with [tool.pytest] or
    [tool.pytest.ini_options], tox.ini with [pytest] and setup.cfg with
    [tool:pytest]. A pyproject.toml alone is still the config file (with no
    options) when nothing else matched.
    """
    fallback: PytestOptions | None = None
    for name in PYTEST_CONFIG_ORDER:
        path = root / name
        if not path.is_file():
            continue
        if name in TOML_NAMES:
            table = _read_toml(path).get("pytest")
            return _pick(table if isinstance(table, dict) else {}, name)
        if name in INI_NAMES:
            table = _read_ini(path, "pytest")
            return _pick(table if table is not None else {}, name)
        if name == "pyproject.toml":
            data = _read_toml(path)
            tool = data.get("tool")
            table = tool.get("pytest") if isinstance(tool, dict) else None
            if isinstance(table, dict):
                ini = table.get("ini_options")
                if isinstance(ini, dict):
                    return _pick(ini, name)
                return _pick(table, name)
            fallback = PytestOptions(source=name)
            continue
        if name == "tox.ini":
            table = _read_ini(path, "pytest")
            if table is not None:
                return _pick(table, name)
        if name == "setup.cfg":
            table = _read_ini(path, "tool:pytest")
            if table is not None:
                return _pick(table, name)
    return fallback or PytestOptions()


def read_tool_ignore(root: Path) -> tuple[str, ...]:
    """Patterns from [tool.testwire] ignore in pyproject.toml."""
    data = _read_toml(root / "pyproject.toml")
    tool = data.get("tool")
    if not isinstance(tool, dict):
        return ()
    section = tool.get("testwire")
    if not isinstance(section, dict):
        return ()
    return _as_list(section.get("ignore", ()))
