"""Read GitHub workflow files without a YAML library.

Only `run:` scripts and the step's `working-directory:` are needed, so a small
indentation-aware scanner is enough. It understands inline values, literal (`|`)
and folded (`>`) block scalars, list-item steps, and composite actions under
`.github/actions/`.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

_DASH = re.compile(r"^(?P<indent> *)-\s+(?P<rest>.*)$")
_KEY = re.compile(r"^(?P<indent> *)(?P<key>[A-Za-z_][\w-]*):\s*(?P<value>.*)$")
_RUN_ITEM = re.compile(r"^(?P<indent> *)-\s+run:\s*(?P<value>.*)$")
_RUN_KEY = re.compile(r"^(?P<indent> *)run:\s*(?P<value>.*)$")

_ENV_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_RUNNERS = {"uv", "poetry", "pdm", "hatch", "pipx", "rye", "pipenv"}
_RUNNER_VALUE_OPTIONS = {
    "--python",
    "--with",
    "--with-editable",
    "--group",
    "--extra",
    "--directory",
    "--project",
    "--env-file",
    "--index-url",
    "--from",
    "--spec",
    "-p",
    "--python-preference",
    "--resolution",
    "--prerelease",
}
_SHORT_VALUE_OPTIONS = {"-k", "-m", "-c", "-o", "-p", "-n", "-W", "-r"}
_LONG_VALUE_OPTIONS = {
    "--maxfail",
    "--tb",
    "--rootdir",
    "--confcutdir",
    "--basetemp",
    "--ignore",
    "--ignore-glob",
    "--deselect",
    "--junitxml",
    "--junit-xml",
    "--junit-prefix",
    "--cov",
    "--cov-report",
    "--cov-config",
    "--cov-fail-under",
    "--timeout",
    "--dist",
    "--numprocesses",
    "--log-level",
    "--log-cli-level",
    "--log-format",
    "--log-cli-format",
    "--log-date-format",
    "--log-cli-date-format",
    "--color",
    "--import-mode",
    "--override-ini",
    "--pythonwarnings",
    "--durations",
    "--durations-min",
    "--verbosity",
    "--result-log",
    "--html",
    "--reruns",
    "--reruns-delay",
    "--randomly-seed",
    "--random-order-seed",
    "--hypothesis-seed",
}
_EARLY_EXIT_FLAGS = {
    "--version",
    "-V",
    "--help",
    "-h",
    "--collect-only",
    "--co",
    "--fixtures",
    "--markers",
}


@dataclass(frozen=True)
class RunStep:
    """One `run:` script in a workflow or composite action."""

    script: str
    working_directory: str | None
    line: int


@dataclass(frozen=True)
class PytestCall:
    """One pytest command line found in a script."""

    command: str
    line: int
    working_directory: str | None
    args: tuple[str, ...]


def find_workflow_files(root: Path) -> list[Path]:
    """Workflow files and composite action definitions under .github."""
    github = root / ".github"
    files: list[Path] = []
    workflows = github / "workflows"
    if workflows.is_dir():
        files.extend(
            path
            for path in workflows.iterdir()
            if path.is_file() and path.suffix in (".yml", ".yaml")
        )
    actions = github / "actions"
    if actions.is_dir():
        files.extend(path for path in actions.rglob("action.yml") if path.is_file())
        files.extend(path for path in actions.rglob("action.yaml") if path.is_file())
    return sorted(files)


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _strip_comment(value: str) -> str:
    """Drop an unquoted trailing `# comment` from a plain YAML scalar."""
    quote: str | None = None
    i = 0
    while i < len(value):
        ch = value[i]
        if quote:
            if quote == "'" and ch == "'" and i + 1 < len(value) and value[i + 1] == "'":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (i == 0 or value[i - 1] in " \t"):
            return value[:i]
        i += 1
    return value


def _unquote(value: str) -> str:
    value = _strip_comment(value).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        inner = value[1:-1]
        if value[0] == "'":
            return inner.replace("''", "'")
        return inner.replace('\\"', '"').replace("\\\\", "\\")
    return value


def _block_scalar(lines: Sequence[str], start: int, key_indent: int) -> tuple[str, int]:
    """Collect a `|` or `>` block that starts at lines[start]."""
    collected: list[str] = []
    j = start
    while j < len(lines):
        line = lines[j]
        if not line.strip():
            collected.append("")
            j += 1
            continue
        if _indent(line) <= key_indent:
            break
        collected.append(line)
        j += 1
    while collected and not collected[-1].strip():
        collected.pop()
    indents = [_indent(line) for line in collected if line.strip()]
    cut = min(indents) if indents else 0
    script = "\n".join(line[cut:] if line.strip() else "" for line in collected)
    return script, j


def parse_run_steps(text: str) -> list[RunStep]:
    """All `run:` scripts in a workflow or composite action, with their step's working directory."""
    lines = text.splitlines()
    steps: list[RunStep] = []
    step_indent: int | None = None
    step_workdir: str | None = None
    pending: list[tuple[str, int]] = []

    def flush() -> None:
        for script, line_no in pending:
            steps.append(RunStep(script, step_workdir, line_no))
        pending.clear()

    i = 0
    total = len(lines)
    while i < total:
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        ind = _indent(line)
        dash = _DASH.match(line)
        if dash and (step_indent is None or ind <= step_indent):
            flush()
            step_indent = ind
            step_workdir = None
        elif step_indent is not None and ind <= step_indent:
            flush()
            step_indent = None
            step_workdir = None
        run_item = _RUN_ITEM.match(line)
        run_match = run_item or _RUN_KEY.match(line)
        if run_match:
            key_indent = line.find("run:")
            run_line = i + 1
            value = run_match.group("value").strip()
            if value[:1] in ("|", ">"):
                script, i = _block_scalar(lines, i + 1, key_indent)
                if value.startswith(">"):
                    script = " ".join(part.strip() for part in script.splitlines() if part.strip())
                pending.append((script, run_line))
                continue
            script = _unquote(value)
            if script:
                pending.append((script, run_line))
            i += 1
            continue
        key = _KEY.match(line)
        if key and step_indent is not None and ind > step_indent:
            if key.group("key") == "working-directory":
                step_workdir = _unquote(key.group("value"))
        i += 1
    flush()
    return steps


