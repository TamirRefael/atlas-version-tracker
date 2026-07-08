from __future__ import annotations

from datetime import date, datetime, time, timezone

from sqlalchemy import and_, select

from Backend.models import Process, System, VersionHistory
from Backend.services.pod_result_service import PodResultService
from Backend.services.timezone_service import ISRAEL_TZ, utc_iso, utc_now


class VersionComparisonService:
    PREVIOUS_DETAILS = "לא נמצאה בדיקה בתאריך שנבחר, מוצגת הגרסה האחרונה לפני תאריך זה"
    NO_PREVIOUS_DETAILS = "לא נמצאה בדיקה בתאריך שנבחר ולא קיימת בדיקה קודמת"
    MISSING_VERSION_DETAILS = "אין גרסה היסטורית זמינה בבדיקה שנמצאה"
    SUCCESS_DETAILS = "ההשוואה בוצעה בהצלחה"

    def __init__(self, session):
        self.session = session

    def compare(
        self,
        payload: dict,
        *,
        current_overrides: dict[tuple[int, str], dict] | None = None,
        excluded_execution_id: int | None = None,
    ) -> list[dict]:
        selected_date, entities = self.resolve(payload)
        current_overrides = current_overrides or {}
        for entity in entities:
            override = current_overrides.get(
                (entity["system_id"], entity.get("pod_name") or "")
            )
            if override:
                entity.update(override)
        return [
            self._comparison_row(
                entity,
                selected_date,
                excluded_execution_id=excluded_execution_id,
            )
            for entity in entities
        ]

    def resolve(self, payload: dict) -> tuple[date, list[dict]]:
        selected_date = self._parse_date(payload.get("selectedDate"))
        if selected_date > utc_now().astimezone(ISRAEL_TZ).date():
            raise ValueError("לא ניתן לבחור תאריך עתידי")
        mode = str(payload.get("mode") or "").strip()
        if mode == "systems":
            entities = self._entities_from_system_payload(payload)
        elif mode == "processes":
            entities = self._entities_from_process_payload(payload)
        else:
            raise ValueError("מצב ההשוואה אינו חוקי")
        if not entities:
            raise ValueError("יש לבחור לפחות מערכת או Pod אחד")
        return selected_date, self._dedupe_entities(entities)

    def _entities_from_system_payload(self, payload: dict) -> list[dict]:
        system_ids = self._normalize_ids(
            payload.get("system_ids") or payload.get("systems") or []
        )
        pod_selections = payload.get("pod_selections") or {}
        if not isinstance(pod_selections, dict):
            raise ValueError("בחירת הפודים אינה חוקית")
        systems = self._systems_by_id(system_ids)
        entities: list[dict] = []
        for system_id in system_ids:
            system = systems.get(system_id)
            if not system or not system.is_active:
                continue
            if system.connection_type == "OPENSHIFT_PODS":
                names = pod_selections.get(str(system.id)) or pod_selections.get(system.id)
                if names is None:
                    names = [
                        pod["name"]
                        for pod in PodResultService.list_for_system(
                            self.session, system.id
                        )
                    ]
                entities.extend(self._pod_entities(system, names))
            else:
                entities.append(self._system_entity(system))
        return entities

    def _entities_from_process_payload(self, payload: dict) -> list[dict]:
        process_ids = self._normalize_ids(
            payload.get("processIds") or payload.get("process_ids") or []
        )
        if not process_ids:
            raise ValueError("יש לבחור לפחות תהליך אחד")
        processes = [self.session.get(Process, process_id) for process_id in process_ids]
        if any(process is None for process in processes):
            raise ValueError("אחד התהליכים שנבחרו לא נמצא")
        entities: list[dict] = []
        for process in processes:
            pod_selections: dict[int, list[str]] = {}
            for selection in process.pod_selections:
                pod_selections.setdefault(selection.system_id, []).append(
                    selection.pod_name
                )
            for system in process.systems:
                if not system.is_active:
                    continue
                if system.connection_type == "OPENSHIFT_PODS":
                    names = pod_selections.get(system.id)
                    if names is None:
                        names = [
                            pod["name"]
                            for pod in PodResultService.list_for_system(
                                self.session, system.id
                            )
                        ]
                    entities.extend(self._pod_entities(system, names))
                else:
                    entities.append(self._system_entity(system))
        return entities

    def _pod_entities(self, system: System, names) -> list[dict]:
        available = {
            pod["name"]: pod
            for pod in PodResultService.list_for_system(self.session, system.id)
        }
        entities = []
        for name in list(
            dict.fromkeys(str(value).strip() for value in names if str(value).strip())
        ):
            pod = available.get(name)
            entities.append({
                "kind": "pod",
                "system_id": system.id,
                "system_name": system.system_name,
                "subsystem_name": system.subsystem_name,
                "pod_name": name,
                "current_version": pod.get("version") if pod else None,
                "current_checked_at": pod.get("last_checked_at") if pod else None,
                "current_status": pod.get("status") if pod else "missing",
                "current_details": (
                    pod.get("message")
                    if pod
                    else "ה-Pod לא נמצא במצב הנוכחי"
                ),
            })
        return entities

    @staticmethod
    def _system_entity(system: System) -> dict:
        return {
            "kind": "system",
            "system_id": system.id,
            "system_name": system.system_name,
            "subsystem_name": system.subsystem_name,
            "pod_name": "",
            "current_version": system.latest_version,
            "current_checked_at": utc_iso(system.last_checked_at),
            "current_status": system.last_status,
            "current_details": "",
        }

    def _comparison_row(
        self,
        entity: dict,
        selected_date: date,
        *,
        excluded_execution_id: int | None = None,
    ) -> dict:
        historical, historical_match = self._historical_row(
            entity,
            selected_date,
            excluded_execution_id=excluded_execution_id,
        )
        current_version = entity.get("current_version")
        historical_version = self._history_version(historical)
        if current_version is None or current_version == "":
            change = "missing_current"
            details = "גרסה נוכחית חסרה"
        elif historical is None:
            change = "missing_historical"
            historical_version = "-"
            details = self.NO_PREVIOUS_DETAILS
        elif historical_version is None or historical_version == "":
            change = "missing_historical"
            historical_version = "-"
            details = (
                self.PREVIOUS_DETAILS
                if historical_match == "previous"
                else self.MISSING_VERSION_DETAILS
            )
        elif str(current_version) == str(historical_version):
            change = "no_change"
            details = (
                self.PREVIOUS_DETAILS
                if historical_match == "previous"
                else self.SUCCESS_DETAILS
            )
        else:
            change = "changed"
            details = (
                self.PREVIOUS_DETAILS
                if historical_match == "previous"
                else self.SUCCESS_DETAILS
            )
        return {
            "system_id": entity["system_id"],
            "system_name": entity["system_name"],
            "subsystem_name": entity["subsystem_name"],
            "pod_name": entity.get("pod_name") or "",
            "current_version": current_version,
            "current_checked_at": entity.get("current_checked_at"),
            "historical_version": historical_version,
            "historical_checked_at": utc_iso(historical.checked_at) if historical else None,
            "selected_date": selected_date.isoformat(),
            "change": change,
            "details": details,
            "current_status": entity.get("current_status"),
            "historical_status": historical.status if historical else None,
            "historical_match": historical_match,
        }

    def _historical_row(
        self,
        entity: dict,
        selected_date: date,
        *,
        excluded_execution_id: int | None = None,
    ) -> tuple[VersionHistory | None, str]:
        start = (
            datetime.combine(selected_date, time.min)
            .replace(tzinfo=ISRAEL_TZ)
            .astimezone(timezone.utc)
        )
        end = (
            datetime.combine(selected_date, time.max)
            .replace(tzinfo=ISRAEL_TZ)
            .astimezone(timezone.utc)
        )
        entity_conditions = [VersionHistory.system_id == entity["system_id"]]
        pod_name = entity.get("pod_name") or None
        if pod_name:
            entity_conditions.append(VersionHistory.pod_name == pod_name)
        else:
            entity_conditions.append(VersionHistory.pod_name.is_(None))
        if excluded_execution_id is not None:
            entity_conditions.append(
                VersionHistory.execution_id != excluded_execution_id
            )

        exact = self.session.scalar(
            select(VersionHistory)
            .where(and_(
                *entity_conditions,
                VersionHistory.checked_at >= start,
                VersionHistory.checked_at <= end,
            ))
            .order_by(VersionHistory.checked_at.desc(), VersionHistory.id.desc())
        )
        if exact:
            return exact, "exact"

        previous = self.session.scalar(
            select(VersionHistory)
            .where(and_(
                *entity_conditions,
                VersionHistory.checked_at < start,
            ))
            .order_by(VersionHistory.checked_at.desc(), VersionHistory.id.desc())
        )
        return (previous, "previous") if previous else (None, "none")

    @classmethod
    def _history_version(cls, historical: VersionHistory | None) -> str | None:
        if historical is None:
            return None
        return cls._first_non_empty(
            historical.new_version,
            historical.previous_version,
        )

    @classmethod
    def _first_non_empty(cls, *values) -> str | None:
        for value in values:
            if cls._is_empty_version(value):
                continue
            return str(value).strip()
        return None

    @staticmethod
    def _is_empty_version(value) -> bool:
        if value is None:
            return True
        text = str(value).strip()
        return not text or text.lower() in {"-", "none", "null"}

    def _systems_by_id(self, system_ids: list[int]) -> dict[int, System]:
        if not system_ids:
            return {}
        systems = self.session.scalars(
            select(System).where(System.id.in_(system_ids))
        )
        return {system.id: system for system in systems}

    @staticmethod
    def _dedupe_entities(entities: list[dict]) -> list[dict]:
        seen = set()
        result = []
        for entity in entities:
            key = (entity["system_id"], entity.get("pod_name") or "")
            if key in seen:
                continue
            seen.add(key)
            result.append(entity)
        return result

    @staticmethod
    def _normalize_ids(values) -> list[int]:
        try:
            return list(dict.fromkeys(int(value) for value in values))
        except (TypeError, ValueError):
            raise ValueError("רשימת מזהים אינה חוקית")

    @staticmethod
    def _parse_date(value) -> date:
        if not value:
            raise ValueError("יש לבחור תאריך להשוואה")
        try:
            return date.fromisoformat(str(value))
        except ValueError as exc:
            raise ValueError("תאריך ההשוואה אינו חוקי") from exc
