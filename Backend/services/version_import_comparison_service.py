from __future__ import annotations

from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from sqlalchemy import select

from Backend.models import System
from Backend.services.comparison_rows import comparison_row
from Backend.services.export_service import VERSION_HEADERS
from Backend.services.pod_result_service import PodResultService
from Backend.services.timezone_service import ISRAEL_TZ, utc_iso


class VersionImportComparisonService:
    """Compare an Atlas versions export with current state.

    The imported workbook itself is never persisted; the fresh version check
    that the import triggers is recorded through the regular check-run flow.
    """

    SHEET_TITLE = "גרסאות"
    MAX_FILE_BYTES = 10 * 1024 * 1024
    MAX_ROWS = 10_000
    INVALID_FORMAT = (
        "הקובץ אינו ייצוא גרסאות תקין של Atlas. "
        "יש להעלות קובץ Excel שיוצא מעמוד הגרסאות."
    )

    def __init__(self, session):
        self.session = session

    def compare_upload(self, uploaded_file) -> list[dict]:
        return self.compare_rows(self.parse_upload(uploaded_file))

    def parse_upload(self, uploaded_file) -> list[dict]:
        if uploaded_file is None or not uploaded_file.filename:
            raise ValueError("יש לבחור קובץ Excel לייבוא")
        if Path(uploaded_file.filename).suffix.lower() != ".xlsx":
            raise ValueError("ניתן להעלות רק קובץ Excel מסוג .xlsx שיוצא מ-Atlas")

        content = uploaded_file.stream.read(self.MAX_FILE_BYTES + 1)
        if len(content) > self.MAX_FILE_BYTES:
            raise ValueError("קובץ ה-Excel גדול מדי. הגודל המרבי הוא 10MB")
        if not content:
            raise ValueError(self.INVALID_FORMAT)

        imported_rows = self._read_rows(content)
        if not imported_rows:
            raise ValueError("קובץ ייצוא הגרסאות של Atlas אינו מכיל שורות להשוואה")
        return imported_rows

    def checkable_systems(
        self,
        imported_rows: list[dict],
    ) -> tuple[list[System], dict[int, list[str] | None]]:
        """Resolve imported rows to the active systems a real check can cover.

        Rows that no longer match a single current system (or an existing pod)
        are skipped here and reported as "missing" by the comparison itself.
        """
        system_index, pod_index = self._current_state()
        matched: dict[int, System] = {}
        pod_selections: dict[int, list[str] | None] = {}
        for imported in imported_rows:
            key = self._key(
                imported["system_name"],
                imported["subsystem_name"],
            )
            pod_name = imported["pod_name"]
            if pod_name:
                current = pod_index.get((*key, self._normalize(pod_name)))
                if current is None:
                    continue
                system, pod = current
                if not system.is_active:
                    continue
                matched.setdefault(system.id, system)
                names = pod_selections.setdefault(system.id, [])
                if pod["name"] not in names:
                    names.append(pod["name"])
                continue
            candidates = [
                system
                for system in system_index.get(key, [])
                if system.connection_type != "OPENSHIFT_PODS"
            ]
            if len(candidates) != 1 or not candidates[0].is_active:
                continue
            matched.setdefault(candidates[0].id, candidates[0])
        return list(matched.values()), pod_selections

    def _read_rows(self, content: bytes) -> list[dict]:
        try:
            workbook = load_workbook(
                BytesIO(content),
                read_only=True,
                data_only=True,
            )
        except (
            InvalidFileException,
            BadZipFile,
            OSError,
            ValueError,
            KeyError,
            EOFError,
        ):
            raise ValueError(self.INVALID_FORMAT)

        try:
            if workbook.sheetnames != [self.SHEET_TITLE]:
                raise ValueError(self.INVALID_FORMAT)
            sheet = workbook[self.SHEET_TITLE]
            rows = sheet.iter_rows(values_only=True)
            headers = next(rows, None)
            if list(headers or []) != VERSION_HEADERS:
                raise ValueError(self.INVALID_FORMAT)

            imported = []
            for row_number, values in enumerate(rows, start=2):
                if row_number > self.MAX_ROWS + 1:
                    raise ValueError(
                        f"קובץ ה-Excel מכיל יותר מ-{self.MAX_ROWS:,} שורות"
                    )
                values = list(values[:len(VERSION_HEADERS)])
                values.extend([None] * (len(VERSION_HEADERS) - len(values)))
                if not any(self._text(value) for value in values):
                    continue
                system_name = self._text(values[0])
                subsystem_name = self._text(values[1])
                version = self._text(values[3])
                if not system_name or not subsystem_name:
                    raise ValueError(
                        f"שורה {row_number} אינה תקינה: "
                        "חובה למלא מערכת ו-Namespace / Subsystem"
                    )
                # An empty version cell is legitimate: Atlas exports systems
                # that were never checked (or failed) with a blank version.
                imported.append({
                    "system_name": system_name,
                    "subsystem_name": subsystem_name,
                    "pod_name": self._text(values[2]),
                    "version": version,
                    "checked_at": self._check_time(values[6]),
                })
            return imported
        finally:
            workbook.close()

    def compare_rows(self, imported_rows: list[dict]) -> list[dict]:
        system_index, pod_index = self._current_state()
        results = []
        for imported in imported_rows:
            pod_name = imported["pod_name"]
            if pod_name:
                current = pod_index.get((
                    *self._key(
                        imported["system_name"],
                        imported["subsystem_name"],
                    ),
                    self._normalize(pod_name),
                ))
                results.append(self._pod_result(imported, current))
                continue

            matches = [
                system
                for system in system_index.get(
                    self._key(
                        imported["system_name"],
                        imported["subsystem_name"],
                    ),
                    [],
                )
                if system.connection_type != "OPENSHIFT_PODS"
            ]
            results.append(self._system_result(imported, matches))
        return results

    def _current_state(
        self,
    ) -> tuple[dict[tuple[str, str], list[System]], dict[tuple, tuple]]:
        systems = list(self.session.scalars(select(System)))
        system_index: dict[tuple[str, str], list[System]] = {}
        for system in systems:
            key = self._key(system.system_name, system.subsystem_name)
            system_index.setdefault(key, []).append(system)

        pod_system_ids = [
            system.id
            for system in systems
            if system.connection_type == "OPENSHIFT_PODS"
        ]
        pod_results = PodResultService.map_for_systems(
            self.session,
            pod_system_ids,
        )
        pod_index = {
            (
                *self._key(system.system_name, system.subsystem_name),
                self._normalize(pod["name"]),
            ): (system, pod)
            for system in systems
            if system.connection_type == "OPENSHIFT_PODS"
            for pod in pod_results.get(system.id, [])
        }
        return system_index, pod_index

    def _pod_result(self, imported: dict, current) -> dict:
        if current is None:
            return self._result(
                imported,
                current_version="-",
                current_checked_at=None,
                current_status="missing",
                details=(
                    "המערכת או ה-Pod שיובאו אינם קיימים עוד ב-Atlas "
                    "(התאמה לפי מערכת, Namespace ו-Pod)"
                ),
            )
        system, pod = current
        return self._result(
            imported,
            system_id=system.id,
            current_version=pod.get("version"),
            current_checked_at=pod.get("last_checked_at"),
            current_status=pod.get("status"),
        )

    def _system_result(self, imported: dict, matches: list[System]) -> dict:
        if not matches:
            return self._result(
                imported,
                current_version="-",
                current_checked_at=None,
                current_status="missing",
                details=(
                    "המערכת שיובאה אינה קיימת עוד ב-Atlas "
                    "(התאמה לפי מערכת ו-Namespace / Subsystem)"
                ),
            )
        if len(matches) > 1:
            return self._result(
                imported,
                current_version="-",
                current_checked_at=None,
                current_status="missing",
                details=(
                    "לא ניתן לזהות מערכת נוכחית יחידה: קיימות מספר מערכות "
                    "עם אותו שם ו-Namespace / Subsystem"
                ),
            )
        system = matches[0]
        return self._result(
            imported,
            system_id=system.id,
            current_version=system.latest_version,
            current_checked_at=utc_iso(system.last_checked_at),
            current_status=system.last_status,
        )

    @staticmethod
    def _result(
        imported: dict,
        *,
        system_id=None,
        current_version=None,
        current_checked_at=None,
        current_status=None,
        details=None,
    ) -> dict:
        historical_version = imported["version"]
        if not historical_version:
            historical_version = "-"
            change = "missing_historical"
            details = "בשורה שיובאה אין גרסה להשוואה"
            if current_version is None or str(current_version).strip() == "":
                current_version = "-"
        elif details:
            change = "missing_current"
        elif current_version is None or str(current_version).strip() == "":
            current_version = "-"
            change = "missing_current"
            details = "אין גרסה נוכחית זמינה ב-Atlas"
        elif str(current_version) == str(historical_version):
            change = "no_change"
            details = "ההשוואה לקובץ המיובא בוצעה בהצלחה"
        else:
            change = "changed"
            details = "ההשוואה לקובץ המיובא בוצעה בהצלחה"
        return comparison_row(
            system_id=system_id,
            system_name=imported["system_name"],
            subsystem_name=imported["subsystem_name"],
            pod_name=imported["pod_name"],
            current_version=current_version,
            current_checked_at=current_checked_at,
            historical_version=historical_version,
            historical_checked_at=imported["checked_at"],
            selected_date="",
            change=change,
            details=details,
            current_status=current_status,
            historical_status=None,
            historical_match="imported",
        )

    @staticmethod
    def _check_time(value) -> str | None:
        if value is None or str(value).strip() == "":
            return None
        if isinstance(value, datetime):
            parsed = value
        else:
            text = str(value).strip()
            parsed = None
            for date_format in ("%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
                try:
                    parsed = datetime.strptime(text, date_format)
                    break
                except ValueError:
                    continue
            if parsed is None:
                return text
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ISRAEL_TZ)
        return utc_iso(parsed)

    @staticmethod
    def _text(value) -> str:
        return "" if value is None else str(value).strip()

    @classmethod
    def _key(cls, system_name, subsystem_name) -> tuple[str, str]:
        return cls._normalize(system_name), cls._normalize(subsystem_name)

    @staticmethod
    def _normalize(value) -> str:
        return " ".join(str(value or "").split()).casefold()
