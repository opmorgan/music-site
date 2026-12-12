from django.conf import settings
from django.db.models import Max
from django.urls import reverse

from apps.songbooks.models import Collection

from .models import Song, Visibility
from .search import private_index_dir


def site(request):
    """The site title, the main menu and the footer's "Last updated" date."""
    menu = []
    for name, url_name, args, signed_in_only in settings.MAIN_MENU:
        if signed_in_only and not request.user.is_authenticated:
            continue
        url = reverse(url_name, args=args)
        # Like Hugo: "active" on the item's own page, "ancestor" on pages below it
        # (for example, Browse on a song page).
        state = ""
        if request.path == url:
            state = "active"
        elif url != "/" and request.path.startswith(url):
            state = "ancestor"
        menu.append({"name": name, "url": url, "state": state})

    dates = [
        Song.objects.public().aggregate(d=Max("updated_at"))["d"],
        Collection.objects.filter(visibility=Visibility.PUBLIC).aggregate(d=Max("updated_at"))["d"],
    ]
    dates = [d for d in dates if d]
    return {
        # Whether the search box should merge in the user's private index.
        "private_search_index": request.user.is_authenticated
        and (private_index_dir(request.user.pk) / "pagefind-entry.json").exists(),
        "site_title": settings.SITE_TITLE,
        "main_menu": menu,
        "last_updated": max(dates) if dates else None,
    }
