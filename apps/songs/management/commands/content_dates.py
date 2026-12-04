import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.songs.importer import git_author_dates


class Command(BaseCommand):
    help = (
        "Write each content file's last-commit date to a JSON file, so import_hugo "
        "can date songs on a server that has no git history."
    )
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("output", type=Path)
        parser.add_argument("--content-dir", type=Path, default=settings.CONTENT_DIR)

    def handle(self, *args, output, content_dir, **options):
        dates = git_author_dates(content_dir.resolve(), settings.BASE_DIR)
        if not dates:
            raise CommandError("git found no history for the content")
        output.write_text(
            json.dumps({p: d.isoformat() for p, d in sorted(dates.items())}, indent=1) + "\n",
            encoding="utf-8",
        )
        self.stdout.write(f"{len(dates)} dates written to {output}")
