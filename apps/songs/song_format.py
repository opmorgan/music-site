"""Parse the lyrics body of a song file.

Format:

    [verse]
    First line
    Second line

    [chorus]
    Chorus line

    [verse]
    ...

    [chorus]

A line that holds only [type] starts a section. The section runs until the
next header. Blank lines at the start and end of a section are dropped;
blank lines inside a section are kept.

Rules:
- Types: verse, chorus, prechorus, postchorus, refrain.
- chorus, prechorus and postchorus are written out at most once per song.
  A header with no lines under it repeats the written-out section. The
  repeat must come after it.
- refrain is written out each time (its words can change). It cannot be
  empty.
- verse cannot be empty.
- Text before the first header is an error. HTML comments are ignored.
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
    line: int  # line number of the header
    lines: list = field(default_factory=list)
    is_repeat: bool = False


@dataclass
class LyricsError:
    line: int
    message: str


def _blank_out_comments(text):
    """Replace HTML comments with spaces and newlines, so line numbers stay correct."""
    return COMMENT_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), text)


def _trim_blank_lines(lines):
    start, end = 0, len(lines)
    while start < end and not lines[start]:
        start += 1
    while end > start and not lines[end - 1]:
        end -= 1
    return lines[start:end]


def parse_lyrics(text, first_line=1):
    """Return (sections, errors) for a lyrics body.

    first_line is the file line number of the first line of text. Sections
    with errors are still returned where possible, so callers can show
    every problem at once.
    """
    errors = []
    raw_sections = []  # (type, header line, body lines)
    current = None

    for offset, raw in enumerate(_blank_out_comments(text).split("\n")):
        lineno = first_line + offset
        line = raw.strip()
        header = HEADER_RE.match(line)
        if header:
            stype = header.group("type")
            if stype not in SECTION_TYPES:
                errors.append(LyricsError(lineno, f"unknown section type [{stype}] "
                                          f"(expected one of: {', '.join(SECTION_TYPES)})"))
            current = (stype, lineno, [])
            raw_sections.append(current)
        elif current is not None:
            current[2].append(line)
        elif line:
            errors.append(LyricsError(lineno, "lyrics before the first [section] header"))

    sections = []
    written = {}  # type -> header line of the written-out section
    for stype, lineno, body in raw_sections:
        lines = _trim_blank_lines(body)
        section = Section(type=stype, line=lineno, lines=lines)
        if stype not in SECTION_TYPES:
            sections.append(section)
            continue
        if not lines:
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
        sections.append(section)

    return sections, errors


def preview_text(sections):
    """The lyrics as one line of text, for song previews. Skips repeats."""
    return " ".join(line for s in sections if not s.is_repeat for line in s.lines if line)


def format_lyrics(sections):
    """The bracket-format text for sections; parse_lyrics reads it back.

    Takes parsed sections or Section models (anything with type, lines and
    is_repeat).
    """
    return "\n\n".join(
        "\n".join([f"[{s.type}]", *([] if s.is_repeat else s.lines)]) for s in sections
    ) + ("\n" if sections else "")
