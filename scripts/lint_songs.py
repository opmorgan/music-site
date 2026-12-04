#!/usr/bin/env python3
"""Lint song files in content/songs/.

Checks front matter (title, date, draft, tags), lyric shortcode structure,
and duplicate choruses. Prints one line per problem as file:line: message,
then a summary. Exits 1 if there are problems, 0 otherwise.

Usage:
    python3 scripts/lint_songs.py [PATH ...]

PATH may be a song file or a directory. With no PATH, checks content/songs/.
Standard library only.
"""

import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

# Songs whose "chorus" is a repeated refrain line at the end of each verse.
# These are exempt from the duplicate-chorus rule. Use the file name without
# the .md extension.
REFRAIN_ALLOWLIST = {
    "pillow",
    "sittin-on-top-of-the-world",
    "waterbound",
    "nearer-my-god-to-thee",
    "i-wish-i-was-a-mole-in-the-ground",
    "long-time-traveller"
}

ALLOWED_TAGS = {"learn", "review", "featured"}
ALLOWED_TYPES = {"verse", "chorus", "prechorus", "postchorus"}

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = REPO_ROOT / "content" / "songs"

# Any Hugo shortcode tag: {{< name args >}}, {{</ name >}}, {{% ... %}}.
# Hugo comment syntax {{</* ... */>}} is not matched, because Hugo does not
# render it as a shortcode.
SHORTCODE_RE = re.compile(
    r"\{\{(?P<delim>[<%])\s*(?P<close>/)?\s*(?P<name>[\w-]+)(?P<args>[^{}]*?)\s*[>%]\}\}"
)
KEY_RE = re.compile(r"^(?P<key>[A-Za-z_][\w \-]*?)\s*:(?:\s+(?P<value>.*?))?\s*$")
LIST_ITEM_RE = re.compile(r"^(?P<indent>\s*)-(?:\s+(?P<value>.*?))?\s*$")


class Problems:
    def __init__(self):
        self.items = []

    def add(self, path, line, message):
        self.items.append((path, line, message))


# --------------------------------------------------------------------------
# Minimal YAML front matter reader
# --------------------------------------------------------------------------
# Handles the subset this site uses: "key: scalar", quoted scalars, empty
# values, flow lists ([a, b]), block lists ("- item"), and block scalars
# (| or >). Each value is recorded as a dict:
#   {"line": int, "kind": "scalar"|"list"|"null", "value": ..., "quoted": bool}


class FrontMatterError(Exception):
    def __init__(self, line, message):
        super().__init__(message)
        self.line = line
        self.message = message


def parse_scalar(raw, line):
    """Return (value, quoted) for a YAML scalar."""
    raw = raw.strip()
    if raw.startswith('"'):
        end = _closing_quote(raw, '"')
        if end is None:
            raise FrontMatterError(line, "unterminated double-quoted string")
        _check_trailing(raw[end + 1 :], line)
        try:
            return json.loads(raw[: end + 1]), True
        except json.JSONDecodeError:
            # YAML allows a few escapes JSON does not; fall back to raw text.
            return raw[1:end], True
    if raw.startswith("'"):
        end = _closing_quote(raw, "'")
        if end is None:
            raise FrontMatterError(line, "unterminated single-quoted string")
        _check_trailing(raw[end + 1 :], line)
        return raw[1:end].replace("''", "'"), True
    # Plain scalar: drop a trailing " # comment".
    raw = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
    return raw, False


def _closing_quote(raw, quote):
    i = 1
    while i < len(raw):
        ch = raw[i]
        if quote == '"' and ch == "\\":
            i += 2
            continue
        if ch == quote:
            if quote == "'" and raw[i + 1 : i + 2] == "'":
                i += 2
                continue
            return i
        i += 1
    return None


def _check_trailing(rest, line):
    rest = rest.strip()
    if rest and not rest.startswith("#"):
        raise FrontMatterError(line, f"unexpected text after quoted string: {rest!r}")


def parse_flow_list(raw, line):
    inner = raw.strip()[1:-1].strip()
    if not inner:
        return []
    items = []
    for part in inner.split(","):
        part = part.strip()
        if not part:
            raise FrontMatterError(line, "empty item in list")
        items.append(parse_scalar(part, line)[0])
    return items


