"""
CineGateway – Django Settings
==============================
Production-ready base settings for the CineGateway platform.
Split sensitive values (SECRET_KEY, DEBUG, etc.) into environment
variables via python-decouple or os.environ before deploying.

Django 5.x | Python 3.12+
"""

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Base Paths
# ---------------------------------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Security  (override in production via environment variables)
# ---------------------------------------------------------------------------

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    # Default is intentionally weak – replace before going live.
    "django-insecure-change-me-before-production-!!",
)

DEBUG = os.environ.get("DJANGO_DEBUG", "True") == "True"

ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1 localhost").split()

# ---------------------------------------------------------------------------
# Application Definition
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    # Django built-ins
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third-party (add after pip install)
    # "tailwind",       # django-tailwind (if using the package instead of CDN)

    # CineGateway core app  ← adjust to your actual app label
    "cinegateway",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "cinegateway_pro.urls"  # adjust to match your project structure

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "cinegateway_pro.wsgi.application"

# ---------------------------------------------------------------------------
# Database – SQLite (development default)
# ---------------------------------------------------------------------------

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

# ---------------------------------------------------------------------------
# Custom User Model  ← THE KEY SETTING
# ---------------------------------------------------------------------------

AUTH_USER_MODEL = "cinegateway.CustomUser"

# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL          = "/auth/login/"
LOGIN_REDIRECT_URL = "/dashboard/"
LOGOUT_REDIRECT_URL = "/auth/login/"

# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------

LANGUAGE_CODE = "en-us"
TIME_ZONE     = "UTC"
USE_I18N      = True
USE_TZ        = True

# ---------------------------------------------------------------------------
# Static Files  (CSS, JavaScript, Images)
# ---------------------------------------------------------------------------

STATIC_URL  = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]   # collected from here during development
STATIC_ROOT = BASE_DIR / "staticfiles"     # target for `collectstatic`

# ---------------------------------------------------------------------------
# Media Files  (user uploads: profile photos, PDFs, videos)
# ---------------------------------------------------------------------------

MEDIA_URL  = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

# ---------------------------------------------------------------------------
# File Upload Limits
# ---------------------------------------------------------------------------

# 500 MB maximum upload size (for short films)
DATA_UPLOAD_MAX_MEMORY_SIZE = 524_288_000   # 500 MB in bytes
FILE_UPLOAD_MAX_MEMORY_SIZE  = 524_288_000  # 500 MB in bytes

# ---------------------------------------------------------------------------
# Default Primary Key
# ---------------------------------------------------------------------------

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------------------------------------------------------------------------
# Security Headers (activate in production)
# ---------------------------------------------------------------------------

if not DEBUG:
    SECURE_HSTS_SECONDS            = 31_536_000  # 1 year
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD            = True
    SECURE_SSL_REDIRECT            = True
    SESSION_COOKIE_SECURE          = True
    CSRF_COOKIE_SECURE             = True
    X_FRAME_OPTIONS                = "DENY"