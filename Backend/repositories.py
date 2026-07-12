from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from Backend.models import Process, ProcessPodSelection, System, VersionHistory


class SystemRepository:
    def __init__(self, session: Session):
        self.session = session

    def list(self, active_only: bool = False) -> list[System]:
        stmt = select(System).order_by(System.system_name, System.subsystem_name)
        if active_only:
            stmt = stmt.where(System.is_active.is_(True))
        return list(self.session.scalars(stmt))

    def get(self, system_id: int) -> System | None:
        return self.session.get(System, system_id)


class ProcessRepository:
    def __init__(self, session: Session):
        self.session = session

    def list(self) -> list[Process]:
        stmt = (
            select(Process)
            .options(
                selectinload(Process.systems),
                selectinload(Process.pod_selections),
            )
            .order_by(Process.process_name)
        )
        return list(self.session.scalars(stmt))

    def get(self, process_id: int) -> Process | None:
        stmt = (
            select(Process)
            .where(Process.id == process_id)
            .options(
                selectinload(Process.systems),
                selectinload(Process.pod_selections),
            )
        )
        return self.session.scalar(stmt)


class HistoryRepository:
    def __init__(self, session: Session):
        self.session = session

    def list(
        self,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[VersionHistory]:
        stmt = (
            select(VersionHistory)
            .options(selectinload(VersionHistory.system), selectinload(VersionHistory.process))
            .order_by(VersionHistory.checked_at.desc(), VersionHistory.id.desc())
        )
        if offset:
            stmt = stmt.offset(offset)
        if limit is not None:
            stmt = stmt.limit(limit)
        return list(self.session.scalars(stmt))
