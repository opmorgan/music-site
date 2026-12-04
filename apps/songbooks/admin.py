from django.contrib import admin

from .models import Collection, CollectionItem


class CollectionItemInline(admin.TabularInline):
    model = CollectionItem
    fields = ["order", "song", "version"]
    autocomplete_fields = ["song"]
    extra = 0


@admin.register(Collection)
class CollectionAdmin(admin.ModelAdmin):
    list_display = ["name", "slug", "owner", "visibility", "updated_at"]
    list_filter = ["visibility", "owner"]
    prepopulated_fields = {"slug": ["name"]}
    inlines = [CollectionItemInline]
