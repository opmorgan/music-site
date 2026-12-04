from django.apps import AppConfig


class SongsConfig(AppConfig):
    name = 'apps.songs'

    def ready(self):
        from . import checks  # noqa: F401  (registers the system checks)
