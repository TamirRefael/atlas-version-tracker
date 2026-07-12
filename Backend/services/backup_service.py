from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from threading import Event, Thread

logger = logging.getLogger("atlas.backup")


def backup_database(
    database_path: Path,
    keep: int,
    backups_dir: Path | None = None,
) -> Path | None:
    """Copy the SQLite database into the backups directory.

    Uses the SQLite backup API so the copy is consistent even while the app is
    running or when the previous run left WAL files behind. Returns the new
    backup path, or None when there is nothing to back up or backups are
    disabled (keep <= 0). The default destination is instance/backups; pass
    backups_dir (ATLAS_BACKUP_DIR) to store copies on another drive.
    """
    if keep <= 0:
        return None
    if not database_path.is_file() or database_path.stat().st_size == 0:
        return None
    if backups_dir is None:
        backups_dir = database_path.parent / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target_path = backups_dir / f"{database_path.stem}_{stamp}.db"
    if target_path.exists():
        return target_path

    source = sqlite3.connect(str(database_path))
    try:
        target = sqlite3.connect(str(target_path))
        try:
            with target:
                source.backup(target)
        finally:
            target.close()
    except sqlite3.Error:
        logger.exception("גיבוי מסד הנתונים נכשל")
        target_path.unlink(missing_ok=True)
        return None
    finally:
        source.close()

    _prune_old_backups(backups_dir, database_path.stem, keep)
    logger.info("מסד הנתונים גובה אל %s", target_path.name)
    return target_path


class BackupScheduler:
    """Periodic backups by the clock, complementing the startup backup.

    Without this, a server that stays up for months would only have the
    backup taken at its last start. Disabled with interval_hours <= 0.
    """

    def __init__(
        self,
        database_path: Path,
        keep: int,
        interval_hours: int,
        backups_dir: Path | None = None,
    ):
        self.database_path = database_path
        self.keep = keep
        self.backups_dir = backups_dir
        self.interval_seconds = interval_hours * 3600
        self._stop = Event()
        self._thread: Thread | None = None

    def start(self) -> None:
        if self.interval_seconds <= 0 or self.keep <= 0:
            return
        if self._thread is not None:
            return
        self._thread = Thread(
            target=self._loop,
            daemon=True,
            name="atlas-backup",
        )
        self._thread.start()
        logger.info(
            "גיבוי תקופתי הופעל: כל %d שעות",
            self.interval_seconds // 3600,
        )

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_seconds):
            try:
                backup_database(
                    self.database_path,
                    self.keep,
                    self.backups_dir,
                )
            except Exception:
                logger.exception("הגיבוי התקופתי נכשל")


def _prune_old_backups(backups_dir: Path, stem: str, keep: int) -> None:
    backups = sorted(
        backups_dir.glob(f"{stem}_*.db"),
        key=lambda path: path.name,
        reverse=True,
    )
    for old_backup in backups[keep:]:
        try:
            old_backup.unlink()
        except OSError:
            logger.warning("לא ניתן למחוק גיבוי ישן: %s", old_backup.name)
