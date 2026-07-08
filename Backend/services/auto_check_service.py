from __future__ import annotations

import logging
from threading import Event, Thread

logger = logging.getLogger("atlas.autocheck")


class AutoCheckScheduler:
    """Periodically re-checks all active systems so the site stays fresh.

    Disabled by default; enabled by setting ATLAS_AUTO_CHECK_MINUTES > 0.
    Runs the exact same VersionService flow as a manual "בדוק גרסאות" click,
    so history, runs and pod states are recorded identically.
    """

    def __init__(self, config, interval_minutes: int):
        self.config = config
        self.interval_seconds = interval_minutes * 60
        self._stop = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        if self.interval_seconds <= 0 or self._thread is not None:
            return
        self._thread = Thread(
            target=self._loop,
            daemon=True,
            name="atlas-auto-check",
        )
        self._thread.start()
        logger.info(
            "בדיקת גרסאות אוטומטית הופעלה: כל %d דקות",
            self.interval_seconds // 60,
        )

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            try:
                self.run_once()
            except Exception:
                logger.exception("בדיקת הגרסאות האוטומטית נכשלה")

    def run_once(self) -> int:
        from Backend.database import SessionLocal
        from Backend.models import System
        from Backend.services.version_service import VersionService

        session = SessionLocal()
        try:
            systems = (
                session.query(System)
                .filter(System.is_active.is_(True))
                .order_by(System.id)
                .all()
            )
            if not systems:
                return 0
            results = VersionService(session, self.config).check_systems(
                systems,
                initiated_by="auto",
            )
            failed = sum(
                1 for result in results if result["status"] == "failed"
            )
            logger.info(
                "בדיקה אוטומטית הושלמה: %d מערכות, %d כשלונות",
                len(results),
                failed,
            )
            return len(results)
        finally:
            session.close()
            SessionLocal.remove()
