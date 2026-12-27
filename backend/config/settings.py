"""
Django settings for Santana Afiliados Bot.
Especificação V1.2 - 04/11/2026
"""

from pathlib import Path
import os
import sys
from dotenv import load_dotenv
from django.core.exceptions import ImproperlyConfigured

# Carrega arquivo .env da raiz do projeto ou diretório local
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR.parent / '.env', override=True)
load_dotenv(BASE_DIR / '.env', override=True)

# Adiciona o diretório 'apps' ao sys.path
APPS_DIR = BASE_DIR / 'apps'
if str(APPS_DIR) not in sys.path:
    sys.path.insert(0, str(APPS_DIR))

SECRET_KEY = os.getenv('SECRET_KEY')
if not SECRET_KEY:
    raise ImproperlyConfigured('Set SECRET_KEY in the project .env file.')

DEBUG = os.getenv('DEBUG', 'True').lower() in ('true', '1', 'yes')

ALLOWED_HOSTS = [host.strip() for host in os.getenv('ALLOWED_HOSTS', 'localhost,127.0.0.1,0.0.0.0,backend').split(',')]

# Aplicações instaladas
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Terceiros
    'rest_framework',
    'rest_framework_simplejwt',
    'corsheaders',

    # Santana Afiliados Bot Apps (V1.2)
    'apps.catalog',
    'apps.affiliates',
    'apps.campaigns',
    'apps.publications',
    'apps.analytics',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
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
ASGI_APPLICATION = 'config.asgi.application'

# Configuração de Banco de Dados (PostgreSQL 16 Nativo / Docker)
USE_SQLITE = os.getenv('USE_SQLITE', 'False').lower() in ('true', '1', 'yes')

if USE_SQLITE:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }
else:
    DATABASES = {
        'default': {
            'ENGINE': os.getenv('DB_ENGINE', 'django.db.backends.postgresql'),
            'NAME': os.getenv('DB_NAME', 'santana_afiliados_db'),
            'USER': os.getenv('DB_USER', 'santana_admin'),
            'PASSWORD': os.getenv('DB_PASSWORD', ''),
            'HOST': os.getenv('DB_HOST', 'localhost'),
            'PORT': os.getenv('DB_PORT', '5432'),
        }
    }

# Validações de Senha
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internacionalização
LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'America/Sao_Paulo'
USE_I18N = True
USE_TZ = True

STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Django REST Framework
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.AllowAny',
    ),
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
}

# Configurações de CORS
CORS_ALLOW_ALL_ORIGINS = True
CORS_ALLOWED_ORIGINS = [
    origin.strip() for origin in os.getenv(
        'CORS_ALLOWED_ORIGINS',
        'http://localhost:5173,http://localhost:3000,http://127.0.0.1:5173'
    ).split(',') if origin.strip()
]

# Configuração do Chrome dedicado do monitor de ofertas
AFFILIATE_BOT_CHROME_DEBUGGER_ADDRESS = os.getenv(
    'AFFILIATE_BOT_CHROME_DEBUGGER_ADDRESS',
    '127.0.0.1:9222',
)
AFFILIATE_BOT_CHROMEDRIVER_PATH = os.getenv('AFFILIATE_BOT_CHROMEDRIVER_PATH', '')

