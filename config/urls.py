from django.contrib import admin
from django.urls import path

from apps.songbooks import views as songbook_views
from apps.songs import views as song_views
from apps.songs.search import serve_index

# The public URLs match the old Hugo site, so existing links keep working.
urlpatterns = [
    path("", song_views.home, name="home"),
    path("songs/", song_views.song_list, name="song_list"),
    path("songs/<slug:slug>/", song_views.song_detail, name="song_detail"),
    path("tags/", songbook_views.collection_list, name="collection_list"),
    path("tags/<slug:slug>/", songbook_views.collection_detail, name="collection_detail"),
    path("pagefind/<path:path>", serve_index, name="pagefind"),
    path("admin/", admin.site.urls),
]
