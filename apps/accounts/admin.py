from collections import Counter

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from apps.songs.models import LyricVersion, Song
from apps.songs.search import reset_private_index

from .models import User
from .views import delete_users


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if "is_superuser" in form.changed_data:
            # Superusers can search everyone's private songs.
            reset_private_index(obj.pk)

    # Users are deleted as Delete account deletes them (delete_users), with
    # their songs and versions, which on their own would stop it
    # (on_delete=PROTECT).

    def get_deleted_objects(self, objs, request):
        """The confirmation page lists the users' songs and versions with
        them, as what goes, not as what stops it."""
        objs = list(objs)
        songs = Song.objects.filter(owner__in=objs)
        versions = LyricVersion.objects.filter(owner__in=objs).exclude(song__in=songs)
        to_delete, model_count, perms_needed = [], Counter(), set()
        for group in (objs, songs, versions):  # one model at a time
            these, counts, perms, _ = super().get_deleted_objects(group, request)
            to_delete += these
            model_count.update(counts)
            perms_needed |= perms
        return to_delete, dict(model_count), perms_needed, []

    def delete_model(self, request, obj):
        delete_users([obj])

    def delete_queryset(self, request, queryset):
        delete_users(queryset)
