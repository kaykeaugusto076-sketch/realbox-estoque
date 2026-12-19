"""
Configurações do projeto Real Box — Gestão de Insumos.

Todos os valores sensíveis ou que mudam entre ambientes (dev/produção)
são lidos do arquivo `.env` via python-decouple. Nunca coloque segredos
diretamente neste arquivo.
"""

import os
import sys
from pathlib import Path
from urllib.parse import unquote, urlparse

from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent

# `manage.py test`: os testes não dependem de ter rodado o collectstatic.
TESTANDO = len(sys.argv) > 1 and sys.argv[1] == 'test'


# ---------------------------------------------------------------------------
# Segurança
# ---------------------------------------------------------------------------
SECRET_KEY = config('SECRET_KEY')
DEBUG = config('DEBUG', default=False, cast=bool)
ALLOWED_HOSTS = config('ALLOWED_HOSTS', default='127.0.0.1,localhost', cast=Csv())
# Necessário quando o sistema for acessado por IP/domínio na rede (ex.: http://192.168.0.10:8000)
CSRF_TRUSTED_ORIGINS = config('CSRF_TRUSTED_ORIGINS', default='', cast=Csv())

# Nuvem (Render): o endereço público do serviço é liberado automaticamente.
RENDER_HOST = os.environ.get('RENDER_EXTERNAL_HOSTNAME')
if RENDER_HOST:
    ALLOWED_HOSTS.append(RENDER_HOST)
    CSRF_TRUSTED_ORIGINS.append(f'https://{RENDER_HOST}')


# ---------------------------------------------------------------------------
# Aplicações
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    # WhiteNoise também em DEV, para o runserver servir estáticos igual à produção
    'whitenoise.runserver_nostatic',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    # Apps do projeto
    'estoque.apps.EstoqueConfig',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    # WhiteNoise deve vir logo após o SecurityMiddleware
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # Exige login em TODAS as views por padrão (negar por padrão).
    # Só a tela de login (e o login do admin) ficam liberadas.
    'django.contrib.auth.middleware.LoginRequiredMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],  # templates globais (base.html, login, etc.)
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'estoque.context_processors.perfil',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# ---------------------------------------------------------------------------
# Banco de dados
# ---------------------------------------------------------------------------
# Três formas, escolhidas pelo ambiente:
#   1. DATABASE_URL definido (nuvem, ex.: Render) -> PostgreSQL desse endereço.
#   2. DB_ENGINE=sqlite (versão portátil)        -> arquivo SQLite, sem instalar nada.
#   3. Padrão                                     -> PostgreSQL com DB_NAME, DB_USER etc.
DATABASE_URL = config('DATABASE_URL', default='')
DB_ENGINE = config('DB_ENGINE', default='postgresql').lower()

if DATABASE_URL:
    _url = urlparse(DATABASE_URL)
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': unquote(_url.path.lstrip('/')),
            'USER': unquote(_url.username or ''),
            'PASSWORD': unquote(_url.password or ''),
            'HOST': _url.hostname or '',
            'PORT': str(_url.port or 5432),
            'CONN_MAX_AGE': config('DB_CONN_MAX_AGE', default=60, cast=int),
            'CONN_HEALTH_CHECKS': True,
        }
    }
elif DB_ENGINE == 'sqlite':
    _arquivo = Path(config('SQLITE_PATH', default='dados/realbox.sqlite3'))
    if not _arquivo.is_absolute():
        _arquivo = (BASE_DIR / _arquivo).resolve()
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': _arquivo,
            'OPTIONS': {
                # IMMEDIATE: cada transação já começa travando a escrita. Assim duas
                # saídas simultâneas do mesmo item ficam em fila (o select_for_update
                # do PostgreSQL não existe no SQLite; este é o equivalente).
                'transaction_mode': 'IMMEDIATE',
                'timeout': 20,
                'init_command': 'PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;',
            },
            # Testes em arquivo (e não em memória) para o teste de concorrência ser real.
            'TEST': {'NAME': str(BASE_DIR / 'dados' / 'teste.sqlite3')},
        }
    }
    _arquivo.parent.mkdir(parents=True, exist_ok=True)
    if TESTANDO:
        (BASE_DIR / 'dados').mkdir(exist_ok=True)
else:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': config('DB_NAME', default='realbox_estoque'),
            'USER': config('DB_USER', default='postgres'),
            'PASSWORD': config('DB_PASSWORD', default=''),
            'HOST': config('DB_HOST', default='localhost'),
            'PORT': config('DB_PORT', default='5432'),
            # Reaproveita conexões entre requisições (melhor desempenho)
            'CONN_MAX_AGE': config('DB_CONN_MAX_AGE', default=60, cast=int),
            'CONN_HEALTH_CHECKS': True,
        }
    }

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ---------------------------------------------------------------------------
# Autenticação
# ---------------------------------------------------------------------------
# Regras de senha forte. Por decisão da Real Box, ficam DESLIGADAS por padrão:
# cada usuário escolhe a senha que quiser (inclusive curta ou só números).
# Para voltar a exigir senha forte, defina SENHA_FORTE=True no .env.
SENHA_FORTE = config('SENHA_FORTE', default=False, cast=bool)
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
] if SENHA_FORTE else []

LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'painel'
LOGOUT_REDIRECT_URL = 'login'

# Sessão expira ao fechar o navegador e após 8h (um turno de trabalho)
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_AGE = 60 * 60 * 8


# ---------------------------------------------------------------------------
# Internacionalização
# ---------------------------------------------------------------------------
LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'America/Sao_Paulo'
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------------
# Arquivos estáticos — servidos pelo WhiteNoise
# ---------------------------------------------------------------------------
STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
STATIC_ROOT = BASE_DIR / 'staticfiles'  # destino do collectstatic

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {
        # Produção (DEBUG=False): comprime e adiciona hash no nome dos arquivos
        # (cache eterno seguro); exige rodar `collectstatic` antes de subir.
        # Desenvolvimento/testes: storage simples, sem precisar de collectstatic.
        'BACKEND': (
            'django.contrib.staticfiles.storage.StaticFilesStorage' if (DEBUG or TESTANDO)
            else 'whitenoise.storage.CompressedManifestStaticFilesStorage'
        ),
    },
}


# ---------------------------------------------------------------------------
# Mensagens -> classes do Bootstrap 5
# ---------------------------------------------------------------------------
from django.contrib.messages import constants as messages  # noqa: E402

MESSAGE_TAGS = {messages.ERROR: 'danger'}


# ---------------------------------------------------------------------------
# E-mail (console em dev)
# ---------------------------------------------------------------------------
# O sistema não envia e-mails hoje (senhas são redefinidas pelo Administrador).
# Em produção fica configurado SMTP, pronto para uso futuro via .env.
MAILERS = {
    'default': (
        {'BACKEND': 'django.core.mail.backends.console.EmailBackend'} if DEBUG else {
            'BACKEND': 'django.core.mail.backends.smtp.EmailBackend',
            'OPTIONS': {
                'host': config('EMAIL_HOST', default='localhost'),
                'port': config('EMAIL_PORT', default=25, cast=int),
                'username': config('EMAIL_HOST_USER', default=''),
                'password': config('EMAIL_HOST_PASSWORD', default=''),
                'use_tls': config('EMAIL_USE_TLS', default=False, cast=bool),
            },
        }
    ),
}


# ---------------------------------------------------------------------------
# Endurecimento de segurança — ativado automaticamente quando DEBUG=False
# ---------------------------------------------------------------------------
USE_HTTPS = config('USE_HTTPS', default=False, cast=bool)

if not DEBUG:
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'same-origin'
    X_FRAME_OPTIONS = 'DENY'
    SESSION_COOKIE_HTTPONLY = True

    if USE_HTTPS:
        # Só ative USE_HTTPS quando o sistema estiver atrás de HTTPS de verdade
        # (ex.: Nginx/IIS/Caddy com certificado). Em rede interna sem HTTPS, deixe False.
        SESSION_COOKIE_SECURE = True
        CSRF_COOKIE_SECURE = True
        SECURE_SSL_REDIRECT = config('SECURE_SSL_REDIRECT', default=True, cast=bool)
        # HSTS: comece com um valor pequeno (ex.: 3600) e aumente depois de validar.
        SECURE_HSTS_SECONDS = config('SECURE_HSTS_SECONDS', default=0, cast=int)
        SECURE_HSTS_INCLUDE_SUBDOMAINS = False

    # Atrás de um proxy reverso que termina o HTTPS e envia X-Forwarded-Proto.
    if config('BEHIND_PROXY', default=False, cast=bool):
        SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')


# ---------------------------------------------------------------------------
# Logs: console sempre; arquivo com rotação se LOG_FILE estiver definido
# ---------------------------------------------------------------------------
LOG_LEVEL = config('LOG_LEVEL', default='INFO')
LOG_FILE = config('LOG_FILE', default='')

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'padrao': {'format': '{asctime} {levelname} {name}: {message}', 'style': '{'},
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'padrao'},
    },
    'root': {'handlers': ['console'], 'level': LOG_LEVEL},
}

if LOG_FILE:
    LOG_FILE = Path(LOG_FILE) if Path(LOG_FILE).is_absolute() else (BASE_DIR / LOG_FILE).resolve()
    LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
    LOGGING['handlers']['arquivo'] = {
        'class': 'logging.handlers.RotatingFileHandler',
        'filename': LOG_FILE,
        'maxBytes': 5 * 1024 * 1024,  # 5 MB por arquivo
        'backupCount': 10,
        'encoding': 'utf-8',
        'formatter': 'padrao',
    }
    LOGGING['root']['handlers'].append('arquivo')
