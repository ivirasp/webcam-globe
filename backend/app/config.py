"""Configuración por variables de entorno (ver .env.example)."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # pragma: no cover
    pass

BASE_DIR = Path(__file__).resolve().parent.parent

DB_PATH = os.getenv("DB_PATH", str(BASE_DIR / "data" / "cameras.db"))
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

# Miniaturas
THUMBS_BACKEND = os.getenv("THUMBS_BACKEND", "local")  # local | r2
THUMBS_DIR = os.getenv("THUMBS_DIR", str(BASE_DIR / "data" / "thumbs"))
THUMBS_BASE_URL = os.getenv("THUMBS_BASE_URL", "/thumbs")  # en prod: https://thumbs.tudominio.com
THUMB_SIZE = (320, 180)
THUMB_MAX_AGE = int(os.getenv("THUMB_MAX_AGE", "600"))  # segundos
ACTIVE_REGION_TTL = int(os.getenv("ACTIVE_REGION_TTL", "300"))
WORKER_CONCURRENCY = int(os.getenv("WORKER_CONCURRENCY", "8"))
WORKER_INTERVAL = int(os.getenv("WORKER_INTERVAL", "60"))
USER_AGENT = os.getenv("USER_AGENT", "webcam-globe/0.1 (+https://github.com/)")

# Cloudflare R2 (compatible con S3)
R2_ACCOUNT_ID = os.getenv("R2_ACCOUNT_ID", "")
R2_ACCESS_KEY_ID = os.getenv("R2_ACCESS_KEY_ID", "")
R2_SECRET_ACCESS_KEY = os.getenv("R2_SECRET_ACCESS_KEY", "")
R2_BUCKET = os.getenv("R2_BUCKET", "webcam-thumbs")

# Fuentes
WINDY_API_KEY = os.getenv("WINDY_API_KEY", "")
