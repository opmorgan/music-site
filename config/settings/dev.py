"""Settings for local development. manage.py uses these by default."""

from .base import *  # noqa: F403

DEBUG = True
SECRET_KEY = "django-insecure-dev-only-key"
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# Emails (such as sign-up confirmations) are printed by runserver.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "lyrics@localhost"
