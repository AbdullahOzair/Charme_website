"""
Django settings for Charmé e-commerce project.
Base settings - shared across all environments.
"""

import os
from pathlib import Path
from datetime import timedelta
from dotenv import load_dotenv

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# Load .env file so os.environ.get() picks up all keys (GEMINI_API_KEY, etc.)
load_dotenv(BASE_DIR / '.env', override=False)

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', 'django-insecure-change-me-in-production')

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get('DEBUG', 'True') == 'True'

ALLOWED_HOSTS = [
    h.strip()
    for h in os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
    if h.strip()
]

# Application definition
DJANGO_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

THIRD_PARTY_APPS = [
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'django_filters',
    'cloudinary_storage',   # media files on Cloudinary (used in production settings)
    'cloudinary',
]

LOCAL_APPS = [
    'apps.core',
    'apps.accounts',
    'apps.products',
    'apps.orders',
    'apps.payments',
    'apps.cart',
    'apps.customization',
    'apps.accessories',
    'apps.configurator',
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'apps.products.catalog.PrivateApiResponses',
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database
# Prefer a single DATABASE_URL (e.g. from Neon/Supabase); otherwise fall back to
# the individual DB_* vars. Local dev overrides this to SQLite in local.py.
_DATABASE_URL = os.environ.get('DATABASE_URL')
if _DATABASE_URL:
    import dj_database_url
    DATABASES = {
        'default': dj_database_url.parse(
            _DATABASE_URL,
            conn_max_age=int(os.getenv('DB_CONN_MAX_AGE', '60')),
            ssl_require=True,
        ),
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': os.environ.get('DB_NAME', 'charme_db'),
            'USER': os.environ.get('DB_USER', 'postgres'),
            'PASSWORD': os.environ.get('DB_PASSWORD', 'postgres'),
            'HOST': os.environ.get('DB_HOST', 'localhost'),
            'PORT': os.environ.get('DB_PORT', '5432'),
        }
    }

if DATABASES['default']['ENGINE'] == 'django.db.backends.postgresql':
    db = DATABASES['default']
    db['CONN_HEALTH_CHECKS'] = True
    db.setdefault('OPTIONS', {}).setdefault('connect_timeout', 10)
    db['DISABLE_SERVER_SIDE_CURSORS'] = '-pooler.' in db.get('HOST', '')
    if os.getenv('DATABASE_DIRECT_URL') and _DATABASE_URL:
        DATABASES['direct'] = dj_database_url.parse(
            os.environ['DATABASE_DIRECT_URL'], conn_max_age=0, ssl_require=True
        )

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# Custom User Model
AUTH_USER_MODEL = 'accounts.User'

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Asia/Karachi'
USE_I18N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Media files
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'
# Never expose order media via the development /media/ route.
ORDER_MEDIA_ROOT = Path(os.getenv('ORDER_MEDIA_ROOT', BASE_DIR / 'private-media'))

# Storage backends (Django 4.2 STORAGES). Production overrides 'default' to
# Cloudinary; static files are always served compressed by WhiteNoise.
STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage'},
}

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# REST Framework Configuration
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        # SessionAuthentication removed — enforces CSRF on AllowAny POST endpoints
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticatedOrReadOnly',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 12,
    'DEFAULT_FILTER_BACKENDS': [
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ],
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '100/hour',
        'user': '1000/hour',
    },
    'EXCEPTION_HANDLER': 'apps.core.exceptions.custom_exception_handler',
}

# JWT Configuration
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
    'ALGORITHM': 'HS256',
    'AUTH_HEADER_TYPES': ('Bearer',),
    'AUTH_HEADER_NAME': 'HTTP_AUTHORIZATION',
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
}

# CORS Configuration
CORS_ALLOWED_ORIGINS = [
    o.strip().rstrip('/')
    for o in os.environ.get(
        'CORS_ALLOWED_ORIGINS',
        'http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001,http://127.0.0.1:3001,http://localhost:5173,http://127.0.0.1:5173'
    ).split(',')
    if o.strip()
]
CORS_ALLOW_CREDENTIALS = True
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
    'x-guest-cart',
    'x-flaircharmz-auth',
]

# Session Configuration for Guest Cart
SESSION_COOKIE_SAMESITE = 'Lax'
SESSION_COOKIE_SECURE = False  # Set to True in production with HTTPS
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SECURE = False  # Set to True in production with HTTPS
CSRF_TRUSTED_ORIGINS = [
    'http://localhost:3000',
    'http://127.0.0.1:3000',
    'http://localhost:3001',
    'http://127.0.0.1:3001',
    'http://localhost:5173',
    'http://127.0.0.1:5173',
]

# Payment Gateway Settings
# Safepay Payments 2.0. The gateway checks the environment and host before sending credentials.
SAFEPAY_RAAST_ENABLED = os.getenv('SAFEPAY_RAAST_ENABLED', 'false').lower() == 'true'
SAFEPAY_ENVIRONMENT = os.environ.get('SAFEPAY_ENVIRONMENT', 'sandbox')
SAFEPAY_BASE_URL = os.environ.get('SAFEPAY_BASE_URL', 'https://sandbox.api.getsafepay.com')
SAFEPAY_CURRENCY = os.environ.get('SAFEPAY_CURRENCY', 'PKR')
SAFEPAY_API_KEY = os.environ.get('SAFEPAY_API_KEY', '')
SAFEPAY_SECRET_KEY = os.environ.get('SAFEPAY_SECRET_KEY', '')
SAFEPAY_WEBHOOK_SECRET = os.environ.get('SAFEPAY_WEBHOOK_SECRET', '')

