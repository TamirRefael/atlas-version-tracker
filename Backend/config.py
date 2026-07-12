from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent.parent


def load_env_file(path: Path) -> None:
    """Load simple KEY=VALUE pairs without adding a deployment dependency."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key:
            os.environ.setdefault(key, value)


load_env_file(BASE_DIR / ".env")


class Config:
    SECRET_KEY = os.environ.get("ATLAS_SECRET_KEY") or secrets.token_urlsafe(32)
    ADMIN_PASSWORD = os.environ.get("ATLAS_ADMIN_PASSWORD", "").strip()
    ENCRYPTION_KEY = os.environ.get("ATLAS_ENCRYPTION_KEY", "").strip()
    DATABASE_PATH = Path(os.environ.get("ATLAS_DATABASE_PATH", BASE_DIR / "instance" / "app.db"))
    SCRIPTS_DIR = Path(os.environ.get("ATLAS_SCRIPTS_DIR", BASE_DIR / "Backend" / "scripts"))
    EXPORTS_DIR = Path(os.environ.get("ATLAS_EXPORTS_DIR", BASE_DIR / "Backend" / "exports"))
    REQUEST_TIMEOUT = int(os.environ.get("ATLAS_REQUEST_TIMEOUT", "15"))
    SCRIPT_TIMEOUT = int(os.environ.get("ATLAS_SCRIPT_TIMEOUT", "60"))
    CHECK_CACHE_SECONDS = int(os.environ.get("ATLAS_CHECK_CACHE_SECONDS", "20"))
    # ברירת המחדל תואמת את סקריפטי הבדיקה המקוריים (AutoAddPolicy):
    # חיבור SSH ראשון לשרת לא מוכר מתקבל אוטומטית. ניתן להקשיח עם true.
    SSH_STRICT_HOST_KEYS = os.environ.get("ATLAS_SSH_STRICT_HOST_KEYS", "false").lower() == "true"
    ADMIN_SESSION_MINUTES = int(os.environ.get("ATLAS_ADMIN_SESSION_MINUTES", "30"))
    # מספר גיבויי מסד שנשמרים בתיקיית instance/backups (0 מבטל את הגיבוי).
    DB_BACKUP_KEEP = int(os.environ.get("ATLAS_DB_BACKUP_KEEP", "14"))
    # גיבוי תקופתי לפי שעון בזמן שהשרת רץ, בשעות (0 = כבוי).
    DB_BACKUP_INTERVAL_HOURS = int(
        os.environ.get("ATLAS_DB_BACKUP_INTERVAL_HOURS", "24")
    )
    # תיקיית יעד לגיבויים; ריק = instance/backups. מומלץ כונן אחר אם קיים.
    BACKUP_DIR = os.environ.get("ATLAS_BACKUP_DIR", "").strip()
    # בדיקת גרסאות אוטומטית לכל המערכות הפעילות, בדקות (0 = כבוי).
    AUTO_CHECK_MINUTES = int(os.environ.get("ATLAS_AUTO_CHECK_MINUTES", "0"))
    # מספר threads של שרת הייצור (waitress).
    SERVER_THREADS = int(os.environ.get("ATLAS_THREADS", "8"))
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=ADMIN_SESSION_MINUTES)
    SESSION_REFRESH_EACH_REQUEST = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Strict"
    SESSION_COOKIE_SECURE = os.environ.get("ATLAS_HTTPS", "false").lower() == "true"
