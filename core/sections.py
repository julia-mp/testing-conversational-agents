"""Split a response into labeled sections on generic `label:` headers.

Section names come from the case or the measures spec, never from this module,
so nothing agent-specific enters the parsing.
"""

import re

_LABEL = r"([A-Za-z][A-Za-z0-9 _\-]{0,30}?)"
# A label with no internal whitespace - `root_cause`, `confidence`. Field names
# in a spec are single tokens, so this is the shape a compact header takes.
_TIGHT_LABEL = r"([A-Za-z][A-Za-z0-9_\-]{0,30}?)"
# Optional markdown emphasis wrapping the label or trailing the colon.
_EMPH = r"(?:\*\*|__|\*|_)?"

# `label:`, `**label:**`, `**label**:`, `> label:` - a colon-delimited header,
# with or without markdown decoration. The colon is required here: without a
# markdown marker to anchor on, a bare capitalised line is prose, not a header.
_COLON_RE = re.compile(
    rf"^[ \t]*[#>*_]*[ \t]*{_LABEL}[ \t]*{_EMPH}[ \t]*:{_EMPH}(?=[ \t]|$)(.*)$"
)

# `label:value` with no space after the colon. Accepted only for a single-token
# label, which is what keeps prose out.
_TIGHT_COLON_RE = re.compile(
    rf"^[ \t]*[#>*_]*[ \t]*{_TIGHT_LABEL}[ \t]*{_EMPH}[ \t]*:{_EMPH}(?=[^ \t])(.*)$"
)

# `### Label` / `**Label**` - a markdown heading occupying its whole line, with
# no colon. Only recognised behind an explicit `#` or `**` marker, and only when
# the label runs to end of line: that is what separates a heading from a bullet
# or from ordinary emphasised prose.
_HEADING_RE = re.compile(
    rf"^[ \t]*(?:\#{{1,6}}|\*\*|__)[ \t]*{_LABEL}[ \t]*(?:\*\*|__)?[ \t]*$"
)


def _match_header(line: str) -> tuple[str, str] | None:
    """Return (label, inline body) if the line is a section header, else None."""
    for pattern in (_COLON_RE, _TIGHT_COLON_RE):
        match = pattern.match(line)
        if match:
            return match.group(1), match.group(2)
    match = _HEADING_RE.match(line)
    if match:
        return match.group(1), ""
    return None


def normalize_label(label: str) -> str:
    """Fold a header label to the snake_case key used in specs (case-, space-
    and hyphen-insensitive), e.g. `Root Cause` / `root-cause` -> `root_cause`."""
    return re.sub(r"[ \-]+", "_", label.strip().lower())


def split_sections(response: str, known: set[str] | None = None) -> dict[str, str]:
    """Split a response into {normalized_label: body} on section headers.

    A section's body runs from its header (including any inline text after the
    colon) up to the next header or end of text. Text before the first header is
    dropped - only labeled sections are addressable. Repeated headers merge.

    `known` is the caller's field vocabulary, and passing one makes a header a
    declared label and nothing else.
    """
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in response.splitlines():
        header = _match_header(line)
        if header and known is not None and normalize_label(header[0]) not in known:
            header = None
        if header:
            label, inline = header
            current = normalize_label(label)
            sections.setdefault(current, [])
            if inline.strip():
                sections[current].append(inline)
        elif current is not None:
            sections[current].append(line)
    return {name: "\n".join(body) for name, body in sections.items()}
