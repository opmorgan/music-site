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
that holds only [type] starts a section. Lines at the start of a stanza
with no header above them are a verse. A header with no blank line before
it joins the stanza above (like the refrains here): the page shows the two
sections together, with no space between them.

Rules:
- Types: verse, chorus, prechorus, postchorus, refrain.
- chorus, prechorus and postchorus are written out at most once per song.
  A header with no lines under it repeats the written-out section. The
  repeat must come after it.
- refrain is written out each time (its words can change). It cannot be
  empty.
- verse cannot be empty.
- HTML comments are ignored.
"""

import re
from dataclasses import dataclass, field

SECTION_TYPES = ("verse", "chorus", "prechorus", "postchorus", "refrain")
REPEATABLE_TYPES = frozenset({"chorus", "prechorus", "postchorus"})

HEADER_RE = re.compile(r"^\[(?P<type>[^\[\]]*)\]$")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)


@dataclass
class Section:
    type: str
    line: int  # line number of the header (or first line, for an untagged verse)
    lines: list = field(default_factory=list)
    is_repeat: bool = False
    # In the same stanza as the section before it (no blank line between).
    joins_previous: bool = False


@dataclass
class LyricsError:
    line: int
    message: str


def _blank_out_comments(text):
    """Replace HTML comments with spaces and newlines, so line numbers stay correct."""
    return COMMENT_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def parse_lyrics(text, first_line=1):
    """Return (sections, errors) for a lyrics body.

    first_line is the line number of the first line of text. Sections with
    errors are still returned where possible, so callers can show every
    problem at once.
    """
    errors = []
    sections = []
    current = None  # the section lines are added to; None at a stanza break

    for offset, (raw, original) in enumerate(zip(_blank_out_comments(text).split("\n"), text.split("\n"))):
        lineno = first_line + offset
        line = raw.strip()
        if not line and original.strip():
            continue  # only a comment: neither a line nor a stanza break
        if not line:
            current = None
            continue
        header = HEADER_RE.match(line)
        if header:
            stype = header.group("type")
            if stype not in SECTION_TYPES:
                errors.append(LyricsError(lineno, f"unknown section type [{stype}] "
                                          f"(expected one of: {', '.join(SECTION_TYPES)})"))
            current = Section(type=stype, line=lineno, joins_previous=current is not None)
            sections.append(current)
        else:
            if current is None:
                current = Section(type="verse", line=lineno)
                sections.append(current)
            current.lines.append(line)

    written = {}  # type -> header line of the written-out section
    for section in sections:
        stype, lineno = section.type, section.line
        if stype not in SECTION_TYPES:
            continue
        if not section.lines:
            if stype in REPEATABLE_TYPES:
                section.is_repeat = True
                if stype not in written:
                    errors.append(LyricsError(lineno, f"[{stype}] repeat comes before the "
                                              f"{stype} is written out"))
            else:
                errors.append(LyricsError(lineno, f"[{stype}] is empty"))
        elif stype in REPEATABLE_TYPES:
            if stype in written:
                errors.append(LyricsError(lineno, f"{stype} is written out again (first at line "
                                          f"{written[stype]}); leave the [{stype}] empty to repeat "
                                          f"it, or use [refrain] if the words change"))
            else:
                written[stype] = lineno

    errors.sort(key=lambda e: e.line)
    return sections, errors


def stanzas(sections):
    """Group sections into stanzas: lists of sections shown together."""
    groups = []
    for section in sections:
        if section.joins_previous and groups:
            groups[-1].append(section)
        else:
            groups.append([section])
    return groups


def preview_text(sections):
    """The lyrics as one line of text, for song previews. Skips repeats."""
    return " ".join(line for s in sections if not s.is_repeat for line in s.lines if line)


def format_lyrics(sections):
    """The text for sections; parse_lyrics reads it back.

    Takes parsed sections or Section models (anything with type, lines,
    is_repeat and joins_previous). A verse that starts a stanza is written
    without its header. There is no line break at the end, so the editor
    doesn't show an empty last line.
    """
    text = ""
    for i, s in enumerate(sections):
        if i:
            text += "\n" if s.joins_previous else "\n\n"
        untagged = s.type == "verse" and not s.joins_previous and s.lines
        text += "\n".join([*([] if untagged else [f"[{s.type}]"]), *([] if s.is_repeat else s.lines)])
    return text
