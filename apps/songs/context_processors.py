from django.conf import settings
from django.db.models import Max
from django.urls import reverse

from apps.songbooks.models import Collection

from .models import Song, Visibility
from .search import private_index_dir


def site(request):
    """The site title, the main menu and the footer's "Last updated" date."""
    path = request.path
    match = request.resolver_match
    if match and match.url_name == "user_collection":
        # Under its owner's profile, but in the menu, under Collections.
        path = reverse("collection_detail", args=[match.kwargs["slug"]])
    menu = []
    for name, url_name, args, signed_in_only in settings.MAIN_MENU:
        if signed_in_only and not request.user.is_authenticated:
            continue
        url = reverse(url_name, args=args)
        # Like Hugo: "active" on the item's own page, "ancestor" on pages below it
        # (for example, Browse on a song page).
        state = ""
        if path == url:
            state = "active"
        elif url != "/" and path.startswith(url):
            state = "ancestor"
        # Collections opens a menu of the user's collections (header.html).
        menu.append({"name": name, "url": url, "state": state, "menu": url_name == "collection_list"})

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
        # In the Collections menu: the user's own, in the order Manage
        # collections gives them, then those shared with them, by name.
        "menu_collections": request.user.collections.select_related("owner")
        if request.user.is_authenticated else [],
        "menu_shared_collections": Collection.objects.shared_with(request.user).select_related("owner")
        .order_by("name") if request.user.is_authenticated else [],
        # Beside Invitations, in the account menu.
        "pending_invitations": request.user.shares.pending().count() if request.user.is_authenticated else 0,
        "last_updated": max(dates) if dates else None,
    }