# Configurações de Envio WhatsApp (Evolution API / Z-API / Webhook)
WHATSAPP_API_ENABLED = os.getenv('WHATSAPP_API_ENABLED', 'False').lower() in ('true', '1', 'yes')
WHATSAPP_API_URL = os.getenv('WHATSAPP_API_URL', '')
WHATSAPP_API_TOKEN = os.getenv('WHATSAPP_API_TOKEN', '')
WHATSAPP_GROUP_ID = os.getenv('WHATSAPP_GROUP_ID', '')
WHATSAPP_GATEWAY_TYPE = os.getenv('WHATSAPP_GATEWAY_TYPE', 'evolution').lower()
AFFILIATE_BOT_SOURCE_GROUP = os.getenv('AFFILIATE_BOT_SOURCE_GROUP', '')
AFFILIATE_BOT_TARGET_GROUP = os.getenv('AFFILIATE_BOT_TARGET_GROUP', '')
AFFILIATE_BOT_DAILY_LIMIT = int(os.getenv('AFFILIATE_BOT_DAILY_LIMIT', '100'))
AFFILIATE_BOT_PUBLISH_WINDOWS = os.getenv(
    'AFFILIATE_BOT_PUBLISH_WINDOWS',
    '08:00=20,12:30=20,15:30=20,19:30=20,21:00=20',
)
AFFILIATE_BOT_POLL_INTERVAL_SECONDS = int(os.getenv('AFFILIATE_BOT_POLL_INTERVAL_SECONDS', '10'))
AFFILIATE_BOT_MIN_INTERVAL_SECONDS = int(os.getenv('AFFILIATE_BOT_MIN_INTERVAL_SECONDS', '120'))
AFFILIATE_BOT_ENABLED_STORES = os.getenv('AFFILIATE_BOT_ENABLED_STORES', 'mercadolivre,amazon,shopee')
AFFILIATE_BOT_AMAZON_TAG = os.getenv('AFFILIATE_BOT_AMAZON_TAG', '')
AFFILIATE_BOT_SHOPEE_APP_ID = os.getenv('AFFILIATE_BOT_SHOPEE_APP_ID', '')
AFFILIATE_BOT_SHOPEE_SECRET = os.getenv('AFFILIATE_BOT_SHOPEE_SECRET', '')
AFFILIATE_BOT_ALIEXPRESS_APP_KEY = os.getenv('AFFILIATE_BOT_ALIEXPRESS_APP_KEY', '')
AFFILIATE_BOT_ALIEXPRESS_APP_SECRET = os.getenv('AFFILIATE_BOT_ALIEXPRESS_APP_SECRET', '')
AFFILIATE_BOT_ALIEXPRESS_TRACKING_ID = os.getenv('AFFILIATE_BOT_ALIEXPRESS_TRACKING_ID', '')
AFFILIATE_BOT_STORE_DAILY_QUOTAS = os.getenv('AFFILIATE_BOT_STORE_DAILY_QUOTAS', '')
AFFILIATE_BOT_MAX_PENDING_QUEUE = int(os.getenv('AFFILIATE_BOT_MAX_PENDING_QUEUE', '50'))
AFFILIATE_BOT_MIN_DISCOUNT_PCT = float(os.getenv('AFFILIATE_BOT_MIN_DISCOUNT_PCT', '25'))
AFFILIATE_BOT_PRODUCT_COOLDOWN_HOURS = int(os.getenv('AFFILIATE_BOT_PRODUCT_COOLDOWN_HOURS', '24'))
AFFILIATE_BOT_VIP_GROUP_NAME = os.getenv('AFFILIATE_BOT_VIP_GROUP_NAME', 'Garimpo de Ofertas')
AFFILIATE_BOT_VIP_INVITE_LINK = os.getenv('AFFILIATE_BOT_VIP_INVITE_LINK', '')
AFFILIATE_BOT_VIP_DAILY_LIMIT = int(os.getenv('AFFILIATE_BOT_VIP_DAILY_LIMIT', '10'))
AFFILIATE_BOT_OPEN_GROUP_DAILY_LIMIT = int(os.getenv('AFFILIATE_BOT_OPEN_GROUP_DAILY_LIMIT', '12'))
AFFILIATE_BOT_GROUP_MIN_COOLDOWN_MINUTES = int(os.getenv('AFFILIATE_BOT_GROUP_MIN_COOLDOWN_MINUTES', '15'))
AFFILIATE_BOT_OPEN_GROUP_COOLDOWN_MINUTES = int(os.getenv('AFFILIATE_BOT_OPEN_GROUP_COOLDOWN_MINUTES', '45'))
AFFILIATE_BOT_OPEN_GROUP_ACTIVE_HOURS = os.getenv('AFFILIATE_BOT_OPEN_GROUP_ACTIVE_HOURS', '08:00-22:00')
AFFILIATE_BOT_VIP_PEAK_WINDOWS = os.getenv(
    'AFFILIATE_BOT_VIP_PEAK_WINDOWS',
    '08:00-09:00,12:00-13:30,19:00-22:00',
)
AFFILIATE_BOT_BAIT_MIN_DISCOUNT_PCT = float(os.getenv('AFFILIATE_BOT_BAIT_MIN_DISCOUNT_PCT', '40'))
AFFILIATE_BOT_BAIT_MAX_PER_GROUP_DAY = int(os.getenv('AFFILIATE_BOT_BAIT_MAX_PER_GROUP_DAY', '3'))
AFFILIATE_BOT_VITRINE_BASE_URL = os.getenv('AFFILIATE_BOT_VITRINE_BASE_URL', '')
AFFILIATE_BOT_VITRINE_AUTO_PUSH = os.getenv('AFFILIATE_BOT_VITRINE_AUTO_PUSH', 'False')
AFFILIATE_BOT_SEND_VISUAL_CARD = os.getenv('AFFILIATE_BOT_SEND_VISUAL_CARD', 'False')

