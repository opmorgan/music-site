from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.songs.importer import ContentError, import_content, read_dates_file


class Command(BaseCommand):
    help = (
        "Sync songs and collections from the markdown in content/. Safe to run again. "
        "Writes nothing if any file has a problem."
    )

    def add_arguments(self, parser):
        parser.add_argument("--content-dir", type=Path, default=settings.CONTENT_DIR)
        parser.add_argument("--owner", default=settings.IMPORT_OWNER_USERNAME,
                            help="Username that owns the imported songs (created if missing).")
        parser.add_argument("--dates-file", type=Path,
                            help="Last-changed dates written by content_dates, for a copy of "
                                 "the site without its git history. Default: "
                                 "settings.CONTENT_DATES_FILE if it exists, else git.")

    def handle(self, *args, content_dir, owner, dates_file, **options):
        if dates_file is None and settings.CONTENT_DATES_FILE.exists():
            dates_file = settings.CONTENT_DATES_FILE
        dates = read_dates_file(dates_file) if dates_file else None
        try:
            result = import_content(content_dir.resolve(), owner, settings.BASE_DIR, dates)
        except ContentError as exc:
            for problem in exc.problems:
                self.stderr.write(problem)
            raise CommandError(f"{len(exc.problems)} problem(s); nothing was imported")

        for label, slugs in (("created", result.created), ("deleted", result.deleted)):
            for slug in slugs:
                self.stdout.write(f"{label}: {slug}")
        self.stdout.write(self.style.SUCCESS(
            f"{len(result.created)} created, {len(result.updated)} updated, "
            f"{len(result.deleted)} deleted; collections: {', '.join(result.collections) or 'none'}"
        ))
