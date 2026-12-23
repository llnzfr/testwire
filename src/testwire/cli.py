"""Command line interface: testwire [PATH]."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from . import __version__
from .core import analyze
from .report import format_github, format_json, format_text


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        self.print_usage(sys.stderr)
        self.exit(2, f"{self.prog}: error: {message}\n")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="testwire",
        description="Find pytest test files that no GitHub workflow runs.",
    )
    parser.add_argument("path", nargs="?", default=".", help="repository root (default: .)")
    parser.add_argument(
        "--format",
        choices=("text", "json", "github"),
        default="text",
        help="output format (default: text)",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="GLOB",
        help="leave matching test files out of the report; repeatable",
    )
    parser.add_argument(
        "--fail-on",
        choices=("orphans", "none"),
        default="orphans",
        help="when to exit 1 (default: orphans)",
    )
    parser.add_argument("--version", action="version", version=f"testwire {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    root = Path(args.path).expanduser()
    if not root.is_dir():
        parser.error(f"{args.path} is not a directory")
    report = analyze(root.resolve(), ignore=args.ignore)
    if args.format == "json":
        output = format_json(report)
    elif args.format == "github":
        output = format_github(report)
    else:
        output = format_text(report)
    print(output)
    if args.fail_on == "none":
        return 0
    return 1 if report.orphans else 0
