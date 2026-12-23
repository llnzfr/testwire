"""Decide which test files the workflows select, and which ones nothing runs."""

from __future__ import annotations

import fnmatch
import os
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

from .config import PytestOptions, find_pytest_config, read_tool_ignore
from .workflows import PytestCall, find_workflow_files, parse_run_steps, pytest_calls

SKIP_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "env",
    ".tox",
    ".nox",
    "node_modules",
    "__pycache__",
    "build",
    "dist",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "site-packages",
    ".eggs",
    "htmlcov",
}

_DRIVE = re.compile(r"^[A-Za-z]:")
_GLOB_CHARS = "*?["


@dataclass(frozen=True)
class Invocation:
    """One pytest command from a workflow, with the repo paths it selects."""

    workflow: str
    command: str
    line: int
    working_directory: str | None
    positionals: tuple[str, ...]
    selections: tuple[str, ...]
    unresolved: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "workflow": self.workflow,
            "line": self.line,
            "command": self.command,
            "working_directory": self.working_directory,
            "positionals": list(self.positionals),
            "selections": list(self.selections),
            "unresolved": self.unresolved,
        }


@dataclass
class Report:
    root: str
    config_source: str | None
    file_patterns: tuple[str, ...]
    testpaths: tuple[str, ...]
    workflows: tuple[str, ...]
    invocations: tuple[Invocation, ...]
    test_files: tuple[str, ...]
    ignored: tuple[str, ...]
    orphans: tuple[str, ...]
    ignored_patterns: tuple[str, ...] = ()

    @property
    def unresolved(self) -> tuple[Invocation, ...]:
        return tuple(call for call in self.invocations if call.unresolved)

    @property
    def complete(self) -> bool:
        return not self.unresolved

    @property
    def clean(self) -> bool:
        return not self.orphans

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "config_file": self.config_source,
            "file_patterns": list(self.file_patterns),
            "testpaths": list(self.testpaths),
            "workflows": list(self.workflows),
            "invocations": [call.to_dict() for call in self.invocations],
            "test_files": list(self.test_files),
            "ignored": list(self.ignored),
            "ignored_patterns": list(self.ignored_patterns),
            "unresolved": [call.to_dict() for call in self.unresolved],
            "complete": self.complete,
            "orphans": list(self.orphans),
        }


def match_pattern(rel: str, pattern: str) -> bool:
    """Glob match for ignore patterns; a pattern without a slash matches file names too."""
    pattern = pattern.replace("\\", "/").strip()
    if not pattern:
        return False
    if pattern.endswith("/"):
        return rel.startswith(pattern)
    if "/" in pattern:
        return fnmatch.fnmatchcase(rel, pattern)
    return fnmatch.fnmatchcase(rel.rsplit("/", 1)[-1], pattern) or fnmatch.fnmatchcase(rel, pattern)


def collect_test_files(
    root: Path, patterns: Sequence[str], ignores: Sequence[str]
) -> tuple[list[str], list[str]]:
    files: list[str] = []
    ignored: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            name for name in dirnames if name not in SKIP_DIRS and not name.startswith(".")
        )
        for name in sorted(filenames):
            if not any(fnmatch.fnmatchcase(name, pattern) for pattern in patterns):
                continue
            rel = Path(dirpath, name).relative_to(root).as_posix()
            if any(match_pattern(rel, pattern) for pattern in ignores):
                ignored.append(rel)
            else:
                files.append(rel)
    return sorted(files), sorted(ignored)


def _normalize(base: str, target: str) -> str | None:
    """Join base and target as repo-relative POSIX paths; None when it leaves the repo."""
    target = target.replace("\\", "/")
    if target.startswith("/") or _DRIVE.match(target):
        return None
    joined = posixpath.normpath(posixpath.join(base, target) if base else target)
    if joined == ".":
        return ""
    if joined == ".." or joined.startswith("../"):
        return None
    return joined


