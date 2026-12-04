from django.conf import settings
from django.core.checks import Warning, register


@register()
def search_index_built(app_configs, **kwargs):
    if (settings.PAGEFIND_DIR / "pagefind-entry.json").exists():
        return []
    return [Warning(
        "The search index has not been built, so the search box will not work.",
        hint="Run: uv run python manage.py build_search_index",
        id="songs.W001",
    )]
