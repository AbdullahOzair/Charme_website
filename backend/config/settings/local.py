"""
Local development settings for Charmé.
"""

from .base import *

DEBUG = True

# Use SQLite for local development if PostgreSQL is not available
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# CORS - Allow all origins in development
CORS_ALLOW_ALL_ORIGINS = True

# Email - Use console backend for development
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

catalog_cache = CACHES['catalog']
# Disable session and application caching in development
CACHES = {
    'catalog': catalog_cache,
    'default': {
        'BACKEND': 'django.core.cache.backends.dummy.DummyCache',
    }
}
