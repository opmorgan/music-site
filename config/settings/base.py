"""Settings shared by dev and prod. See dev.py and prod.py for the rest."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "apps.accounts",
    "apps.songs",
    "apps.songbooks",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.songs.context_processors.site",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

AUTH_USER_MODEL = "accounts.User"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {
            # WAL lets readers and a writer work at the same time.
            "init_command": "PRAGMA journal_mode=WAL;",
            "transaction_mode": "IMMEDIATE",
        },
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Static files. While the Hugo site still exists, Django serves the CSS,
# fonts and favicon straight from the Hugo folders, so each file has one
# copy. Move them into static/ when the Hugo files are removed.
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [
    ("css", BASE_DIR / "themes" / "music" / "assets" / "css"),  # main.css
    ("css", BASE_DIR / "assets" / "css"),  # lyrics.css
    ("fonts", BASE_DIR / "static" / "fonts"),
    ("pagefind", BASE_DIR / "build" / "pagefind"),
]
# Files served from the site root, such as /favicon.ico.
WHITENOISE_ROOT = BASE_DIR / "themes" / "music" / "static"

SITE_TITLE = "Lyrics"

# Main menu: (name, URL name, URL args).
MAIN_MENU = [
    ("Browse", "song_list", []),
    ("Learn", "collection_detail", ["learn"]),
    ("Review", "collection_detail", ["review"]),
]

# Search index, written by `manage.py build_search_index` (not in git).
PAGEFIND_DIR = BASE_DIR / "build" / "pagefind"

# Markdown source of truth, read by `manage.py import_hugo`.
CONTENT_DIR = BASE_DIR / "content"

# Written by deploys (manage.py content_dates), since the server has no
# git history. import_hugo uses git when it is missing.
CONTENT_DATES_FILE = BASE_DIR / "build" / "content-dates.json"
# User that owns imported songs and collections. The import creates it if
# it does not exist.
IMPORT_OWNER_USERNAME = "site"
