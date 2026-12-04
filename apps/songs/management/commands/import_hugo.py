from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.songs.importer import ContentError, import_content


class Command(BaseCommand):
    help = (
        "Sync songs and collections from the markdown in content/. Safe to run again. "
        "Writes nothing if any file has a problem."
    )

    def add_arguments(self, parser):
        parser.add_argument("--content-dir", type=Path, default=settings.CONTENT_DIR)
        parser.add_argument("--owner", default=settings.IMPORT_OWNER_USERNAME,
                            help="Username that owns the imported songs (created if missing).")

    def handle(self, *args, content_dir, owner, **options):
        try:
            result = import_content(content_dir.resolve(), owner, settings.BASE_DIR)
        except ContentError as exc:
            for problem in exc.problems:
                self.stderr.write(problem)
            raise CommandError(f"{len(exc.problems)} problem(s); nothing was imported")

        for label, slugs in (("created", result.created), ("updated", result.updated),
                             ("deleted", result.deleted)):
            for slug in slugs:
                self.stdout.write(f"{label}: {slug}")
        self.stdout.write(self.style.SUCCESS(
            f"{len(result.created)} created, {len(result.updated)} updated, "
            f"{len(result.unchanged)} unchanged, {len(result.deleted)} deleted; "
            f"collections changed: {', '.join(result.collections_changed) or 'none'}"
        ))