def _strip_shell_comment(line: str) -> str:
    quote: str | None = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < len(line):
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
        elif ch == "#" and (i == 0 or line[i - 1] in " \t"):
            return line[:i]
        i += 1
    return line


def _split_outside_quotes(line: str) -> list[str]:
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            buf.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < len(line):
                buf.append(line[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            buf.append(ch)
        elif ch in "&|;":
            if ch in "&|" and i + 1 < len(line) and line[i + 1] == ch:
                parts.append("".join(buf))
                buf = []
                i += 2
                continue
            parts.append("".join(buf))
            buf = []
            i += 1
            continue
        else:
            buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return [part.strip() for part in parts if part.strip()]


def split_commands(script: str) -> list[str]:
    """Split a run script into individual shell commands."""
    joined = re.sub(r"\\\r?\n", " ", script)
    commands: list[str] = []
    for raw in joined.splitlines():
        line = _strip_shell_comment(raw).strip()
        if not line or line.startswith("#"):
            continue
        commands.extend(_split_outside_quotes(line))
    return commands


def _positionals(args: Sequence[str]) -> list[str]:
    positionals: list[str] = []
    after_separator = False
    i = 0
    while i < len(args):
        tok = args[i]
        if after_separator:
            positionals.append(tok)
            i += 1
            continue
        if tok == "--":
            after_separator = True
            i += 1
            continue
        if tok.startswith("-") and tok != "-":
            name = tok.split("=", 1)[0]
            if "=" not in tok and (name in _LONG_VALUE_OPTIONS or name in _SHORT_VALUE_OPTIONS):
                i += 2
                continue
            i += 1
            continue
        positionals.append(tok)
        i += 1
    return positionals


def _make_call(
    command: str, working_directory: str | None, line_no: int, args: Sequence[str]
) -> PytestCall | None:
    if any(arg in _EARLY_EXIT_FLAGS for arg in args):
        return None
    positionals = _positionals(args)
    return PytestCall(
        command=command.strip(),
        line=line_no,
        working_directory=working_directory,
        args=tuple(positionals),
    )


def _base_name(token: str) -> str:
    return token.replace("\\", "/").rsplit("/", 1)[-1]


def parse_pytest_call(command: str, working_directory: str | None, line_no: int) -> PytestCall | None:
    """Return the pytest invocation in one shell command, if there is one."""
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    if not tokens:
        return None
    tokens[0] = tokens[0].lstrip("(")
    while tokens and tokens[-1].endswith(")"):
        stripped = tokens[-1].rstrip(")").strip()
        if stripped:
            tokens[-1] = stripped
            break
        tokens.pop()
    tokens = [tok for tok in tokens if tok]
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if _ENV_ASSIGNMENT.match(tok) or tok == "env":
            i += 1
            continue
        base = _base_name(tok)
        if base in _RUNNERS:
            i += 1
            if i < len(tokens) and tokens[i] == "run":
                i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                opt = tokens[i].split("=", 1)[0]
                attached = "=" in tokens[i]
                i += 1
                if not attached and opt in _RUNNER_VALUE_OPTIONS and i < len(tokens):
                    i += 1
            continue
        if base in ("pytest", "py.test", "pytest.exe", "py.test.exe"):
            return _make_call(command, working_directory, line_no, tokens[i + 1 :])
        if base == "coverage":
            rest = tokens[i + 1 :]
            if rest and rest[0] == "run":
                rest = rest[1:]
            k = 0
            while k < len(rest) and rest[k].startswith("-") and rest[k] != "-m":
                k += 1
            if k + 1 < len(rest) and rest[k] == "-m" and rest[k + 1] == "pytest":
                return _make_call(command, working_directory, line_no, rest[k + 2 :])
            return None
        if base == "python" or base == "py" or base.startswith("python3") or base.startswith("python2"):
            rest = tokens[i + 1 :]
            k = 0
            while k < len(rest) and rest[k].startswith("-") and rest[k] != "-m":
                if rest[k] in ("-W", "-X", "--check-hash-based-pycs"):
                    k += 2
                else:
                    k += 1
            if k + 1 < len(rest) and rest[k] == "-m":
                module = rest[k + 1]
                if module == "pytest":
                    return _make_call(command, working_directory, line_no, rest[k + 2 :])
                if module == "coverage":
                    after = rest[k + 2 :]
                    if after and after[0] == "run":
                        after = after[1:]
                    m = 0
                    while m < len(after) and after[m].startswith("-") and after[m] != "-m":
                        m += 1
                    if m + 1 < len(after) and after[m] == "-m" and after[m + 1] == "pytest":
                        return _make_call(command, working_directory, line_no, after[m + 2 :])
                return None
            return None
        return None
    return None


def pytest_calls(steps: Sequence[RunStep]) -> list[PytestCall]:
    """Every pytest invocation in the given run steps."""
    calls: list[PytestCall] = []
    for step in steps:
        for command in split_commands(step.script):
            call = parse_pytest_call(command, step.working_directory, step.line)
            if call is not None:
                calls.append(call)
    return calls
