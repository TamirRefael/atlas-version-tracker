from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from Backend.database import Base
from Backend.services.timezone_service import utc_iso, utc_now


def utcnow() -> datetime:
    return utc_now()


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class System(Base, TimestampMixin):
    __tablename__ = "systems"

    id: Mapped[int] = mapped_column(primary_key=True)
    system_name: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    subsystem_name: Mapped[str] = mapped_column(String(120), nullable=False)
    connection_type: Mapped[str] = mapped_column(String(40), index=True, nullable=False)
    host: Mapped[str | None] = mapped_column(String(255), nullable=True)
    port: Mapped[int] = mapped_column(Integer, default=22, nullable=False)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    local_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    namespace: Mapped[str | None] = mapped_column(String(120), nullable=True)
    username: Mapped[str | None] = mapped_column(String(120), nullable=True)
    password: Mapped[str | None] = mapped_column(Text, nullable=True)
    token: Mapped[str | None] = mapped_column(Text, nullable=True)
    ssl_verify: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    command: Mapped[str | None] = mapped_column(Text, nullable=True)
    parser_type: Mapped[str | None] = mapped_column(String(80), nullable=True)
    script_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    manual_version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    latest_version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    last_status: Mapped[str] = mapped_column(
        String(20), default="not_checked", nullable=False
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, index=True, nullable=False
    )

    processes: Mapped[list["Process"]] = relationship(
        secondary="process_systems",
        back_populates="systems",
        order_by="ProcessSystem.display_order",
    )
    history: Mapped[list["VersionHistory"]] = relationship(
        back_populates="system"
    )
    pod_states: Mapped[list["PodVersionState"]] = relationship(
        back_populates="system",
        cascade="all, delete-orphan",
    )
    process_pod_selections: Mapped[list["ProcessPodSelection"]] = relationship(
        back_populates="system",
        cascade="all, delete-orphan",
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "system_name": self.system_name,
            "subsystem_name": self.subsystem_name,
            "connection_type": self.connection_type,
            "host": self.host,
            "port": self.port,
            "url": self.url,
            "local_path": self.local_path,
            "namespace": self.namespace,
            "username": self.username,
            "ssl_verify": self.ssl_verify,
            "command": self.command,
            "parser_type": self.parser_type,
            "script_path": self.script_path,
            "description": self.description,
            "manual_version": self.manual_version,
            "latest_version": (
                None
                if self.connection_type == "OPENSHIFT_PODS"
                else self.latest_version
            ),
            "last_status": self.last_status,
            "last_checked_at": utc_iso(self.last_checked_at),
            "is_active": self.is_active,
        }


