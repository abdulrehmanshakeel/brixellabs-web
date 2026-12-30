"""
Isolated test settings for BrixelLabs backend.
Strictly uses an in-memory SQLite database so automated tests NEVER connect
to or modify the production PostgreSQL (neondb) database.
"""

from .settings import *  # noqa: F401, F403

DEBUG = False
SECRET_KEY = 'test-only-insecure-key-do-not-use-in-production-0000000000000000'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': ':memory:',
    }
}

CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'brixellabs-test-cache',
    }
}

# Disable SSL redirect for Django test client HTTP requests
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

# Never send real emails during tests
EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'
RESEND_API_KEY = ''
BREVO_API_KEY = ''

# Relax throttles only if needed? Keep default throttles enabled; tests reset cache in setUp.
PASSWORD_HASHERS = [
    'django.contrib.auth.hashers.MD5PasswordHasher',
]
