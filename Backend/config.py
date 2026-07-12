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


def env_int(name: str, default: str) -> int:
    """Read an integer env var, failing with a clear operator message.

    A bare int() here would crash at import with an opaque traceback.
    """
    raw = os.environ.get(name, default).strip()
    try:
        return int(raw or default)
    except ValueError:
        raise SystemExit(
            f"ערך לא חוקי במשתנה הסביבה {name}: {raw!r} — נדרש מספר שלם"
        ) from None


class Config:
    SECRET_KEY = os.environ.get("ATLAS_SECRET_KEY") or secrets.token_urlsafe(32)
    ADMIN_PASSWORD = os.environ.get("ATLAS_ADMIN_PASSWORD", "").strip()
    ENCRYPTION_KEY = os.environ.get("ATLAS_ENCRYPTION_KEY", "").strip()
    DATABASE_PATH = Path(os.environ.get("ATLAS_DATABASE_PATH", BASE_DIR / "instance" / "app.db"))
    SCRIPTS_DIR = Path(os.environ.get("ATLAS_SCRIPTS_DIR", BASE_DIR / "Backend" / "scripts"))
    EXPORTS_DIR = Path(os.environ.get("ATLAS_EXPORTS_DIR", BASE_DIR / "Backend" / "exports"))
    REQUEST_TIMEOUT = env_int("ATLAS_REQUEST_TIMEOUT", "15")
    SCRIPT_TIMEOUT = env_int("ATLAS_SCRIPT_TIMEOUT", "60")
    CHECK_CACHE_SECONDS = env_int("ATLAS_CHECK_CACHE_SECONDS", "20")
    # ברירת המחדל תואמת את סקריפטי הבדיקה המקוריים (AutoAddPolicy):
    # חיבור SSH ראשון לשרת לא מוכר מתקבל אוטומטית. ניתן להקשיח עם true.
    SSH_STRICT_HOST_KEYS = os.environ.get("ATLAS_SSH_STRICT_HOST_KEYS", "false").lower() == "true"
    ADMIN_SESSION_MINUTES = env_int("ATLAS_ADMIN_SESSION_MINUTES", "30")
    # מספר גיבויי מסד שנשמרים בתיקיית instance/backups (0 מבטל את הגיבוי).
    DB_BACKUP_KEEP = env_int("ATLAS_DB_BACKUP_KEEP", "14")
    # גיבוי תקופתי לפי שעון בזמן שהשרת רץ, בשעות (0 = כבוי).
    DB_BACKUP_INTERVAL_HOURS = env_int("ATLAS_DB_BACKUP_INTERVAL_HOURS", "24")
    # תיקיית יעד לגיבויים; ריק = instance/backups. מומלץ כונן אחר אם קיים.
    BACKUP_DIR = os.environ.get("ATLAS_BACKUP_DIR", "").strip()
    # בדיקת גרסאות אוטומטית לכל המערכות הפעילות, בדקות (0 = כבוי).
    AUTO_CHECK_MINUTES = env_int("ATLAS_AUTO_CHECK_MINUTES", "0")
    # מספר threads של שרת הייצור (waitress).
    SERVER_THREADS = env_int("ATLAS_THREADS", "8")
    # תקרת גודל בקשה (KB) — חוסמת payloads עצומים; 413 מוחזר מעבר לכך.
    MAX_CONTENT_LENGTH = env_int("ATLAS_MAX_REQUEST_KB", "10240") * 1024
    # מספר בדיקות סינכרוניות מקביליות (POST /checks); מעבר לכך מוחזר 429
    # כדי שבדיקות ארוכות לא יתפסו את כל threads השרת.
    MAX_CONCURRENT_CHECKS = env_int("ATLAS_MAX_CONCURRENT_CHECKS", "4")
    # ברירת מחדל ותקרה לעמודי היסטוריה ורשימת הרצות.
    HISTORY_PAGE_LIMIT = env_int("ATLAS_HISTORY_PAGE_LIMIT", "1000")
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=ADMIN_SESSION_MINUTES)
    SESSION_REFRESH_EACH_REQUEST = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Strict"
    SESSION_COOKIE_SECURE = os.environ.get("ATLAS_HTTPS", "false").lower() == "true"
