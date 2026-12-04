from django.test import SimpleTestCase

from apps.songs.song_format import format_lyrics, parse_lyrics, preview_text

PILLOW = """
[verse]
Send me the pillow that you dream on
Don't you know that I still care for you?

[chorus]
Send me the pillow that you dream on
So darling, I can dream on it, too

[verse]
Each night while I'm sleeping oh, so lonely

[chorus]
"""


class ParseLyricsTests(SimpleTestCase):
    def test_sections_and_repeats(self):
        sections, errors = parse_lyrics(PILLOW)
        self.assertEqual(errors, [])
        self.assertEqual(
            [(s.type, s.is_repeat, len(s.lines)) for s in sections],
            [("verse", False, 2), ("chorus", False, 2), ("verse", False, 1), ("chorus", True, 0)],
        )

    def test_blank_lines_inside_a_section_are_kept(self):
        sections, _ = parse_lyrics("[verse]\n\nA\n\nB\n\n\n[chorus]\nC\n")
        self.assertEqual(sections[0].lines, ["A", "", "B"])

    def test_comments_are_ignored_and_line_numbers_kept(self):
        sections, errors = parse_lyrics("<!-- one\ntwo -->\n[verse]\n", first_line=10)
        self.assertEqual([(e.line, e.message) for e in errors], [(12, "[verse] is empty")])

    def test_comment_only_body_is_valid(self):
        self.assertEqual(parse_lyrics("\n<!-- not copied -->\n"), ([], []))

    def test_errors(self):
        text = "\n".join([
            "stray",         # 1
            "[chorus]",      # 2 repeat before written
            "[Chorus]",      # 3 unknown type
            "x",             # 4
            "[chorus]",      # 5
            "written",       # 6
            "[chorus]",      # 7
            "again",         # 8 written twice
            "[refrain]",     # 9 empty refrain
            "[verse]",       # 10 empty verse
        ])
        _, errors = parse_lyrics(text)
        self.assertEqual([e.line for e in errors], [1, 3, 2, 7, 9, 10])
        self.assertIn("lyrics before the first", errors[0].message)
        self.assertIn("unknown section type [Chorus]", errors[1].message)
        self.assertIn("repeat comes before", errors[2].message)
        self.assertIn("written out again", errors[3].message)

    def test_refrain_can_repeat_with_different_words(self):
        _, errors = parse_lyrics("[refrain]\nAnd now\n[verse]\nv\n[refrain]\nBut now\n")
        self.assertEqual(errors, [])

    def test_preview_text_skips_repeats(self):
        sections, _ = parse_lyrics(PILLOW)
        self.assertTrue(preview_text(sections).startswith(
            "Send me the pillow that you dream on Don't you know"))
        self.assertEqual(preview_text(sections).count("So darling"), 1)


class FormatLyricsTests(SimpleTestCase):
    def test_formats_sections_and_reads_back_the_same(self):
        sections, _ = parse_lyrics(PILLOW)
        text = format_lyrics(sections)
        self.assertEqual(text, PILLOW.lstrip("\n"))
        again, errors = parse_lyrics(text)
        self.assertEqual(errors, [])
        self.assertEqual([(s.type, s.lines, s.is_repeat) for s in again],
                         [(s.type, s.lines, s.is_repeat) for s in sections])

    def test_no_sections_is_empty(self):
        self.assertEqual(format_lyrics([]), "")
