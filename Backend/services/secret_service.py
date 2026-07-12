from __future__ import annotations

from cryptography.fernet import Fernet, InvalidToken


class SecretService:
    """Encrypt stored secrets when an optional Fernet key is configured."""

    PREFIX = "enc:v1:"

    def __init__(self, encryption_key: str = ""):
        self._fernet = None
        if encryption_key:
            try:
                self._fernet = Fernet(encryption_key.encode("ascii"))
            except (ValueError, UnicodeEncodeError) as exc:
                raise RuntimeError(
                    "ATLAS_ENCRYPTION_KEY אינו מפתח Fernet תקין"
                ) from exc

    @property
    def enabled(self) -> bool:
        return self._fernet is not None

    def encrypt(self, value: str | None) -> str | None:
        if not value or self._fernet is None:
            return value
        token = self._fernet.encrypt(value.encode("utf-8")).decode("ascii")
        return f"{self.PREFIX}{token}"

    def decrypt(self, value: str | None) -> str | None:
        if not value or not value.startswith(self.PREFIX):
            return value
        if self._fernet is None:
            raise RuntimeError(
                "הנתונים מוצפנים אך ATLAS_ENCRYPTION_KEY אינו מוגדר"
            )
        try:
            return self._fernet.decrypt(
                value[len(self.PREFIX):].encode("ascii")
            ).decode("utf-8")
        except (InvalidToken, UnicodeDecodeError) as exc:
            raise RuntimeError("פענוח פרטי ההתחברות נכשל") from exc
