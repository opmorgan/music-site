from django.contrib import admin
from django.urls import include, path

from apps.accounts import views as account_views
from apps.songbooks import sharing
from apps.songbooks import views as songbook_views
from apps.songs import views as song_views
from apps.songs.search import serve_index, serve_private_index

# The public URLs match the old Hugo site, so existing links keep working.
urlpatterns = [
    path("", song_views.home, name="home"),
    path("songs/", song_views.song_list, name="song_list"),
    path("songs/new/", song_views.song_edit, name="song_new"),
    path("songs/public/", song_views.public_song_list, name="public_song_list"),
    path("songs/recent/", song_views.recent_song_list, name="recent_song_list"),
    path("songs/all.json", song_views.song_index, name="song_index"),
    path("songs/<slug:slug>/", song_views.song_detail, name="song_detail"),
    path("songs/<slug:slug>/edit/", song_views.song_edit, name="song_edit"),
    path("songs/<slug:slug>/delete/", song_views.song_delete, name="song_delete"),
    path("songs/<slug:slug>/collections/", song_views.song_collections, name="song_collections"),
    path("songs/<slug:slug>/sharing/", sharing.song_sharing, name="song_sharing"),
    path("songs/<slug:slug>/versions/<int:version_id>/", song_views.song_detail, name="version_detail"),
    path("songs/<slug:slug>/versions/<int:version_id>/edit/", song_views.song_edit, name="version_edit"),
    path("songs/<slug:slug>/versions/<int:version_id>/delete/", song_views.song_delete, name="version_delete"),
    path("tags/", songbook_views.collection_list, name="collection_list"),
    path("tags/new/", songbook_views.collection_edit, name="collection_new"),
    path("tags/manage/", songbook_views.collection_manage, name="collection_manage"),
    path("tags/<slug:slug>/", songbook_views.collection_detail, name="collection_detail"),
    path("tags/<int:pk>/edit/", songbook_views.collection_edit, name="collection_edit"),
    path("tags/<int:pk>/songs/", songbook_views.collection_songs, name="collection_songs"),
    path("tags/<int:pk>/delete/", songbook_views.collection_delete, name="collection_delete"),
    path("tags/<int:pk>/sharing/", sharing.collection_sharing, name="collection_sharing"),
    path("sharing/users/", sharing.user_search, name="user_search"),
    path("pagefind/<path:path>", serve_index, name="pagefind"),
    path("pagefind-private/<path:path>", serve_private_index, name="pagefind_private"),
    path("users/<str:username>/", account_views.profile, name="profile"),
    path("users/<str:username>/songs/", song_views.user_songs, name="user_songs"),
    path("users/<str:username>/tags/<slug:slug>/", songbook_views.user_collection, name="user_collection"),
    path("accounts/", account_views.account, name="account"),
    path("accounts/invitations/", sharing.invitations, name="invitations"),
    path("accounts/delete/", account_views.delete_account, name="delete_account"),
    path("accounts/", include("allauth.urls")),
    path("admin/", admin.site.urls),
]
