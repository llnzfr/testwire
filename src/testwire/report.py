"""Render a testwire Report as text, JSON or GitHub Actions annotations."""

from __future__ import annotations

import json

from .core import Report


def format_json(report: Report) -> str:
    return json.dumps(report.to_dict(), indent=2, sort_keys=True)


def _summary(report: Report) -> str:
    total = len(report.test_files) + len(report.ignored)
    noun = "file" if total == 1 else "files"
    runs = len(report.invocations)
    run_noun = "run" if runs == 1 else "runs"
    wf = len(report.workflows)
    wf_noun = "workflow" if wf == 1 else "workflows"
    return f"testwire: {total} test {noun}, {wf} {wf_noun}, {runs} pytest {run_noun}"


def format_text(report: Report) -> str:
    lines = [_summary(report)]
    if not report.workflows:
        lines.append("")
        lines.append("No workflow files were found under .github/workflows, so nothing was checked.")
        return "\n".join(lines)
    if not report.test_files and not report.ignored:
        lines.append("")
        lines.append(f"No test files match: {', '.join(report.file_patterns)}")
        return "\n".join(lines)

    lines.append("")
    if report.unresolved:
        lines.append(
            f"Unresolved pytest commands ({len(report.unresolved)}): their coverage is unknown,"
        )
        lines.append("so no orphan files are reported (a command that cannot be resolved may run any file):")
        for call in report.unresolved:
            lines.append(f"  {call.workflow}:{call.line}  {call.command}")
            lines.append(f"    reason: {call.unresolved}")
    elif report.orphans:
        count = len(report.orphans)
        lines.append(f"Orphan test files ({count}): no workflow runs them")
        for rel in report.orphans:
            lines.append(f"  {rel}")
    else:
        lines.append(f"All {len(report.test_files)} test files are run by a workflow.")

    if report.ignored:
        count = len(report.ignored)
        noun = "file" if count == 1 else "files"
        lines.append("")
        lines.append(f"Ignored by patterns ({count}):")
        for rel in report.ignored:
            lines.append(f"  {rel}")

    if not report.unresolved:
        lines.append("")
        if report.orphans:
            count = len(report.orphans)
            noun = "file" if count == 1 else "files"
            lines.append(f"{count} orphan test {noun}")
        else:
            lines.append("0 orphan test files")
    return "\n".join(lines)


def format_github(report: Report) -> str:
    lines: list[str] = []
    for call in report.unresolved:
        lines.append(
            f"::notice file={call.workflow},line={call.line}::"
            f"pytest command could not be resolved ({call.unresolved}): {call.command} (testwire)"
        )
    for rel in report.orphans:
        lines.append(f"::warning file={rel}::this test file is not run by any GitHub workflow (testwire)")
    count = len(report.orphans)
    noun = "file" if count == 1 else "files"
    checked = len(report.test_files) + len(report.ignored)
    lines.append(f"testwire: {count} orphan test {noun} of {checked} checked")
    return "\n".join(lines)
