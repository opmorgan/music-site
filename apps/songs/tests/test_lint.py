import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

LINT = settings.BASE_DIR / "scripts" / "lint_songs.py"


def lint(*args, cwd=None):
    return subprocess.run([sys.executable, str(LINT), *args], capture_output=True, text=True, cwd=cwd)


class LintSongsTests(SimpleTestCase):
    def test_the_real_songs_pass(self):
        result = lint()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertRegex(result.stdout, r"^0 problems in 0 of \d+ song files\n$")

    def test_reports_each_problem_with_its_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "bad.md").write_text('---\ntitle: "Bad"\ndate: 2026-01-01\ntags: [bogus]\n---\n\n[bridge]\nx\n')
            result = lint("bad.md", cwd=tmp)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), [
            "bad.md:4: tag 'bogus' has no content/tags/bogus/_index.md",
            "bad.md:7: unknown section type [bridge] (expected one of: verse, chorus, prechorus, postchorus, refrain)",
            "2 problems in 1 of 1 song files",
        ])
