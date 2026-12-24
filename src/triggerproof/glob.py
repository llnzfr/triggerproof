"""GitHub Actions path filter patterns compiled to regular expressions.

Rules (GitHub's filter pattern cheat sheet):
  *      zero or more characters, never "/"
  **     zero or more characters, "/" included; a leading "**/" also matches no directory
  ?      zero or one of the preceding character
  +      one or more of the preceding character
  [...]  one character from the class ([!...] or [^...] negates); never "/"
  \\x    the literal character x
A leading "!" negates a pattern inside a paths / paths-ignore list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


class PatternError(ValueError):
    pass


def _char_class(pattern: str, i: int) -> tuple[int, str]:
    n = len(pattern)
    negated = False
    if i < n and pattern[i] in "!^":
        negated = True
        i += 1
    content: list[str] = []
    first = True
    while i < n:
        ch = pattern[i]
        if ch == "]" and not first:
            body = "".join(content)
            if not body:
                raise PatternError("empty character class")
            return i + 1, "[" + ("^" if negated else "") + body + "]"
        if ch == "\\" and i + 1 < n:
            content.append(re.escape(pattern[i + 1]))
            i += 2
            first = False
            continue
        if ch == "-" and content and i + 1 < n and pattern[i + 1] != "]":
            content.append("-")
            i += 1
            first = False
            continue
        if ch in "[]^\\":
            content.append("\\" + ch)
        else:
            content.append(ch)
        i += 1
        first = False
    raise PatternError("unclosed character class")


def compile_glob(pattern: str) -> re.Pattern[str]:
    """Compile one positive GitHub filter pattern (no leading "!") to an anchored regex."""
    if pattern == "":
        raise PatternError("empty pattern")
    out: list[str] = ["^"]
    i = 0
    n = len(pattern)
    last = "start"
    while i < n:
        ch = pattern[i]
        if ch == "*":
            j = i
            while j < n and pattern[j] == "*":
                j += 1
            stars = j - i
            i = j
            if stars >= 2:
                if i < n and pattern[i] == "/":
                    out.append("(?:.*/)?")
                    i += 1
                else:
                    out.append(".*")
            else:
                out.append("[^/]*")
            last = "meta"
        elif ch in "?+":
            if last != "atom":
                raise PatternError(f"{ch!r} has no preceding character to repeat")
            out.append(ch)
            i += 1
            last = "meta"
        elif ch == "[":
            i, cls = _char_class(pattern, i + 1)
            out.append("(?:(?!/)" + cls + ")")
            last = "atom"
        elif ch == "\\":
            if i + 1 >= n:
                raise PatternError("trailing backslash")
            out.append(re.escape(pattern[i + 1]))
            i += 2
            last = "atom"
        else:
            out.append(re.escape(ch))
            i += 1
            last = "atom"
    out.append("$")
    try:
        return re.compile("".join(out))
    except re.error as exc:
        raise PatternError(str(exc)) from exc


@dataclass
class CompiledPatterns:
    event: str
    patterns: list[str]
    ignore: bool
    items: list[tuple[bool, re.Pattern[str]]]


def compile_patterns(patterns: list[str]) -> list[tuple[bool, re.Pattern[str]]]:
    items: list[tuple[bool, re.Pattern[str]]] = []
    for raw in patterns:
        negated = raw.startswith("!")
        body = raw[1:] if negated else raw
        if not body:
            raise PatternError(f"invalid pattern {raw!r}: nothing after '!'")
        try:
            regex = compile_glob(body)
        except PatternError as exc:
            raise PatternError(f"invalid pattern {raw!r}: {exc}") from exc
        items.append((negated, regex))
    return items


def matches_filter(flt: CompiledPatterns, path: str) -> bool:
    """Does PATH pass this filter? Last matching pattern wins; negation flips the state."""
    state = False
    for negated, regex in flt.items:
        if regex.match(path):
            state = not negated
    return (not state) if flt.ignore else state