def _selects(selection: str, rel: str) -> bool:
    if selection == "":
        return True
    if any(ch in selection for ch in _GLOB_CHARS):
        return fnmatch.fnmatchcase(rel, selection)
    return rel == selection or rel.startswith(selection + "/")


def _resolve_call(root: Path, workflow: str, call: PytestCall, options: PytestOptions) -> Invocation:
    def unresolved(reason: str) -> Invocation:
        return Invocation(
            workflow=workflow,
            command=call.command,
            line=call.line,
            working_directory=call.working_directory,
            positionals=call.args,
            selections=(),
            unresolved=reason,
        )

    base = ""
    if call.working_directory:
        wd = call.working_directory.strip()
        if "$" in wd or "{{" in wd or wd.startswith("/") or _DRIVE.match(wd):
            return unresolved(f"working-directory cannot be resolved: {wd}")
        normalized_wd = _normalize("", wd)
        if normalized_wd is None:
            return unresolved(f"working-directory leaves the repository: {wd}")
        base = normalized_wd

    selections: list[str] = []
    if call.args:
        base_abs = root / base if base else root
        for raw in call.args:
            positional = raw.split("::", 1)[0]
            if not positional:
                positional = "."
            if "$" in positional or "{{" in positional or positional.startswith("~"):
                return unresolved(f"path uses a shell variable: {raw}")
            if any(ch in positional for ch in _GLOB_CHARS):
                pattern = posixpath.normpath(posixpath.join(base, positional) if base else positional)
                if pattern == ".." or pattern.startswith("../") or pattern.startswith("/"):
                    return unresolved(f"path leaves the repository: {raw}")
                selections.append(pattern)
                continue
            selection = _normalize(base, positional)
            if selection is None:
                return unresolved(f"path leaves the repository: {raw}")
            if not (base_abs / positional).exists():
                return unresolved(f"path not found: {raw}")
            selections.append(selection)
    elif options.testpaths:
        for testpath in options.testpaths:
            if "$" in testpath or "{{" in testpath:
                return unresolved(f"testpaths entry uses a variable: {testpath}")
            selection = _normalize("", testpath)
            if selection is None or not (root / testpath).exists():
                return unresolved(f"testpaths entry not found: {testpath}")
            selections.append(selection)
    else:
        selections.append(base)

    return Invocation(
        workflow=workflow,
        command=call.command,
        line=call.line,
        working_directory=call.working_directory,
        positionals=call.args,
        selections=tuple(selections),
    )


def analyze(root: Path, ignore: Sequence[str] = ()) -> Report:
    """Compare the pytest test files under root with the pytest commands in its workflows."""
    root = root.resolve()
    options = find_pytest_config(root)
    patterns = options.file_patterns
    ignore_patterns = tuple(read_tool_ignore(root)) + tuple(ignore)
    test_files, ignored_files = collect_test_files(root, patterns, ignore_patterns)

    workflow_files = find_workflow_files(root)
    workflows: list[str] = []
    calls: list[Invocation] = []
    for path in workflow_files:
        rel = path.relative_to(root).as_posix()
        workflows.append(rel)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for call in pytest_calls(parse_run_steps(text)):
            calls.append(_resolve_call(root, rel, call, options))

    unresolved = [call for call in calls if call.unresolved]
    if unresolved or not workflows:
        orphans: list[str] = []
    else:
        orphans = [
            rel
            for rel in test_files
            if not any(_selects(selection, rel) for call in calls for selection in call.selections)
        ]

    try:
        display_root = root.relative_to(Path.cwd().resolve()).as_posix() or "."
    except ValueError:
        display_root = root.as_posix()

    return Report(
        root=display_root,
        config_source=options.source,
        file_patterns=patterns,
        testpaths=options.testpaths,
        workflows=tuple(workflows),
        invocations=tuple(calls),
        test_files=tuple(test_files),
        ignored=tuple(ignored_files),
        orphans=tuple(sorted(orphans)),
        ignored_patterns=ignore_patterns,
    )