def parse_front_matter(lines, first_line):
    """Parse front matter lines. first_line is the file line number of lines[0]."""
    data = {}
    i = 0
    while i < len(lines):
        lineno = first_line + i
        text = lines[i]
        stripped = text.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if text[0].isspace() or stripped.startswith("-"):
            raise FrontMatterError(lineno, f"unexpected line in front matter: {stripped!r}")
        m = KEY_RE.match(text)
        if not m:
            raise FrontMatterError(lineno, f"cannot parse front matter line: {stripped!r}")
        key = m.group("key").strip()
        raw = m.group("value") or ""
        if key in data:
            raise FrontMatterError(lineno, f"duplicate front matter key {key!r}")
        i += 1

        if raw.startswith("[") :
            if not re.split(r"\s+#", raw, maxsplit=1)[0].rstrip().endswith("]"):
                raise FrontMatterError(lineno, f"unterminated list for {key!r}")
            raw = re.split(r"\s+#", raw, maxsplit=1)[0].rstrip()
            data[key] = {"line": lineno, "kind": "list", "value": parse_flow_list(raw, lineno)}
        elif re.match(r"^[|>][+-]?\d*$", raw):
            # Block scalar: consume indented lines (and blank lines).
            block = []
            while i < len(lines) and (not lines[i].strip() or lines[i][0].isspace()):
                block.append(lines[i].strip())
                i += 1
            data[key] = {"line": lineno, "kind": "scalar", "value": "\n".join(block).strip(), "quoted": True}
        elif raw == "" or raw.startswith("#"):
            # Empty value: either a block list follows, or the value is null.
            items = []
            while i < len(lines):
                item = LIST_ITEM_RE.match(lines[i])
                if item:
                    if item.group("value") is None:
                        raise FrontMatterError(first_line + i, f"empty item in {key!r} list")
                    items.append(parse_scalar(item.group("value"), first_line + i)[0])
                    i += 1
                elif not lines[i].strip():
                    i += 1
                else:
                    break
            if items:
                data[key] = {"line": lineno, "kind": "list", "value": items}
            else:
                data[key] = {"line": lineno, "kind": "null", "value": None}
        else:
            value, quoted = parse_scalar(raw, lineno)
            data[key] = {"line": lineno, "kind": "scalar", "value": value, "quoted": quoted}
    return data


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------


def parse_date(value):
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    datetime.fromisoformat(text)


def check_front_matter(path, data, end_line, problems):
    title = data.get("title")
    if title is None:
        problems.add(path, end_line, "missing 'title'")
    elif title["kind"] != "scalar" or not str(title["value"]).strip():
        problems.add(path, title["line"], "'title' is empty")

    date = data.get("date")
    if date is None:
        problems.add(path, end_line, "missing 'date'")
    elif date["kind"] != "scalar" or not date["value"]:
        problems.add(path, date["line"], "'date' is empty")
    else:
        try:
            parse_date(date["value"])
        except ValueError:
            problems.add(path, date["line"], f"'date' does not parse: {date['value']!r}")

    draft = data.get("draft")
    if draft is None:
        problems.add(path, end_line, "missing 'draft'")
    elif draft["kind"] != "scalar" or draft["quoted"] or draft["value"] not in ("true", "false"):
        shown = draft["value"] if draft["kind"] == "scalar" else draft["kind"]
        problems.add(path, draft["line"], f"'draft' must be true or false, not {shown!r}")

    # tags may be absent, empty (null) or [] - Hugo treats all three as no tags.
    tags = data.get("tags")
    if tags is not None:
        if tags["kind"] == "scalar":
            problems.add(path, tags["line"], f"'tags' must be a list, not {tags['value']!r}")
        elif tags["kind"] == "list":
            for tag in tags["value"]:
                if tag not in ALLOWED_TAGS:
                    allowed = ", ".join(sorted(ALLOWED_TAGS))
                    problems.add(path, tags["line"], f"tag {tag!r} is not allowed (allowed: {allowed})")


def normalize(text):
    return " ".join(text.split())


