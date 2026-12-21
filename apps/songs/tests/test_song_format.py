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
    return [(s.type, s.joins_previous, len(s.lines)) for s in sections]


class ParseLyricsTests(SimpleTestCase):
    def test_headers_join_the_stanza_above(self):
        sections = parse_lyrics(PILLOW)
        self.assertEqual(shape(sections), [
            ("", False, 2),
            ("refrain", True, 2),
            ("chorus", False, 1),
            ("", False, 1),
            ("chorus", True, 0),
        ])
        self.assertEqual([len(group) for group in stanzas(sections)], [2, 1, 2])

    def test_a_blank_line_ends_a_section(self):
        sections = parse_lyrics("\n\n[chorus]\nA\nB\n\n\nC\n\n")
        self.assertEqual(shape(sections), [("chorus", False, 2), ("", False, 1)])

    def test_a_label_can_be_anything_but_blank(self):
        sections = parse_lyrics("[Guitar solo 2]\nA\n\n[ é! ]\nB\n\n[]\n[ ]\n[x] C")
        self.assertEqual([(s.type, s.lines) for s in sections],
                         [("Guitar solo 2", ["A"]), ("é!", ["B"]), ("", ["[]", "[ ]", "[x] C"])])

    def test_spaces_around_lines_and_blank_lines_at_the_end_are_trimmed(self):
        sections = parse_lyrics("A  \n\tB \t\n[refrain] \nC \n  \n\n")
        self.assertEqual([s.lines for s in sections], [["A", "B"], ["C"]])
        self.assertEqual(format_lyrics(sections), "A\nB\n[refrain]\nC")

    def test_a_comment_line_does_not_end_a_stanza(self):
        self.assertEqual([s.lines for s in parse_lyrics("A\n<!-- note -->\nB\n")], [["A", "B"]])

    def test_comments_are_ignored(self):
        self.assertEqual(parse_lyrics("\n<!-- not\ncopied -->\n"), [])

    def test_preview_text_skips_repeats(self):
        text = preview_text(parse_lyrics(PILLOW))
        self.assertTrue(text.startswith("Send me the pillow that you dream on Don't you know"))
        self.assertEqual(text.count("Each night"), 1)


class StanzasTests(SimpleTestCase):
    def shown(self, text):
        return [s["lines"] for group in stanzas(parse_lyrics(text)) for s in group]

    def test_an_empty_section_copies_the_first_one_with_its_label(self):
        for label in ("chorus", "refrain", "verse", "a"):
            with self.subTest(label=label):
                self.assertEqual(
                    self.shown(f"[{label}]\nOne\nTwo\n\n[b]\nB\n\n[{label}]\nOther\n\n[{label.upper()}]"),
                    [["One", "Two"], ["B"], ["Other"], ["One", "Two"]])

    def test_an_empty_section_can_come_before_the_one_it_copies(self):
        self.assertEqual(self.shown("[chorus]\n\n[chorus]\nC"), [["C"], ["C"]])

    def test_a_stanza_with_no_label_is_not_a_verse(self):
        self.assertEqual(self.shown("Intro\n\n[verse]\nV\n\n[verse]"), [["Intro"], ["V"], ["V"]])

    def test_an_empty_section_with_nothing_to_copy_shows_its_label(self):
        self.assertEqual(self.shown("[Instrumental]"), [["Instrumental"]])

    def test_only_choruses_and_refrains_are_set_off(self):
        sections = parse_lyrics("A\n[Chorus]\nB\n[REFRAIN]\nC\n[verse]\nD\n[prechorus]\nE\n[Post-Chorus 2]\nF\n[refrains]\nG")
        self.assertEqual([s["is_set_off"] for s in stanzas(sections)[0]],
                         [False, True, True, False, True, True, False])


class FormatLyricsTests(SimpleTestCase):
    def test_reads_back_the_same(self):
        for text in (PILLOW.strip(), "[Verse]\nV\n\n[verse]", "[refrain]\nR\n[verse]\nV", ""):
            with self.subTest(text=text):
                self.assertEqual(format_lyrics(parse_lyrics(text)), text)
