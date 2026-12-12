from django.contrib import admin
from django.urls import include, path

from apps.songbooks import views as songbook_views
from apps.songs import views as song_views
from apps.songs.search import serve_index, serve_private_index

# The public URLs match the old Hugo site, so existing links keep working.
urlpatterns = [
    path("", song_views.home, name="home"),
    path("songs/", song_views.song_list, name="song_list"),
    path("songs/new/", song_views.song_edit, name="song_new"),
    path("songs/<slug:slug>/", song_views.song_detail, name="song_detail"),
    path("songs/<slug:slug>/edit/", song_views.song_edit, name="song_edit"),
    path("songs/<slug:slug>/collections/", song_views.song_collections, name="song_collections"),
    path("songs/<slug:slug>/versions/<int:version_id>/", song_views.song_detail, name="version_detail"),
    path("songs/<slug:slug>/versions/<int:version_id>/edit/", song_views.song_edit, name="version_edit"),
    path("tags/", songbook_views.collection_list, name="collection_list"),
    path("tags/<slug:slug>/", songbook_views.collection_detail, name="collection_detail"),
    path("pagefind/<path:path>", serve_index, name="pagefind"),
    path("pagefind-private/<path:path>", serve_private_index, name="pagefind_private"),
    path("accounts/", include("allauth.urls")),
    path("admin/", admin.site.urls),
]
