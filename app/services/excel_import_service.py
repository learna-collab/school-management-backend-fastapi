from datetime import date, datetime
from io import BytesIO

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils.datetime import from_excel


class ExcelImportService:
    @staticmethod
    def _normalise_date(value):
        """Convert Excel dates and common valid date strings to date objects.

        Day-first parsing is used for ambiguous slash-separated dates, matching
        the common Nigerian DD/MM/YYYY convention. Native Excel dates and ISO
        dates are preserved without ambiguity.
        """
        if value is None or value == "":
            return value
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            try:
                converted = from_excel(value)
                return converted.date() if isinstance(converted, datetime) else converted
            except (TypeError, ValueError, OverflowError):
                return value
        if isinstance(value, str):
            cleaned = value.strip()
            if not cleaned:
                return value
            try:
                # Parse ISO/year-first formats before day-first fallback so
                # 2026-12-02 is never misread as 12 February 2026.
                try:
                    return datetime.fromisoformat(cleaned.replace("Z", "+00:00")).date()
                except ValueError:
                    pass
                for date_format in ("%Y/%m/%d", "%Y.%m.%d"):
                    try:
                        return datetime.strptime(cleaned, date_format).date()
                    except ValueError:
                        continue
                parsed = pd.to_datetime(cleaned, dayfirst=True, errors="raise")
                return parsed.date()
            except (TypeError, ValueError, OverflowError):
                return value
        return value

    # ==================================================
    # STUDENTS
    # ==================================================

    def read_students(self, file):
        workbook = load_workbook(
            BytesIO(file),
        )

        sheet = workbook.active

        students = []

        for row in sheet.iter_rows(
            min_row=2,
            values_only=True,
        ):
            if not any(row):
                continue

            students.append(
                {
                    "first_name": str(row[0]).strip() if row[0] else "",
                    "last_name": str(row[1]).strip() if row[1] else "",
                    "email": str(row[2]).strip().lower() if row[2] else "",
                    "gender": str(row[3]).strip().upper() if row[3] else "",
                    "date_of_birth": self._normalise_date(row[4]),
                    "admission_date": self._normalise_date(row[5]),
                    "class_name": str(row[6]).strip() if row[6] else "",
                }
            )

        return students

    # ==================================================
    # TEACHERS
    # ==================================================

    def read_teachers(self, file):
        workbook = load_workbook(
            BytesIO(file),
        )

        sheet = workbook.active

        teachers = []

        for row in sheet.iter_rows(
            min_row=2,
            values_only=True,
        ):
            if not any(row):
                continue

            teachers.append(
                {
                    "first_name": str(row[0]).strip() if row[0] else "",
                    "last_name": str(row[1]).strip() if row[1] else "",
                    "email": str(row[2]).strip().lower() if row[2] else "",
                    "qualification": str(row[3]).strip() if row[3] else "",
                    "specialization": str(row[4]).strip() if row[4] else "",
                    "hire_date": self._normalise_date(row[5]),
                    "class_name": str(row[6]).strip() if row[6] else "",
                }
            )

        return teachers


excel_import_service = ExcelImportService()
