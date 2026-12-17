from django.test import SimpleTestCase

from apps.songs.song_format import format_lyrics, parse_lyrics, preview_text, stanzas

PILLOW = """
Send me the pillow that you dream on
Don't you know that I still care for you?
[refrain]
Send me the pillow that you dream on
So darling, I can dream on it, too

[chorus]
Each night while I'm sleeping oh, so lonely

Another verse
[chorus]
"""


def shape(sections):
    return [(s.type, s.is_repeat, s.joins_previous, len(s.lines)) for s in sections]


class ParseLyricsTests(SimpleTestCase):
    def test_untagged_stanzas_are_verses_and_headers_join_the_stanza_above(self):
        sections, errors = parse_lyrics(PILLOW)
        self.assertEqual(errors, [])
        self.assertEqual(shape(sections), [
            ("verse", False, False, 2),
            ("refrain", False, True, 2),
            ("chorus", False, False, 1),
            ("verse", False, False, 1),
            ("chorus", True, True, 0),
        ])
        self.assertEqual([len(group) for group in stanzas(sections)], [2, 1, 2])

    def test_a_blank_line_ends_a_section(self):
        sections, _ = parse_lyrics("\n\n[chorus]\nA\nB\n\n\nC\n\n")
        self.assertEqual(shape(sections), [("chorus", False, False, 2), ("verse", False, False, 1)])

    def test_spaces_around_lines_and_blank_lines_at_the_end_are_trimmed(self):
        sections, _ = parse_lyrics("A  \n\tB \t\n[refrain] \nC \n  \n\n")
        self.assertEqual([s.lines for s in sections], [["A", "B"], ["C"]])
        self.assertEqual(format_lyrics(sections), "A\nB\n[refrain]\nC")

    def test_a_comment_line_does_not_end_a_stanza(self):
        sections, _ = parse_lyrics("A\n<!-- note -->\nB\n")
        self.assertEqual([s.lines for s in sections], [["A", "B"]])

    def test_comments_are_ignored_and_line_numbers_kept(self):
        sections, errors = parse_lyrics("<!-- one\ntwo -->\n[verse]\n", first_line=10)
        self.assertEqual([(e.line, e.message) for e in errors], [(12, "[verse] is empty")])

    def test_comment_only_body_is_valid(self):
        self.assertEqual(parse_lyrics("\n<!-- not copied -->\n"), ([], []))

    def test_errors(self):
        text = "\n".join([
            "a verse",       # 1 fine: an untagged verse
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
        self.assertEqual([e.line for e in errors], [2, 3, 7, 9, 10])
        self.assertIn("repeat comes before", errors[0].message)
        self.assertIn("unknown section type [Chorus]", errors[1].message)
        self.assertIn("written out again", errors[2].message)

    def test_refrain_can_repeat_with_different_words(self):
        _, errors = parse_lyrics("[refrain]\nAnd now\n[verse]\nv\n[refrain]\nBut now\n")
        self.assertEqual(errors, [])

    def test_preview_text_skips_repeats(self):
        sections, _ = parse_lyrics(PILLOW)
        self.assertTrue(preview_text(sections).startswith(
            "Send me the pillow that you dream on Don't you know"))
        self.assertEqual(preview_text(sections).count("Each night"), 1)


class FormatLyricsTests(SimpleTestCase):
    def test_formats_sections_and_reads_back_the_same(self):
        sections, _ = parse_lyrics(PILLOW)
        text = format_lyrics(sections)
        self.assertEqual(text, PILLOW.strip())
        again, errors = parse_lyrics(text)
        self.assertEqual(errors, [])
        self.assertEqual(shape(again), shape(sections))

    def test_a_verse_after_another_section_in_a_stanza_keeps_its_header(self):
        text = "[refrain]\nR\n[verse]\nV"
        self.assertEqual(format_lyrics(parse_lyrics(text)[0]), text)

    def test_no_sections_is_empty(self):
        self.assertEqual(format_lyrics([]), "")
