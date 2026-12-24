"""Minimal reader for the `on:` section of GitHub Actions workflow files.

No YAML dependency: only the shapes used by `on`, `push`, `pull_request`,
`paths` and `paths-ignore` are understood. Anything else in those keys is an
error (exit 2); nothing is guessed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .glob import CompiledPatterns, PatternError, compile_patterns, matches_filter

TARGET_EVENTS = ("push", "pull_request")

_ON_RE = re.compile(r"""^(on|'on'|"on")\s*:(?:\s(.*))?$""")
_KEY_RE = re.compile(r"""^('[^']*'|"[^"]*"|[^:#]+?)\s*:(?:\s(.*))?$""")


class WorkflowError(ValueError):
    pass


@dataclass
class Workflow:
    path: str
    covers_all: bool = False
    filters: list[CompiledPatterns] = field(default_factory=list)

    def matches(self, path: str) -> bool:
        if self.covers_all:
            return True
        return any(matches_filter(flt, path) for flt in self.filters)


def _strip_comment(line: str) -> str:
    quote = ""
    i = 0
    while i < len(line):
        ch = line[i]
        if quote:
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < len(line) and line[i + 1] == "'":
                    i += 2
                    continue
                quote = ""
            i += 1
            continue
        if ch in "'\"":
            quote = ch
        elif ch == "#":
            return line[:i]
        i += 1
    return line