class Process(Base, TimestampMixin):
    __tablename__ = "processes"

    id: Mapped[int] = mapped_column(primary_key=True)
    process_name: Mapped[str] = mapped_column(
        String(160), unique=True, index=True, nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    systems: Mapped[list[System]] = relationship(
        secondary="process_systems",
        back_populates="processes",
        order_by="ProcessSystem.display_order",
    )
    history: Mapped[list["VersionHistory"]] = relationship(back_populates="process")
    runs: Mapped[list["VersionCheckRun"]] = relationship(back_populates="process")
    pod_selections: Mapped[list["ProcessPodSelection"]] = relationship(
        back_populates="process",
        cascade="all, delete-orphan",
    )

    def to_dict(self) -> dict:
        selections: dict[str, list[str]] = {}
        for selection in self.pod_selections:
            selections.setdefault(str(selection.system_id), []).append(
                selection.pod_name
            )
        linked_system_labels = []
        for system in self.systems:
            system_label = " ".join(
                value for value in (system.system_name, system.subsystem_name)
                if value
            )
            selected_pods = selections.get(str(system.id))
            if (
                system.connection_type == "OPENSHIFT_PODS"
                and selected_pods
            ):
                linked_system_labels.extend(
                    f"{system_label} / {pod_name}"
                    for pod_name in selected_pods
                )
            else:
                linked_system_labels.append(system_label)
        return {
            "id": self.id,
            "process_name": self.process_name,
            "description": self.description,
            "is_active": self.is_active,
            "last_run_at": utc_iso(self.last_run_at),
            "system_ids": [system.id for system in self.systems],
            "systems": [system.to_dict() for system in self.systems],
            "pod_selections": selections,
            "linked_system_labels": linked_system_labels,
            "created_at": utc_iso(self.created_at),
            "updated_at": utc_iso(self.updated_at),
        }


class ProcessSystem(Base):
    __tablename__ = "process_systems"
    __table_args__ = (UniqueConstraint("process_id", "system_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    process_id: Mapped[int] = mapped_column(ForeignKey("processes.id", ondelete="CASCADE"))
    system_id: Mapped[int] = mapped_column(ForeignKey("systems.id", ondelete="CASCADE"))
    display_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)


class ProcessPodSelection(Base):
    __tablename__ = "process_pod_selections"
    __table_args__ = (
        UniqueConstraint("process_id", "system_id", "pod_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    process_id: Mapped[int] = mapped_column(
        ForeignKey("processes.id", ondelete="CASCADE"),
        index=True,
    )
    system_id: Mapped[int] = mapped_column(
        ForeignKey("systems.id", ondelete="CASCADE"),
        index=True,
    )
    pod_name: Mapped[str] = mapped_column(String(255), nullable=False)

    process: Mapped[Process] = relationship(back_populates="pod_selections")
    system: Mapped[System] = relationship(
        back_populates="process_pod_selections"
    )


class PodVersionState(Base):
    __tablename__ = "pod_version_states"
    __table_args__ = (UniqueConstraint("system_id", "pod_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    system_id: Mapped[int] = mapped_column(
        ForeignKey("systems.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pod_name: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(20),
        default="not_checked",
        nullable=False,
    )
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_changed: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    system: Mapped[System] = relationship(back_populates="pod_states")

    def to_dict(self) -> dict:
        return {
            "name": self.pod_name,
            "type": "pod",
            "version": self.version,
            "status": self.status,
            "message": self.message,
            "is_changed": self.is_changed,
            "last_checked_at": utc_iso(self.last_checked_at),
        }


class VersionCheckRun(Base):
    __tablename__ = "version_check_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    process_id: Mapped[int | None] = mapped_column(
        ForeignKey("processes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(20), default="running", nullable=False, index=True
    )
    initiated_by: Mapped[str] = mapped_column(String(120), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    process: Mapped[Process | None] = relationship(back_populates="runs")
    history: Mapped[list["VersionHistory"]] = relationship(back_populates="execution")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "process_id": self.process_id,
            "started_at": utc_iso(self.started_at),
            "finished_at": utc_iso(self.finished_at),
            "status": self.status,
            "initiated_by": self.initiated_by,
            "notes": self.notes,
        }


class VersionHistory(Base):
    __tablename__ = "version_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    system_id: Mapped[int | None] = mapped_column(
        ForeignKey("systems.id", ondelete="SET NULL"), nullable=True, index=True
    )
    process_id: Mapped[int | None] = mapped_column(
        ForeignKey("processes.id", ondelete="SET NULL"), nullable=True, index=True
    )
    execution_id: Mapped[int] = mapped_column(
        ForeignKey("version_check_runs.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    previous_version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    new_version: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pod_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    is_changed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    message: Mapped[str] = mapped_column(Text, default="", nullable=False)
    checked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    system_name_snapshot: Mapped[str] = mapped_column(String(120), nullable=False)
    subsystem_snapshot: Mapped[str] = mapped_column(String(120), nullable=False)
    connection_type_snapshot: Mapped[str] = mapped_column(String(40), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    system: Mapped[System | None] = relationship(back_populates="history")
    process: Mapped[Process | None] = relationship(back_populates="history")
    execution: Mapped[VersionCheckRun] = relationship(back_populates="history")

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "system_id": self.system_id,
            "system_name": self.system_name_snapshot,
            "subsystem_name": self.subsystem_snapshot,
            "connection_type": self.connection_type_snapshot,
            "process_id": self.process_id,
            "process_name": self.process.process_name if self.process else "",
            "execution_id": self.execution_id,
            "previous_version": (
                # Only parent OpenShift rows have no meaningful previous
                # version; per-pod rows store the previous pod version.
                None
                if (
                    self.connection_type_snapshot == "OPENSHIFT_PODS"
                    and self.pod_name is None
                )
                else self.previous_version
            ),
            "new_version": self.new_version,
            "pod_name": (
                "-"
                if (
                    self.connection_type_snapshot == "MANUAL_VERSION"
                    and self.pod_name is None
                )
                else self.pod_name
            ),
            "status": self.status,
            "is_changed": self.is_changed,
            "message": self.message,
            "duration_ms": self.duration_ms,
            "checked_at": utc_iso(self.checked_at),
        }
