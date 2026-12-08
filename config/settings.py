import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

# All data lives in JSON files, so no database, apps or middleware are needed.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-secret-key")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]

ROOT_URLCONF = "config.urls"
INSTALLED_APPS = []
MIDDLEWARE = []
DATABASES = {}

DB_DIR = BASE_DIR / "db"
OUT_DIR = BASE_DIR / "out"
