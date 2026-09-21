"""Apply a loosely written unified diff to a source file.

Agents write diffs the way the request shows them: hunk headers without line
ranges (`@@`), and change lines whose indentation was flattened.

So hunks are located by content instead of by line number: a hunk's old side
(its context and `-` lines) must match a run of source lines once surrounding
whitespace is ignored, and its new side is re-indented by the offset between
the hunk and the source. What still fails is a diff whose old side is not in
the source at all.
"""

_HEADER_PREFIXES = ("--- ", "+++ ")


def _indent(line: str) -> int:
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip(" "))


def _parse_hunks(diff: str) -> list[tuple[list[str], list[str]]]:
    """Split a diff into (old side, new side) pairs; prose around it is ignored."""
    hunks: list[tuple[list[str], list[str]]] = []
    current: tuple[list[str], list[str]] | None = None
    for line in diff.splitlines():
        if line.startswith("@@"):
            current = ([], [])
            hunks.append(current)
        elif current is None or line.startswith(_HEADER_PREFIXES):
            current = None
        elif line.startswith("\\"):
            continue  # "\ No newline at end of file"
        elif line.startswith("-"):
            current[0].append(line[1:])
        elif line.startswith("+"):
            current[1].append(line[1:])
        elif line.startswith(" ") or line == "":
            current[0].append(line[1:])
            current[1].append(line[1:])
        else:
            current = None  # prose after the hunk ends it
    return [hunk for hunk in hunks if hunk[0] or hunk[1]]


def _locate(lines: list[str], old: list[str]) -> int | None:
    """First index where `old` matches `lines`, ignoring surrounding whitespace."""
    target = [line.strip() for line in old]
    for start in range(len(lines) - len(old) + 1):
        if [line.strip() for line in lines[start:start + len(old)]] == target:
            return start
    return None


def apply_unified_diff(source: str, diff: str) -> str | None:
    """The patched source, or None when the diff has no hunks or one does not apply."""
    hunks = _parse_hunks(diff)
    if not hunks:
        return None
    lines = source.splitlines()
    for old, new in hunks:
        # A hunk with no old side has nothing to anchor it
        if not any(line.strip() for line in old):
            return None
        start = _locate(lines, old)
        if start is None:
            return None
        anchor = next(k for k, line in enumerate(old) if line.strip())
        offset = _indent(lines[start + anchor]) - _indent(old[anchor])
        patched = [
            " " * max(0, _indent(line) + offset) + line.strip() if line.strip() else ""
            for line in new
        ]
        lines[start:start + len(old)] = patched
    return "\n".join(lines) + "\n"
