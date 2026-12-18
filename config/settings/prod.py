"""Settings for the server, behind nginx. The WSGI app uses these by default.

Required environment variables (set them in the systemd unit's
EnvironmentFile):
    DJANGO_SECRET_KEY      a long random string
    DJANGO_ALLOWED_HOSTS   comma-separated host names, e.g. lyrics.example.com
    DJANGO_EMAIL_HOST      SMTP server for sign-up and password emails
    DJANGO_EMAIL_USER      its login
    DJANGO_EMAIL_PASSWORD  its password
    DJANGO_EMAIL_FROM      the From address, e.g. lyrics@example.com
Optional:
    DJANGO_DB_PATH         path to the SQLite file (default: db.sqlite3 in the repo)
    DJANGO_EMAIL_PORT      default 587 (STARTTLS)
"""

import os

from .base import *  # noqa: F403
from .base import DATABASES

DEBUG = False
SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
ALLOWED_HOSTS = [h.strip() for h in os.environ["DJANGO_ALLOWED_HOSTS"].split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [f"https://{h}" for h in ALLOWED_HOSTS]

if "DJANGO_DB_PATH" in os.environ:
    DATABASES["default"]["NAME"] = os.environ["DJANGO_DB_PATH"]

EMAIL_HOST = os.environ["DJANGO_EMAIL_HOST"]
EMAIL_PORT = int(os.environ.get("DJANGO_EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ["DJANGO_EMAIL_USER"]
EMAIL_HOST_PASSWORD = os.environ["DJANGO_EMAIL_PASSWORD"]
EMAIL_USE_TLS = True
DEFAULT_FROM_EMAIL = SERVER_EMAIL = os.environ["DJANGO_EMAIL_FROM"]

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    # Fingerprinted, compressed file names, like Hugo's `fingerprint`.
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# Send warnings and errors (with tracebacks) to stderr, which systemd puts
# in the journal: `journalctl -u lyrics`. Django's default sends them
# nowhere when DEBUG is off.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"stderr": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["stderr"], "level": "WARNING"},
}

# nginx terminates TLS and sets X-Forwarded-Proto.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# nginx adds the visitor's address to the end of X-Forwarded-For. allauth
# limits sign-ins, sign-ups and password resets by address; without this, all
# visitors share nginx's.
ALLAUTH_TRUSTED_PROXY_COUNT = 1
# nginx redirects http to https (certbot sets that up), so Django doesn't
# need to (W008). HSTS (W004) can be turned on later, in nginx or here,
# once https has been solid for a while: browsers remember it.
SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
