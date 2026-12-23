"""Построчный импорт CSV через транзакционные операции CourseService."""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .exceptions import CourseTrackerError, PersistenceError, ValidationError
from .services import CourseService


@dataclass
class ImportSummary:
    accepted: int = 0
    rejected: int = 0
    errors: list[str] = field(default_factory=list)


def _validate_csv_headers(fieldnames: list[str] | None, required: set[str], label: str) -> None:
    if not fieldnames:
        raise PersistenceError(f"CSV {label}: отсутствует строка заголовков")
    if any(not isinstance(name, str) or not name.strip() for name in fieldnames):
        raise PersistenceError(f"CSV {label}: заголовки не должны быть пустыми")
    if len(set(fieldnames)) != len(fieldnames):
        raise PersistenceError(f"CSV {label}: обнаружены повторяющиеся заголовки")
    missing = required.difference(fieldnames)
    if missing:
        names = ", ".join(sorted(missing))
        raise PersistenceError(f"CSV {label}: отсутствуют обязательные столбцы: {names}")


def _validate_csv_row(row: dict) -> None:
    if None in row:
        raise ValidationError("в строке больше значений, чем заголовков")
    if any(value is None for value in row.values()):
        raise ValidationError("в строке отсутствует значение одного из столбцов")


def _record_row_error(summary: ImportSummary, line_number: int, exc: Exception) -> None:
    summary.rejected += 1
    summary.errors.append(f"строка {line_number}: {exc}")


def import_students_csv(path: str | Path, service: CourseService) -> ImportSummary:
    summary = ImportSummary()
    try:
        with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            _validate_csv_headers(
                reader.fieldnames, {"student_id", "full_name", "group_name"}, "студентов"
            )
            for row in reader:
                line_number = reader.line_num
                if not row or all(value in (None, "") for value in row.values()):
                    continue
                try:
                    _validate_csv_row(row)
                    registered_at = (
                        date.fromisoformat(row["registered_at"])
                        if row.get("registered_at", "").strip() else None
                    )
                    active_value = (row.get("is_active") or "true").strip().casefold()
                    if active_value not in {"true", "false", "1", "0", "yes", "no"}:
                        raise ValidationError("is_active должен быть true/false/1/0/yes/no")
                    is_active = active_value in {"true", "1", "yes"}
                    service.add_student(
                        row["student_id"], row["full_name"], row["group_name"],
                        registered_at=registered_at, is_active=is_active,
                    )
                    summary.accepted += 1
                except (CourseTrackerError, ValueError, TypeError, KeyError, AttributeError) as exc:
                    _record_row_error(summary, line_number, exc)
    except PersistenceError:
        raise
    except (OSError, csv.Error, UnicodeError) as exc:
        raise PersistenceError(f"Не удалось прочитать CSV студентов {path}: {exc}") from exc
    return summary


def import_submissions_csv(path: str | Path, service: CourseService) -> ImportSummary:
    summary = ImportSummary()
    try:
        with Path(path).open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            _validate_csv_headers(
                reader.fieldnames, {"student_id", "laboratory_id", "score"}, "попыток"
            )
            for row in reader:
                line_number = reader.line_num
                if not row or all(value in (None, "") for value in row.values()):
                    continue
                try:
                    _validate_csv_row(row)
                    status = (row.get("status") or "submitted").strip().casefold()
                    review_comment = (row.get("review_comment") or "").strip()
                    submitted_at = (
                        datetime.fromisoformat(row["submitted_at"])
                        if row.get("submitted_at", "").strip() else None
                    )
                    service.submit(
                        row["student_id"], row["laboratory_id"],
                        float(row["score"]), row.get("comment", ""),
                        submitted_at=submitted_at, status=status,
                        review_comment=review_comment,
                    )
                    summary.accepted += 1
                except (CourseTrackerError, ValueError, TypeError, KeyError, AttributeError) as exc:
                    _record_row_error(summary, line_number, exc)
    except PersistenceError:
        raise
    except (OSError, csv.Error, UnicodeError) as exc:
        raise PersistenceError(f"Не удалось прочитать CSV попыток {path}: {exc}") from exc
    return summary

