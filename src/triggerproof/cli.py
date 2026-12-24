"""Command line interface for triggerproof."""

from __future__ import annotations

import fnmatch
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .workflow import Workflow, WorkflowError, parse_workflow

USAGE = "usage: triggerproof [--root DIR] [--format text|json|github] [--workflow GLOB]... [--version]"

HELP = f"""{USAGE}

Find tracked files that no GitHub Actions workflow would run for.

  --root DIR        repository to inspect (default: current directory)
  --format FORMAT   text (default), json, or github (::error annotations)
  --workflow GLOB   only consider workflow files matching GLOB (repeatable; matched
                    against the path relative to the root and against the file name)
  --version, -h

Exit status: 0 every tracked file is covered, 1 at least one file is uncovered,
2 usage or configuration error (not a repository, bad YAML for the keys used,
invalid pattern, paths and paths-ignore on the same event)."""


class UsageError(Exception):
    pass


class TriggerProofError(Exception):
    pass


@dataclass
class Options:
    root: str = "."
    fmt: str = "text"
    workflows: list[str] = field(default_factory=list)
    show_help: bool = False
    show_version: bool = False


@dataclass
class Report:
    root: Path
    tracked: list[str]
    workflows: list[Workflow]
    uncovered: list[str]
    matched: dict[str, list[str]]


def parse_args(argv: list[str]) -> Options:
    opts = Options()
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--root":
            if i + 1 >= len(argv):
                raise UsageError("--root needs a DIR")
            opts.root = argv[i + 1]
            i += 2
        elif arg.startswith("--root="):
            opts.root = arg.split("=", 1)[1]
            i += 1
        elif arg == "--format":
            if i + 1 >= len(argv):
                raise UsageError("--format needs text, json or github")
            opts.fmt = argv[i + 1]
            i += 2
        elif arg.startswith("--format="):
            opts.fmt = arg.split("=", 1)[1]
            i += 1
        elif arg == "--workflow":
            if i + 1 >= len(argv):
                raise UsageError("--workflow needs a GLOB")
            opts.workflows.append(argv[i + 1])
            i += 2
        elif arg.startswith("--workflow="):
            opts.workflows.append(arg.split("=", 1)[1])
            i += 1
        elif arg in ("-h", "--help"):
            opts.show_help = True
            i += 1
        elif arg == "--version":
            opts.show_version = True
            i += 1
        else:
            raise UsageError(f"unexpected argument {arg}")
    if opts.fmt not in ("text", "json", "github"):
        raise UsageError(f"unknown format {opts.fmt!r} (use text, json or github)")
    return opts


def _git(cwd: Path | str, *args: str) -> bytes:
    try:
        proc = subprocess.run(["git", "-C", os.fspath(cwd), *args], capture_output=True)
    except FileNotFoundError as exc:
        raise TriggerProofError("git not found in PATH") from exc
    if proc.returncode != 0:
        lines = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        detail = lines[-1] if lines else f"exit {proc.returncode}"
        raise TriggerProofError(f"git {' '.join(args)} failed: {detail}")
    return proc.stdout


def find_workflows(root: Path, globs: list[str]) -> list[tuple[str, Path]]:
    directory = root / ".github" / "workflows"
    candidates: list[Path] = []
    if directory.is_dir():
        for path in sorted(directory.iterdir()):
            if path.is_file() and path.suffix.lower() in (".yml", ".yaml"):
                candidates.append(path)
    if globs:
        selected = []
        for path in candidates:
            rel = path.relative_to(root).as_posix()
            if any(fnmatch.fnmatchcase(rel, glob) or fnmatch.fnmatchcase(path.name, glob) for glob in globs):
                selected.append(path)
        if not selected:
            raise TriggerProofError("no workflow files match --workflow " + ", ".join(globs))
        candidates = selected
    return [(p.relative_to(root).as_posix(), p) for p in candidates]


def tracked_files(root: Path) -> list[str]:
    stage = _git(root, "ls-files", "-z", "--stage")
    gitlinks: set[str] = set()
    tracked: set[str] = set()
    for entry in stage.split(b"\0"):
        if not entry:
            continue
        meta, _, path_b = entry.partition(b"\t")
        path = os.fsdecode(path_b)
        if meta.startswith(b"160000 "):
            gitlinks.add(path)
        else:
            tracked.add(path)
    link_prefixes = tuple(link + "/" for link in gitlinks)
    result: list[str] = []
    for path in sorted(tracked):
        if link_prefixes and path.startswith(link_prefixes):
            continue
        if not os.path.lexists(root / path):
            continue
        result.append(path)
    return result


def _escape_data(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(value: str) -> str:
    return _escape_data(value).replace(":", "%3A").replace(",", "%2C")


def emit(opts: Options, report: Report) -> int:
    uncovered = report.uncovered
    code = 1 if uncovered else 0
    total = len(report.tracked)
    wf_count = len(report.workflows)
    if opts.fmt == "json":
        document = {
            "root": str(report.root),
            "tracked": total,
            "uncovered": uncovered,
            "workflows": [
                {
                    "path": wf.path,
                    "covers_all": wf.covers_all,
                    "filters": [
                        {
                            "event": flt.event,
                            "kind": "paths-ignore" if flt.ignore else "paths",
                            "patterns": flt.patterns,
                        }
                        for flt in wf.filters
                    ],
                }
                for wf in report.workflows
            ],
            "matched": report.matched,
        }
        print(json.dumps(document))
        return code
    if opts.fmt == "github":
        reason = f"not covered by any push/pull_request path trigger (checked {wf_count} workflow(s))"
        for path in uncovered:
            print(f"::error file={_escape_property(path)}::{_escape_data(reason)}")
        return code
    if uncovered:
        for path in uncovered:
            print(f"uncovered: {path}")
        print(
            f"triggerproof: {len(uncovered)} of {total} tracked files are not matched by any "
            f"push/pull_request path trigger ({wf_count} workflow(s) checked)"
        )
    else:
        print(f"triggerproof: all {total} tracked files are covered ({wf_count} workflow(s) checked)")
    return code


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        opts = parse_args(argv)
    except UsageError as exc:
        print(f"triggerproof: {exc}\n{USAGE}", file=sys.stderr)
        return 2
    if opts.show_help:
        print(HELP)
        return 0
    if opts.show_version:
        print(f"triggerproof {__version__}")
        return 0
    try:
        top = _git(Path(opts.root), "rev-parse", "--show-toplevel").decode("utf-8", "replace").strip()
        root = Path(os.path.realpath(top))
        workflows: list[Workflow] = []
        for rel, path in find_workflows(root, opts.workflows):
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                raise TriggerProofError(f"cannot read {rel}: {exc}") from exc
            parsed = parse_workflow(text, rel)
            if parsed is not None:
                workflows.append(parsed)
        tracked = tracked_files(root)
    except (TriggerProofError, WorkflowError) as exc:
        print(f"triggerproof: {exc}", file=sys.stderr)
        return 2
    uncovered: list[str] = []
    matched: dict[str, list[str]] = {}
    for path in tracked:
        covering = [wf.path for wf in workflows if wf.matches(path)]
        if covering:
            matched[path] = covering
        else:
            uncovered.append(path)
    return emit(opts, Report(root=root, tracked=tracked, workflows=workflows, uncovered=uncovered, matched=matched))