def _unquote(text: str, where: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if len(text) >= 2 and text[0] == text[-1] == '"':
        inner = text[1:-1]
        out: list[str] = []
        i = 0
        escapes = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/"}
        while i < len(inner):
            ch = inner[i]
            if ch == "\\" and i + 1 < len(inner):
                out.append(escapes.get(inner[i + 1], inner[i + 1]))
                i += 2
            else:
                out.append(ch)
                i += 1
        return "".join(out)
    if text[:1] in ("'", '"'):
        raise WorkflowError(f"{where}: unterminated quoted string")
    return text


def _split_flow(text: str, where: str) -> list[str]:
    items: list[str] = []
    current: list[str] = []
    quote = ""
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            current.append(ch)
            if quote == '"' and ch == "\\" and i + 1 < len(text):
                current.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    current.append(text[i + 1])
                    i += 2
                    continue
                quote = ""
            i += 1
            continue
        if ch in "'\"":
            quote = ch
            current.append(ch)
        elif ch == ",":
            items.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    if quote:
        raise WorkflowError(f"{where}: unterminated quoted string in flow list")
    items.append("".join(current))
    if len(items) == 1 and not items[0].strip():
        return []
    return [item.strip() for item in items]


def _parse_flow_list(value: str, where: str) -> list[str]:
    if not value.endswith("]"):
        raise WorkflowError(f"{where}: unterminated flow list")
    result: list[str] = []
    for item in _split_flow(value[1:-1], where):
        if not item:
            raise WorkflowError(f"{where}: empty item in flow list")
        if item.startswith(("[", "{")):
            raise WorkflowError(f"{where}: nested collections are not supported")
        result.append(_unquote(item, where))
    return result


def _lines(text: str, path: str) -> list[tuple[int, int, str]]:
    result: list[tuple[int, int, str]] = []
    for number, raw in enumerate(text.split("\n"), start=1):
        if raw.endswith("\r"):
            raw = raw[:-1]
        line = _strip_comment(raw).rstrip()
        if not line.strip():
            continue
        stripped = line.lstrip(" \t")
        leading = line[: len(line) - len(stripped)]
        if "\t" in leading:
            raise WorkflowError(f"{path}:{number}: tab indentation is not supported")
        content = stripped.rstrip()
        if content in ("---", "..."):
            continue
        result.append((number, len(leading), content))
    return result


def _parse_key_line(content: str, path: str, lineno: int) -> tuple[str, str]:
    match = _KEY_RE.match(content)
    if not match:
        raise WorkflowError(f"{path}:{lineno}: expected 'key: value'")
    key = _unquote(match.group(1), f"{path}:{lineno}")
    rest = (match.group(2) or "").strip()
    return key, rest


def _parse_event_body(
    path: str,
    event: str,
    rest: str,
    line_no: int,
    children: list[tuple[int, int, str]],
    workflow: Workflow,
) -> None:
    where = f"{path}:{line_no}"
    if rest and rest not in ("{}", "null", "~") and rest.lower() not in ("true", "false"):
        raise WorkflowError(f"{where}: unsupported value for event {event!r}: {rest!r}")
    paths: tuple[int, list[str]] | None = None
    ignore: tuple[int, list[str]] | None = None
    if children:
        key_indent = children[0][1]
        j = 0
        while j < len(children):
            lineno, indent, content = children[j]
            if indent != key_indent:
                raise WorkflowError(f"{path}:{lineno}: inconsistent indentation under event {event!r}")
            key, vrest = _parse_key_line(content, path, lineno)
            j += 1
            sub: list[tuple[int, int, str]] = []
            while j < len(children) and children[j][1] > key_indent:
                sub.append(children[j])
                j += 1
            if key not in ("paths", "paths-ignore"):
                continue  # branches, tags, types: orthogonal filters we do not evaluate
            if vrest:
                if not vrest.startswith("["):
                    raise WorkflowError(f"{path}:{lineno}: {key} must be a list of patterns")
                values = _parse_flow_list(vrest, f"{path}:{lineno}")
            else:
                if not sub:
                    raise WorkflowError(f"{path}:{lineno}: {key} has no patterns")
                values = []
                for slineno, _sindent, scontent in sub:
                    if not scontent.startswith("-") or (len(scontent) > 1 and scontent[1] not in " \t"):
                        raise WorkflowError(f"{path}:{slineno}: expected a '- pattern' list item in {key}")
                    item = scontent[1:].strip()
                    if not item:
                        raise WorkflowError(f"{path}:{slineno}: empty pattern in {key}")
                    if item.startswith(("[", "{")):
                        raise WorkflowError(f"{path}:{slineno}: nested collections are not supported in {key}")
                    values.append(_unquote(item, f"{path}:{slineno}"))
            if key == "paths":
                if paths is not None:
                    raise WorkflowError(f"{path}:{lineno}: duplicate 'paths' for event {event!r}")
                paths = (lineno, values)
            else:
                if ignore is not None:
                    raise WorkflowError(f"{path}:{lineno}: duplicate 'paths-ignore' for event {event!r}")
                ignore = (lineno, values)
    if paths is not None and ignore is not None:
        raise WorkflowError(
            f"{path}:{paths[0]}: use either 'paths' or 'paths-ignore' for event {event!r}, not both (GitHub rejects this)"
        )
    if paths is None and ignore is None:
        workflow.covers_all = True
        return
    raw = paths[1] if paths is not None else ignore[1]
    try:
        compiled = compile_patterns(raw)
    except PatternError as exc:
        raise WorkflowError(f"{path}: {exc}") from exc
    workflow.filters.append(CompiledPatterns(event=event, patterns=list(raw), ignore=ignore is not None, items=compiled))


def parse_workflow(text: str, path: str) -> Workflow | None:
    """Return the trigger set of a workflow, or None when it has no push/pull_request event."""
    lines = _lines(text, path)
    on_index = None
    on_line = 0
    on_rest = ""
    for index, (lineno, indent, content) in enumerate(lines):
        if indent == 0:
            match = _ON_RE.match(content)
            if match:
                on_index = index
                on_line = lineno
                on_rest = (match.group(2) or "").strip()
                break
    if on_index is None:
        raise WorkflowError(f"{path}: no top-level 'on:' key found")
    if on_rest == "":
        block: list[tuple[int, int, str]] = []
        i = on_index + 1
        while i < len(lines) and lines[i][1] > 0:
            block.append(lines[i])
            i += 1
        if not block:
            return None
        workflow = Workflow(path=path)
        event_indent = block[0][1]
        idx = 0
        seen: set[str] = set()
        while idx < len(block):
            lineno, indent, content = block[idx]
            if indent != event_indent:
                raise WorkflowError(f"{path}:{lineno}: inconsistent indentation in 'on:' block")
            key, rest = _parse_key_line(content, path, lineno)
            if key in seen:
                raise WorkflowError(f"{path}:{lineno}: duplicate event {key!r}")
            seen.add(key)
            idx += 1
            children: list[tuple[int, int, str]] = []
            while idx < len(block) and block[idx][1] > event_indent:
                children.append(block[idx])
                idx += 1
            if key in TARGET_EVENTS:
                _parse_event_body(path, key, rest, lineno, children, workflow)
        if not workflow.covers_all and not workflow.filters:
            return None
        return workflow
    if on_rest.startswith("["):
        events = _parse_flow_list(on_rest, f"{path}:{on_line}")
        if not any(event in TARGET_EVENTS for event in events):
            return None
        return Workflow(path=path, covers_all=True)
    if on_rest.startswith("{"):
        raise WorkflowError(f"{path}:{on_line}: flow mappings in 'on:' are not supported")
    if on_rest.lower() in ("true", "false", "null", "~"):
        return None
    event = _unquote(on_rest, f"{path}:{on_line}")
    if event not in TARGET_EVENTS:
        return None
    return Workflow(path=path, covers_all=True)
