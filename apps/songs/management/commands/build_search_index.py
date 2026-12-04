from django.conf import settings
from django.core.management.base import BaseCommand

from apps.songs.search import build_index


class Command(BaseCommand):
    help = "Build the Pagefind search index from the public song pages. Run it after import_hugo."
    # Skip the system checks: one of them warns that the index is not built yet.
    requires_system_checks = []

    def handle(self, *args, **options):
        count = build_index(settings.PAGEFIND_DIR)
        self.stdout.write(self.style.SUCCESS(f"Indexed {count} pages into {settings.PAGEFIND_DIR}"))
