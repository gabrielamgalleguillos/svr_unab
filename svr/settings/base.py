"""Configuración común a todos los ambientes del SVR.

Los valores sensibles se leen desde el archivo .env (ver .env.example).
"""
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(DEBUG=(bool, False))
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_q",
    "apps.core",
    "apps.personas",
    "apps.biometria",
    "apps.verificacion",
    "apps.notificaciones",
    "apps.priorizacion",
    "apps.reportes",
    "apps.maquetas",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.RegistroAccesoMiddleware",
]

ROOT_URLCONF = "svr.urls"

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
                "apps.core.context_processors.rol_usuario",
            ],
        },
    },
]

WSGI_APPLICATION = "svr.wsgi.application"

# Base de datos: MariaDB de XAMPP (Django 4.2 es la última versión compatible con 10.4)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": env("DB_NAME", default="svr_db"),
        "USER": env("DB_USER", default="svr_app"),
        "PASSWORD": env("DB_PASSWORD", default=""),
        "HOST": env("DB_HOST", default="127.0.0.1"),
        "PORT": env("DB_PORT", default="3306"),
        "OPTIONS": {
            "charset": "utf8mb4",
            # El my.ini de XAMPP no activa el modo estricto: se fija por conexión.
            "init_command": "SET sql_mode='STRICT_TRANS_TABLES'",
        },
        "TEST": {
            "NAME": "test_svr_db",
            "CHARSET": "utf8mb4",
            "COLLATION": "utf8mb4_unicode_ci",
        },
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "core.Usuario"
LOGIN_URL = "core:login"
LOGIN_REDIRECT_URL = "core:inicio"
LOGOUT_REDIRECT_URL = "core:login"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Idioma y zona horaria de Chile
LANGUAGE_CODE = "es-cl"
TIME_ZONE = "America/Santiago"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# Imágenes biométricas: archivos cifrados con Fernet, fuera de MEDIA y del repositorio.
CLAVE_CIFRADO_BIOMETRIA = env("CLAVE_CIFRADO_BIOMETRIA")
BIOMETRIA_ROOT = BASE_DIR / env("BIOMETRIA_ROOT", default="almacen_biometrico")

# Correo: Mailpit en desarrollo (127.0.0.1:1025)
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = env("EMAIL_HOST", default="127.0.0.1")
EMAIL_PORT = env.int("EMAIL_PORT", default=1025)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=False)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="svr@localhost")

NOMINATIM_USER_AGENT = env("NOMINATIM_USER_AGENT", default="SVR/0.1")

# Reglas de negocio
GEOCERCA_RADIO_MIN = 50
GEOCERCA_RADIO_MAX = 100
GEOCERCA_RADIO_DEFECTO = 100
TOKEN_HORAS_EXPIRACION = 2
TOLERANCIA_MINUTOS = 30
RUN_MAX_INTENTOS = 3
RUN_MINUTOS_BLOQUEO = 15
BIOMETRIA_MAX_INTENTOS = 2
GPS_PRECISION_MAX_METROS = 100  # sobre este valor: ALERTA_BAJA_CONFIANZA (regla R-PRE-01)
NOTIFICACION_REINTENTO_MINUTOS = 10  # si todos los canales fallaron

# Dirección con la que se arman los enlaces que recibe la persona (en el túnel, su URL pública)
SITIO_URL = env("SITIO_URL", default="http://localhost:8000")

# Canales de notificación. Si falta la URL, el canal cuenta como fallido y se usa el siguiente.
WHATSAPP_URL = env("WHATSAPP_URL", default="")
WHATSAPP_API_KEY = env("WHATSAPP_API_KEY", default="")
WHATSAPP_INSTANCIA = env("WHATSAPP_INSTANCIA", default="svr")
SMS_URL = env("SMS_URL", default="")
SMS_USUARIO = env("SMS_USUARIO", default="")
SMS_CLAVE = env("SMS_CLAVE", default="")

# Verificación facial (DeepFace). Elegidos en S1-00 con 76 pares públicos e imágenes
# reducidas a 1024 px: yunet tardó 0,58 s por comparación; con umbral 0,40 acertó 76/76
# (distancia máxima misma persona 0,371; mínima entre personas distintas 0,587).
# retinaface se descartó (~40 s por comparación en CPU). Recalibrar con datos del piloto.
BIOMETRIA_MODELO = "Facenet512"
BIOMETRIA_DETECTOR = "yunet"  # selfie
# En la cédula el rostro es pequeño y en escala de grises: yunet no lo encontró en las
# pruebas con cédulas reales; mtcnn sí (distancias 0,16 y 0,30 con la selfie). opencv de respaldo.
BIOMETRIA_DETECTORES_CEDULA = ["mtcnn", "opencv"]
BIOMETRIA_METRICA = "cosine"
BIOMETRIA_UMBRAL = env.float("BIOMETRIA_UMBRAL", default=0.40)
BIOMETRIA_MAX_LADO_PX = 1024
BIOMETRIA_MAX_LADO_CEDULA_PX = 1600  # más resolución para el rostro pequeño de la cédula
BIOMETRIA_MAX_BYTES = 8 * 1024 * 1024  # por imagen subida

# Enrolamiento: el enlace dura más que el de control diario (decisión aprobada en el Sprint 1)
ENROLAMIENTO_HORAS_VALIDEZ = 24
CONSENTIMIENTO_VERSION = "1.1"  # 1.1 (07-12-2026): agrega el correo para ejercer los derechos
CONSENTIMIENTO_CONTACTO = "gabriela.tesis.unab@gmail.com"

# Tareas programadas y reintentos (django-q2 con el ORM como broker)
Q_CLUSTER = {
    "name": "svr",
    "orm": "default",
    "workers": 2,
    "timeout": 120,
    "retry": 180,
    "catch_up": False,
}

# Cabeceras de seguridad
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_AGE = 8 * 60 * 60  # una jornada