# Fase 3: Meta Ads Pixel (/vip) e Oferta Low Ticket (D+1)
AFFILIATE_BOT_META_PIXEL_ID = os.getenv('AFFILIATE_BOT_META_PIXEL_ID', '').strip()
AFFILIATE_BOT_LOW_TICKET_ENABLED = os.getenv('AFFILIATE_BOT_LOW_TICKET_ENABLED', 'False').lower() in (
    'true', '1', 'yes', 'on',
)
AFFILIATE_BOT_LOW_TICKET_BADGE = os.getenv('AFFILIATE_BOT_LOW_TICKET_BADGE', 'GUIA PRÁTICO').strip()
AFFILIATE_BOT_LOW_TICKET_TITLE = os.getenv('AFFILIATE_BOT_LOW_TICKET_TITLE', '').strip()
AFFILIATE_BOT_LOW_TICKET_DESCRIPTION = os.getenv('AFFILIATE_BOT_LOW_TICKET_DESCRIPTION', '').strip()
AFFILIATE_BOT_LOW_TICKET_PRICE = os.getenv('AFFILIATE_BOT_LOW_TICKET_PRICE', '').strip()
AFFILIATE_BOT_LOW_TICKET_URL = os.getenv('AFFILIATE_BOT_LOW_TICKET_URL', '').strip()
AFFILIATE_BOT_LOW_TICKET_CTA = os.getenv('AFFILIATE_BOT_LOW_TICKET_CTA', 'Quero acessar agora →').strip()

# YouTube Shorts automático (YouTube Data API v3 - OAuth 2.0)
YOUTUBE_SHORTS_ENABLED = os.getenv('YOUTUBE_SHORTS_ENABLED', 'True').lower() in ('true', '1', 'yes', 'on')
YOUTUBE_SHORTS_DAILY_LIMIT = int(os.getenv('YOUTUBE_SHORTS_DAILY_LIMIT', '3'))
YOUTUBE_SHORTS_PRIVACY = os.getenv('YOUTUBE_SHORTS_PRIVACY', 'public').strip() or 'public'
YOUTUBE_CLIENT_SECRET_PATH = os.getenv('YOUTUBE_CLIENT_SECRET_PATH', '').strip()
YOUTUBE_TOKEN_PATH = os.getenv('YOUTUBE_TOKEN_PATH', '').strip()

# TikTok automático (Content Posting API v2 - OAuth 2.0)
TIKTOK_AUTOPOST_ENABLED = os.getenv('TIKTOK_AUTOPOST_ENABLED', 'False').lower() in ('true', '1', 'yes', 'on')
TIKTOK_DAILY_LIMIT = int(os.getenv('TIKTOK_DAILY_LIMIT', '3'))
TIKTOK_POST_MODE = os.getenv('TIKTOK_POST_MODE', 'inbox').strip().lower() or 'inbox'
TIKTOK_CLIENT_KEY = os.getenv('TIKTOK_CLIENT_KEY', '').strip()
TIKTOK_CLIENT_SECRET = os.getenv('TIKTOK_CLIENT_SECRET', '').strip()
TIKTOK_ACCESS_TOKEN = os.getenv('TIKTOK_ACCESS_TOKEN', '').strip()
TIKTOK_REFRESH_TOKEN = os.getenv('TIKTOK_REFRESH_TOKEN', '').strip()

# Integração Telegram (Telethon - API oficial MTProto)
TELEGRAM_ENABLED = os.getenv('TELEGRAM_ENABLED', 'True').lower() in ('true', '1', 'yes', 'on')
TELEGRAM_API_ID = os.getenv('TELEGRAM_API_ID', '').strip()
TELEGRAM_API_HASH = os.getenv('TELEGRAM_API_HASH', '').strip()
TELEGRAM_SESSION_NAME = os.getenv('TELEGRAM_SESSION_NAME', 'santana_telegram').strip() or 'santana_telegram'
TELEGRAM_TARGET_GROUPS = os.getenv(
    'TELEGRAM_TARGET_GROUPS',
    'Divulgue grupos de compra e vendas|Grupos de trocas e vendas via dm|📢𝗣𝗥𝗜𝗠𝗘 𝗡𝗘𝗧𝗪𝗢𝗥𝗞 𝗗𝗜𝗩𝗨𝗟𝗚𝗔𝗖̧𝗔̃𝗢',
)
TELEGRAM_GROUP_DAILY_LIMIT = int(os.getenv('TELEGRAM_GROUP_DAILY_LIMIT', '15'))
TELEGRAM_GROUP_COOLDOWN_MINUTES = int(os.getenv('TELEGRAM_GROUP_COOLDOWN_MINUTES', '25'))
TELEGRAM_ACTIVE_HOURS = os.getenv('TELEGRAM_ACTIVE_HOURS', '08:00-22:00')

# Pesos de Pontuação de Oportunidade (Especificação V1.2 - Seção 8.1)
OPPORTUNITY_SCORE_WEIGHTS = {
    "price_within_budget": 20,   # Preço até R$ 200
    "seller_reputation": 20,     # Reputação verde
    "product_new_and_active": 15,# Novo e ativo
    "price_competitiveness": 20, # Desconto verificável
    "commission_confirmed": 15,  # Comissão cadastrada e confirmada
    "commercial_attractiveness": 10, # Atratividade comercial
}
BUDGET_MAX_PREFERENTIAL = float(os.getenv('BUDGET_MAX_PREFERENTIAL', '200.00'))
