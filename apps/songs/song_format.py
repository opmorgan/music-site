"""Parse and write a song's lyrics as text.

Format:

    Send me the pillow that you dream on
    Don't you know that I still care for you?
    [refrain]
    Send me the pillow that you dream on
    So darling, I can dream on it, too

    Each night while I'm sleeping oh, so lonely
    I'll share your love in dreams that once were true
    [refrain]
    Send me the pillow that you dream on
    Maybe time will let our dreams come true

    [chorus]
    ...

    [chorus]

Blank lines separate stanzas. A stanza is one or more sections; a line
that holds only [label] starts a section. The label can be anything. Lines
at the start of a stanza with no header above them are a section with no
label. A header with no blank line before it joins the stanza above (like
the refrains here): the page shows the two sections together, with no space
between them.

A header with no lines under it repeats the first written-out section with
that label: the page shows a copy of its lines (see stanzas()). The copy is
never saved, so the editor still shows the empty header. If no section with
that label is written out, the page shows the label itself.

Capitals don't matter in labels, but are kept as typed. The page doesn't
show labels, but sets off choruses and refrains from the rest (is_set_off).

HTML comments are ignored.
"""

import re
from dataclasses import dataclass, field


HEADER_RE = re.compile(r"^\[\s*([^\[\]\s][^\[\]]*)\]$")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)


@dataclass
class Section:
    type: str  # the label, or "" for none
    lines: list = field(default_factory=list)  # empty for a repeat
    # In the same stanza as the section before it (no blank line between).
    joins_previous: bool = False


def _blank_out_comments(text):
    """Replace HTML comments with spaces and newlines, so the lines still match the original's."""
    return COMMENT_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def parse_lyrics(text):
    """The sections of a song's lyrics."""
    sections = []
    current = None  # the section lines are added to; None at a stanza break

    for raw, original in zip(_blank_out_comments(text).split("\n"), text.split("\n")):
        line = raw.strip()
        if not line and original.strip():
            continue  # only a comment: neither a line nor a stanza break
        if not line:
            current = None
            continue
        header = HEADER_RE.match(line)
        if header:
            current = Section(type=header.group(1).strip(), joins_previous=current is not None)
            sections.append(current)
        else:
            if current is None:
                current = Section(type="")
                sections.append(current)
            current.lines.append(line)
    return sections


def is_set_off(label):
    """Whether sections with this label are set off: any chorus (such as
    prechorus) and refrain. The same rule is in static/js/editor.js."""
    label = label.lower()
    return "chorus" in label or label == "refrain"


def stanzas(sections):
    """The sections as the page shows them, grouped into stanzas (lists of
    sections shown together), with repeats filled in."""
    written = {}  # label -> lines of the first section written out with it
    for s in sections:
        if s.lines:
            written.setdefault(s.type.lower(), s.lines)

    groups = []
    for s in sections:
        label = s.type.lower()
        shown = {
            "lines": s.lines or written.get(label, [s.type]),
            "is_repeat": not s.lines,
            "is_set_off": is_set_off(label),
        }
        if s.joins_previous and groups:
            groups[-1].append(shown)
        else:
            groups.append([shown])
    return groups


def preview_text(sections):
    """The lyrics as one line of text, for song previews. Skips repeats."""
    return " ".join(line for s in sections for line in s.lines if line)


def format_lyrics(sections):
    """The text for sections; parse_lyrics reads it back.

    Takes parsed sections or Section models (anything with type, lines and
    joins_previous). There is no line break at the end, so the editor
    doesn't show an empty last line.
    """
    text = ""
    for i, s in enumerate(sections):
        if i:
            text += "\n" if s.joins_previous else "\n\n"
        text += "\n".join([*([f"[{s.type}]"] if s.type else []), *s.lines])
    return text
