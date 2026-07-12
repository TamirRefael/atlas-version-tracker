from __future__ import annotations

from sqlalchemy import delete, select

from Backend.models import PodVersionState, ProcessPodSelection
from Backend.services.timezone_service import utc_now


class PodResultService:
    @staticmethod
    def list_for_system(session, system_id: int) -> list[dict]:
        states = session.scalars(
            select(PodVersionState)
            .where(PodVersionState.system_id == system_id)
            .order_by(PodVersionState.pod_name)
        )
        return [state.to_dict() for state in states]

    @classmethod
    def map_for_systems(cls, session, system_ids: list[int]) -> dict[int, list[dict]]:
        if not system_ids:
            return {}
        states = session.scalars(
            select(PodVersionState)
            .where(PodVersionState.system_id.in_(system_ids))
            .order_by(PodVersionState.system_id, PodVersionState.pod_name)
        )
        results: dict[int, list[dict]] = {}
        for state in states:
            results.setdefault(state.system_id, []).append(state.to_dict())
        return results

    @staticmethod
    def selected_for_process(
        session,
        process_id: int | None,
        system_id: int,
    ) -> list[str] | None:
        if not process_id:
            return None
        names = list(session.scalars(
            select(ProcessPodSelection.pod_name)
            .where(
                ProcessPodSelection.process_id == process_id,
                ProcessPodSelection.system_id == system_id,
            )
            .order_by(ProcessPodSelection.id)
        ))
        return names or None

    @staticmethod
    def replace_process_selections(
        session,
        process_id: int,
        selections: dict[int, list[str]],
    ) -> None:
        session.execute(
            delete(ProcessPodSelection).where(
                ProcessPodSelection.process_id == process_id
            )
        )
        for system_id, pod_names in selections.items():
            for pod_name in dict.fromkeys(pod_names):
                session.add(ProcessPodSelection(
                    process_id=process_id,
                    system_id=system_id,
                    pod_name=pod_name,
                ))

    @staticmethod
    def apply_results(
        session,
        system_id: int,
        pod_results: list[dict],
        *,
        replace_all: bool,
    ) -> bool:
        existing = {
            state.pod_name: state
            for state in session.scalars(
                select(PodVersionState).where(
                    PodVersionState.system_id == system_id
                )
            )
        }
        checked_at = utc_now()
        seen = set()
        any_changed = False
        for pod in pod_results:
            name = str(pod.get("name", "")).strip()
            if not name:
                continue
            seen.add(name)
            state = existing.get(name)
            if state is None:
                state = PodVersionState(system_id=system_id, pod_name=name)
                session.add(state)
            version = (
                str(pod["version"]).strip()
                if pod.get("version") is not None
                else None
            )
            changed = (
                state.version is not None
                and version is not None
                and state.version != version
            )
            any_changed = any_changed or changed
            state.version = version
            state.status = str(pod.get("status", "not_checked"))
            state.message = str(pod.get("message") or "")
            state.is_changed = changed
            state.last_checked_at = checked_at

        if replace_all:
            for name, state in existing.items():
                if name not in seen:
                    session.delete(state)
        return any_changed
