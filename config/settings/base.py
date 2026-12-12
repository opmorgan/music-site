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
    "allauth",
    "allauth.account",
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
    "allauth.account.middleware.AccountMiddleware",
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

# Accounts: anyone can sign up (django-allauth, at /accounts/). A new
# account has to confirm its email address before it can log in.
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
ACCOUNT_LOGIN_METHODS = {"username", "email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
# ...except staff, who may have no email address (apps/accounts/adapter.py).
ACCOUNT_ADAPTER = "apps.accounts.adapter.AccountAdapter"
ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION = True
# The account forms laid out as cards (templates/account/card_fields.html).
ACCOUNT_FORMS = {
    "login": "apps.accounts.forms.LoginForm",
    "change_password": "apps.accounts.forms.ChangePasswordForm",
    "set_password": "apps.accounts.forms.SetPasswordForm",
    "reset_password_from_key": "apps.accounts.forms.ResetPasswordKeyForm",
}
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "/"
ACCOUNT_LOGOUT_REDIRECT_URL = "/"
# Set in dev.py and prod.py: EMAIL_BACKEND and DEFAULT_FROM_EMAIL.
# Seconds to wait for the mail server, so an outage can't hang a page.
EMAIL_TIMEOUT = 10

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

# Only rules the password forms can check as you type
# (apps/accounts/static/js/password.js).
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Static files: CSS and fonts. (The search index is not one: it changes
# whenever a song does. See PAGEFIND_DIR.)
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Files served from the site root, such as /favicon.ico.
WHITENOISE_ROOT = BASE_DIR / "site_root"

SITE_TITLE = "Lyrics"

# Main menu: (name, URL name, URL args, shown only when signed in). After
# it, the header adds Sign In, or the signed-in user's account menu.
MAIN_MENU = [
    ("Learn", "collection_detail", ["learn"], True),
    ("Review", "collection_detail", ["review"], True),
]

# Search index (not in git), served at /pagefind/. Rebuilt after every
# change to a song, and by `manage.py build_search_index`.
PAGEFIND_DIR = BASE_DIR / "build" / "pagefind"
# Each user's private index, in a folder named by user id, served to them
# at /pagefind-private/ (see apps/songs/search.py).
PAGEFIND_PRIVATE_DIR = BASE_DIR / "build" / "pagefind-private"

# User that owns the site's own collections (featured, learn, review),
# which the home page and menu show.
SITE_OWNER_USERNAME = "site"
ACCOUNT_USERNAME_BLACKLIST = [SITE_OWNER_USERNAME, "admin"]