def check_body(path, slug, body, body_start_line, problems):
    def line_at(offset):
        return body_start_line + body.count("\n", 0, offset)

    stack = []  # open lyric blocks: (type, line, end offset of opening tag)
    blocks = []  # closed lyric blocks: (type, line, inner text)

    for m in SHORTCODE_RE.finditer(body):
        if m.group("name") != "lyric":
            continue
        line = line_at(m.start())
        if m.group("close"):
            if m.group("args").strip():
                problems.add(path, line, "closing {{< /lyric >}} takes no arguments")
            if not stack:
                problems.add(path, line, "{{< /lyric >}} without a matching opening tag")
                continue
            btype, bline, bstart = stack.pop()
            blocks.append((btype, bline, body[bstart : m.start()]))
            continue

        args = m.group("args").split()
        btype = args[0].strip("\"'") if args else ""
        if not btype:
            problems.add(path, line, "lyric block has no TYPE (expected one of: "
                         + ", ".join(sorted(ALLOWED_TYPES)) + ")")
        elif btype not in ALLOWED_TYPES:
            problems.add(path, line, f"unknown lyric TYPE {btype!r} (expected one of: "
                         + ", ".join(sorted(ALLOWED_TYPES)) + ")")
        if len(args) > 1:
            problems.add(path, line, f"lyric block takes one argument, got {len(args)}")
        if stack:
            problems.add(path, line, f"lyric block nested inside the block opened at line {stack[-1][1]}")
        stack.append((btype, line, m.end()))

    for btype, bline, _ in stack:
        problems.add(path, bline, "lyric block is never closed with {{< /lyric >}}")

    for btype, bline, inner in blocks:
        # Strip any nested shortcode tags before testing for emptiness.
        if not SHORTCODE_RE.sub("", inner).strip():
            problems.add(path, bline, "lyric block is empty")

    # Duplicate-chorus rule. Repeat notes such as "(x3)" are left alone.
    if slug in REFRAIN_ALLOWLIST:
        return
    seen = {}
    for btype, bline, inner in sorted(blocks, key=lambda b: b[1]):
        if btype != "chorus":
            continue
        key = normalize(inner)
        if not key:
            continue
        if key in seen:
            problems.add(path, bline, f"chorus repeats the chorus at line {seen[key]}; "
                         "write each chorus once (or add the song to REFRAIN_ALLOWLIST)")
        else:
            seen[key] = bline


def lint_file(file_path, display, problems):
    try:
        text = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        problems.add(display, 1, f"cannot read file: {exc}")
        return

    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        if lines and lines[0].strip() == "+++":
            problems.add(display, 1, "TOML front matter is not supported; use YAML (---)")
        else:
            problems.add(display, 1, "missing YAML front matter (file must start with ---)")
        return
    try:
        end = next(i for i in range(1, len(lines)) if lines[i].strip() == "---")
    except StopIteration:
        problems.add(display, 1, "front matter is never closed with ---")
        return

    try:
        data = parse_front_matter(lines[1:end], first_line=2)
    except FrontMatterError as exc:
        problems.add(display, exc.line, exc.message)
        data = None
    if data is not None:
        check_front_matter(display, data, end + 1, problems)

    body = "\n".join(lines[end + 1 :])
    check_body(display, file_path.stem, body, end + 2, problems)


def collect_files(args):
    targets = [Path(a) for a in args] or [DEFAULT_DIR]
    files = []
    for target in targets:
        if target.is_dir():
            files.extend(sorted(target.glob("*.md")))
        elif target.is_file():
            files.append(target)
        else:
            print(f"lint_songs: no such file or directory: {target}", file=sys.stderr)
            sys.exit(2)
    return [f for f in files if f.name != "_index.md"]


def display_path(path):
    try:
        rel = os.path.relpath(path.resolve(), Path.cwd())
    except ValueError:
        return str(path)
    return str(path) if rel.startswith("..") else rel


def main(argv):
    files = collect_files(argv)
    problems = Problems()
    for f in files:
        lint_file(f, display_path(f), problems)

    for path, line, message in problems.items:
        print(f"{path}:{line}: {message}")

    count = len(problems.items)
    bad_files = len({p for p, _, _ in problems.items})
    noun = "problem" if count == 1 else "problems"
    print(f"{count} {noun} in {bad_files} of {len(files)} song files")
    return 1 if count else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
