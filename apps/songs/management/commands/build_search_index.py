from django.conf import settings
from django.core.management.base import BaseCommand

from apps.songs.search import build_index, build_private_indexes


class Command(BaseCommand):
    help = "Build the Pagefind search indexes: the public one, and each user's private one."
    # Skip the system checks: one of them warns that the index is not built yet.
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument(
            "--private-for", type=int, nargs="*", metavar="USER_ID",
            help="Rebuild only these users' private indexes (and every superuser's), not everyone's.",
        )

    def handle(self, *args, **options):
        count = build_index(settings.PAGEFIND_DIR)
        self.stdout.write(self.style.SUCCESS(f"Indexed {count} pages into {settings.PAGEFIND_DIR}"))
        counts = build_private_indexes(options["private_for"])
        self.stdout.write(self.style.SUCCESS(
            f"Indexed {sum(counts.values())} pages into {len(counts)} private indexes in {settings.PAGEFIND_PRIVATE_DIR}"
        ))
