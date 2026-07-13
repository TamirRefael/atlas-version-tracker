from __future__ import annotations

import csv
import os
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from Backend.services.timezone_service import format_israel


VERSION_HEADERS = [
    "מערכת",
    "סביבה / Namespace",
    "Pod Name",
    "גרסה עדכנית",
    "סטטוס",
    "שינוי",
    "זמן בדיקה",
    "פרטים",
]
PROCESS_HEADERS = [
    "שם תהליך",
    "מערכות מקושרות",
    "תאריך יצירה",
    "עדכון אחרון",
    "פעיל / לא פעיל",
]
HISTORY_HEADERS = [
    "תאריך",
    "תהליך",
    "מערכת",
    "תת מערכת / שרת",
    "Pod Name",
    "גרסה קודמת",
    "גרסה חדשה",
    "שינוי",
    "סטטוס",
    "הודעה",
]
COMPARISON_HEADERS = [
    "מערכת",
    "Namespace / Subsystem",
    "Pod Name",
    "גרסה נוכחית",
    "זמן בדיקה נוכחי",
    "גרסה היסטורית",
    "זמן בדיקה היסטורי",
    "תאריך נבחר",
    "שינוי",
    "סטטוס / פרטים",
]
PROJECT_ROOT = Path(__file__).resolve().parents[2]


class ExportConfigurationError(RuntimeError):
    pass


