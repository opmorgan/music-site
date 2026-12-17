"""Settings for local development. manage.py uses these by default."""

import sys

from .base import *  # noqa: F403

DEBUG = True
SECRET_KEY = "django-insecure-dev-only-key"
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

# Emails (such as sign-up confirmations) are printed by runserver.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
DEFAULT_FROM_EMAIL = "lyrics@localhost"

# Tests make many users. The real password hasher is slow on purpose, so
# tests use a fast one.
if sys.argv[1:2] == ["test"]:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