STRIPE_SECRET_KEY = os.environ.get('STRIPE_SECRET_KEY', '')
STRIPE_PUBLISHABLE_KEY = os.environ.get('STRIPE_PUBLISHABLE_KEY', '')
STRIPE_WEBHOOK_SECRET = os.environ.get('STRIPE_WEBHOOK_SECRET', '')

# EasyPaisa Settings
EASYPAISA_MERCHANT_ID = os.environ.get('EASYPAISA_MERCHANT_ID', '')
EASYPAISA_MERCHANT_KEY = os.environ.get('EASYPAISA_MERCHANT_KEY', '')
EASYPAISA_BASE_URL = os.environ.get('EASYPAISA_BASE_URL', 'https://easypay.easypaisa.com.pk/easypay/Index.jsf')

# JazzCash Settings
JAZZCASH_MERCHANT_ID = os.environ.get('JAZZCASH_MERCHANT_ID', '')
JAZZCASH_PASSWORD = os.environ.get('JAZZCASH_PASSWORD', '')
JAZZCASH_INTEGRITY_SALT = os.environ.get('JAZZCASH_INTEGRITY_SALT', '')
JAZZCASH_POST_URL = os.environ.get('JAZZCASH_POST_URL', 'https://sandbox.jazzcash.com.pk/CustomerPortal/transactionmanagement/merchantform')

# App URLs
BACKEND_URL  = os.environ.get('BACKEND_URL',  'http://localhost:8000')
GOOGLE_CLIENT_ID = os.getenv('GOOGLE_CLIENT_ID', '').strip()
FRONTEND_URL = os.environ.get('FRONTEND_URL', 'http://localhost:3000')

# Google Gemini Vision API — used for bead image analysis in Django admin.
# Free tier: https://ai.google.dev/gemini-api/docs/models/gemini
# pip install google-generativeai
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')

# Email Configuration
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = int(os.environ.get('EMAIL_PORT', 587))
EMAIL_USE_TLS = True
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
if EMAIL_HOST.lower() == 'smtp.gmail.com':
    # Google displays app passwords in groups of four characters.
    EMAIL_HOST_PASSWORD = ''.join(EMAIL_HOST_PASSWORD.split())
DEFAULT_FROM_EMAIL = os.environ.get('DEFAULT_FROM_EMAIL', 'noreply@charme.com')

# Contact notifications have a separate sender and transport from account emails.
CONTACT_EMAIL_PROVIDER = os.getenv('CONTACT_EMAIL_PROVIDER', 'resend').strip().lower()
CONTACT_FROM_EMAIL = os.getenv('CONTACT_FROM_EMAIL', '').strip()
CONTACT_TO_EMAIL = os.getenv('CONTACT_TO_EMAIL', 'flaircharmz@gmail.com').strip()
RESEND_API_KEY = os.getenv('RESEND_API_KEY', '').strip()

# Owner notifications can use the same mailbox as the contact form.
ORDER_EMAIL_PROVIDER = os.getenv('ORDER_EMAIL_PROVIDER', CONTACT_EMAIL_PROVIDER).strip().lower()
ORDER_FROM_EMAIL = os.getenv('ORDER_FROM_EMAIL', CONTACT_FROM_EMAIL or EMAIL_HOST_USER).strip()
ORDER_TO_EMAIL = os.getenv('ORDER_TO_EMAIL', CONTACT_TO_EMAIL).strip()

# New customer messages require separate opt-in. These switches never affect owner alerts.
CUSTOMER_ORDER_EMAIL_ENABLED = os.getenv('CUSTOMER_ORDER_EMAIL_ENABLED', '').lower() == 'true'
CUSTOMER_PAYMENT_EMAIL_ENABLED = os.getenv('CUSTOMER_PAYMENT_EMAIL_ENABLED', '').lower() == 'true'
CUSTOMER_SHIPPED_EMAIL_ENABLED = os.getenv('CUSTOMER_SHIPPED_EMAIL_ENABLED', '').lower() == 'true'
CUSTOMER_DELIVERED_EMAIL_ENABLED = os.getenv('CUSTOMER_DELIVERED_EMAIL_ENABLED', '').lower() == 'true'
CUSTOMER_CONTACT_EMAIL_ENABLED = os.getenv('CUSTOMER_CONTACT_EMAIL_ENABLED', '').lower() == 'true'

# Caching
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'unique-snowflake',
    }
}

# Public catalog only. Never share the session or throttle cache.
CACHES['catalog'] = {
    'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
    'LOCATION': 'public-catalog', 'OPTIONS': {'MAX_ENTRIES': 128},
}

# Logging
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
        'file': {
            'class': 'logging.FileHandler',
            'filename': BASE_DIR / 'logs' / 'django.log',
            'formatter': 'verbose',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': 'INFO',
    },
    'loggers': {
        'django': {
            'handlers': ['console', 'file'],
            'level': os.environ.get('DJANGO_LOG_LEVEL', 'INFO'),
            'propagate': False,
        },
        'apps': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}