class ExportService:
    @classmethod
    def excel(cls, rows: list[dict], export_type: str = "versions") -> BytesIO:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        title, headers, values = cls._schema(export_type)
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = title
        sheet.sheet_view.rightToLeft = True
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="0B1F3A")
            cell.alignment = Alignment(horizontal="center")
        for row in cls._export_rows(rows, export_type):
            sheet.append(values(row))
            for cell in sheet[sheet.max_row]:
                # openpyxl stores "=..." strings as live formulas; exported
                # values come from remote systems and must stay plain text.
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    cell.data_type = "s"
        for column in sheet.columns:
            content_width = max(len(str(cell.value or "")) for cell in column)
            sheet.column_dimensions[column[0].column_letter].width = min(
                max(content_width + 3, 16), 55
            )
        output = BytesIO()
        workbook.save(output)
        output.seek(0)
        return output

    @classmethod
    def pdf(cls, rows: list[dict], export_type: str = "versions") -> BytesIO:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

        _title, headers, values = cls._schema(export_type)
        font_path = cls._hebrew_font_path()
        font_name = f"AtlasHebrew-{font_path.stem}"
        if font_name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(font_name, str(font_path)))

        styles = getSampleStyleSheet()
        cell_style = ParagraphStyle(
            "AtlasRTL",
            parent=styles["Normal"],
            fontName=font_name,
            fontSize=9,
            leading=12,
            alignment=2,
            textColor=colors.HexColor("#172033"),
        )
        header_style = ParagraphStyle(
            "AtlasRTLHeader",
            parent=cell_style,
            fontSize=9,
            leading=12,
            textColor=colors.HexColor("#10243A"),
        )

        # ReportLab tables are laid out left-to-right. Reversing columns places
        # the first logical Hebrew column on the right side of the PDF.
        data = [[
            Paragraph(escape(cls._rtl_text(value)), header_style)
            for value in reversed(headers)
        ]]
        for row in cls._export_rows(rows, export_type):
            data.append([
                Paragraph(escape(cls._rtl_text(value)), cell_style)
                for value in reversed(values(row))
            ])

        output = BytesIO()
        document = SimpleDocTemplate(
            output,
            pagesize=landscape(A4),
            rightMargin=24,
            leftMargin=24,
            topMargin=24,
            bottomMargin=24,
        )
        table = Table(data, repeatRows=1, hAlign="RIGHT")
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCE8F5")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#10243A")),
            ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#9DAFC2")),
            ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#7F93A8")),
            ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 7),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            (
                "ROWBACKGROUNDS",
                (0, 1),
                (-1, -1),
                [colors.white, colors.HexColor("#F5F8FB")],
            ),
        ]))
        document.build([table])
        output.seek(0)
        return output

    @classmethod
    def csv(cls, rows: list[dict], export_type: str = "versions") -> BytesIO:
        _title, headers, values = cls._schema(export_type)
        output = BytesIO()
        writer = csv.writer(_Utf8TextWriter(output))
        writer.writerow(headers)
        for row in cls._export_rows(rows, export_type):
            writer.writerow([
                cls._csv_safe(value) for value in values(row)
            ])
        output.seek(0)
        return output

    @staticmethod
    def _csv_safe(value: str) -> str:
        """Neutralize spreadsheet formula injection in CSV cells.

        Excel evaluates cells starting with = + - @ when opening a CSV, so
        such values (which originate from remote system output) get the
        standard apostrophe prefix. A lone "-" placeholder stays as-is.
        """
        text = str(value)
        if text and text != "-" and text[0] in "=+-@\t\r":
            return "'" + text
        return text

    @staticmethod
    def _schema(export_type: str):
        if export_type == "versions":
            return "גרסאות", VERSION_HEADERS, ExportService._version_values
        if export_type == "processes":
            return "תהליכים", PROCESS_HEADERS, ExportService._process_values
        if export_type == "history":
            return "היסטוריה", HISTORY_HEADERS, ExportService._history_values
        if export_type == "comparison":
            return "השוואת גרסאות", COMPARISON_HEADERS, ExportService._comparison_values
        raise ValueError(f"Unsupported export type: {export_type}")

    @staticmethod
    def _export_rows(rows: list[dict], export_type: str) -> list[dict]:
        if export_type != "versions":
            return rows
        expanded: list[dict] = []
        for row in rows:
            if not ExportService._is_openshift_row(row):
                expanded.append({**row, "pod_name": row.get("pod_name") or ""})
                continue
            if row.get("pod_name"):
                expanded.append(row)
                continue
            pods = row.get("visible_pod_results") or row.get("pod_results") or []
            if not pods:
                # A never-checked or persistently failing OpenShift system
                # must still appear in the export instead of vanishing.
                expanded.append({**row, "pod_name": ""})
                continue
            for pod in pods:
                expanded.append({
                    "system_name": row.get("system_name"),
                    "subsystem_name": row.get("subsystem_name"),
                    "pod_name": pod.get("name") or pod.get("pod_name") or "",
                    "version": pod.get("version"),
                    "status": pod.get("status") or row.get("status") or row.get("last_status"),
                    "is_changed": bool(pod.get("is_changed")),
                    "last_checked_at": pod.get("last_checked_at") or row.get("last_checked_at"),
                    "details": pod.get("message") or pod.get("details") or "",
                })
        return expanded

    @staticmethod
    def _is_openshift_row(row: dict) -> bool:
        return row.get("connection_type") == "OPENSHIFT_PODS"

    STATUS_LABELS = {
        "success": "הצלחה",
        "partial": "חלקי",
        "failed": "נכשל",
        "error": "שגיאה",
        "not_checked": "לא נבדק",
        "sa": "SA",
    }

    @staticmethod
    def _version_values(row: dict) -> list[str]:
        raw_status = row.get("status") or row.get("last_status")
        status = ExportService.STATUS_LABELS.get(
            raw_status, str(raw_status or "")
        )
        return [
            str(row.get("system_name") or ""),
            str(row.get("subsystem_name") or ""),
            str(row.get("pod_name") or ""),
            str(row.get("version") or row.get("latest_version") or ""),
            status,
            "השתנה" if row.get("is_changed") else "ללא שינוי",
            ExportService._format_date(row.get("last_checked_at")),
            str(row.get("details") or row.get("message") or ""),
        ]

    @staticmethod
    def _process_values(row: dict) -> list[str]:
        system_names = row.get("linked_system_labels")
        if not system_names:
            systems = row.get("systems") or []
            system_names = [
                str(system.get("system_name") or "")
                for system in systems
                if isinstance(system, dict)
            ]
        return [
            str(row.get("process_name") or ""),
            ", ".join(system_names),
            ExportService._format_date(row.get("created_at")),
            ExportService._format_date(row.get("updated_at")),
            "פעיל" if row.get("is_active") else "לא פעיל",
        ]

    @staticmethod
    def _history_values(row: dict) -> list[str]:
        status = ExportService.STATUS_LABELS.get(
            row.get("status"), str(row.get("status") or "")
        )
        return [
            ExportService._format_date(row.get("checked_at")),
            str(row.get("process_name") or "בדיקה ידנית"),
            str(row.get("system_name") or ""),
            str(row.get("subsystem_name") or ""),
            str(row.get("pod_name") or ""),
            str(row.get("previous_version") or ""),
            str(row.get("new_version") or ""),
            "השתנה" if row.get("is_changed") else "ללא שינוי",
            status,
            str(row.get("message") or ""),
        ]

    @staticmethod
    def _comparison_values(row: dict) -> list[str]:
        change = {
            "no_change": "ללא שינוי",
            "changed": "השתנה",
            "missing_historical": "חסרה בדיקה היסטורית",
            "missing_current": "חסרה גרסה נוכחית",
        }.get(row.get("change"), str(row.get("change") or ""))
        status = ExportService.STATUS_LABELS.get(
            row.get("current_status"),
            str(row.get("current_status") or ""),
        )
        details = str(row.get("details") or "")
        status_details = " | ".join(
            value for value in (status, details) if value
        )
        return [
            str(row.get("system_name") or ""),
            str(row.get("subsystem_name") or ""),
            str(row.get("pod_name") or ""),
            str(row.get("current_version") or ""),
            ExportService._format_date(row.get("current_checked_at")),
            str(row.get("historical_version") or ""),
            ExportService._format_date(row.get("historical_checked_at")),
            str(row.get("selected_date") or ""),
            change,
            status_details,
        ]

    @staticmethod
    def _format_date(value) -> str:
        if not value:
            return ""
        return format_israel(value)

    @staticmethod
    def _rtl_text(value) -> str:
        try:
            from bidi.algorithm import get_display
        except ImportError as exc:
            raise ExportConfigurationError(
                "חסרה חבילת python-bidi הנדרשת לייצוא PDF בעברית. "
                "יש להתקין מחדש את requirements.txt."
            ) from exc
        return get_display(str(value or ""), base_dir="R")

    @staticmethod
    def _hebrew_font_path() -> Path:
        configured = os.environ.get("ATLAS_PDF_FONT_PATH", "").strip()
        candidates = [
            Path(configured) if configured else None,
            PROJECT_ROOT / "Backend" / "static" / "fonts" / "DejaVuSans.ttf",
            PROJECT_ROOT / "Frontend" / "static" / "fonts" / "DejaVuSans.ttf",
            Path(r"C:\Windows\Fonts\arial.ttf"),
            Path(r"C:\Windows\Fonts\David.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ]
        for candidate in candidates:
            if candidate and candidate.is_file():
                return candidate
        raise ExportConfigurationError(
            "לא נמצא גופן מקומי התומך בעברית עבור PDF. "
            "יש להגדיר ATLAS_PDF_FONT_PATH או להתקין DejaVu Sans."
        )


class _Utf8TextWriter:
    def __init__(self, stream: BytesIO):
        self.stream = stream

    def write(self, value: str) -> int:
        encoded = (
            value.encode("utf-8-sig")
            if self.stream.tell() == 0
            else value.encode("utf-8")
        )
        self.stream.write(encoded)
        return len(value)
