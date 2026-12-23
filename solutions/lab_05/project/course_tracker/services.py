"""Сервисный слой: компактная история отмены, отчёты и анализ памяти."""

from __future__ import annotations

import json
import logging
import math
import subprocess
import sys
import time
import tracemalloc
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from functools import wraps
from pathlib import Path
from sys import getsizeof
from typing import Callable, Iterator, TypeVar

from .exceptions import SnapshotError, ValidationError
from .models import Course, Laboratory, Student, Submission

logger = logging.getLogger("course_tracker")
_F = TypeVar("_F", bound=Callable)
UndoAction = Callable[[], None]


def _percentage(score: float, maximum: float) -> float:
    """Нормирует балл без промежуточного переполнения 100 * score."""
    return (score / maximum) * 100.0


def _safe_mean(values) -> float:
    """Инкрементальное среднее: не переполняет промежуточную сумму конечных float."""
    average = 0.0
    count = 0
    for value in values:
        count += 1
        average += (value - average) / count
    return average


def log_operation(function: _F) -> _F:
    """Журналирует длительность и исключения; детали исключений идут только в файл."""
    @wraps(function)
    def wrapper(*args, **kwargs):
        started = time.perf_counter()
        try:
            result = function(*args, **kwargs)
        except Exception:
            logger.exception("Ошибка операции %s", function.__name__)
            raise
        logger.info(
            "Операция %s выполнена за %.6f с",
            function.__name__, time.perf_counter() - started,
        )
        return result
    return wrapper  # type: ignore[return-value]


@dataclass(frozen=True)
class _UndoEntry:
    label: str
    action: UndoAction


class CourseService:
    """Прикладные операции курса с ограниченным журналом обратных действий."""

    MAX_UNDO_HISTORY = 500

    def __init__(
        self,
        course: Course | None = None,
        *,
        memory_tracking_complete: bool | None = None,
    ):
        tracing_was_active = tracemalloc.is_tracing()
        if not tracing_was_active:
            tracemalloc.start()
        self.course = course if course is not None else Course()
        self._undo_stack: list[_UndoEntry] = []
        self._manual_snapshot: dict | None = None
        # Для нового Course трассировка стартует до его создания. Для внешнего
        # объекта полнота не предполагается без явной гарантии вызывающего кода.
        self._tracing_started_before_course_load = (
            course is None or (tracing_was_active and memory_tracking_complete is True)
        )

    @contextmanager
    def transaction(self, label: str, inverse_action: UndoAction) -> Iterator[None]:
        """Откатывает одну операцию её обратным действием и хранит его для undo."""
        try:
            yield
        except BaseException:
            try:
                inverse_action()
            except Exception:
                logger.exception("Не удалось выполнить аварийный откат операции %s", label)
                raise
            logger.warning("Транзакция отменена: %s", label)
            raise
        else:
            self._push_undo(_UndoEntry(label, inverse_action))

    def _push_undo(self, entry: _UndoEntry) -> None:
        self._undo_stack.append(entry)
        if len(self._undo_stack) > self.MAX_UNDO_HISTORY:
            del self._undo_stack[0]

    @log_operation
    def add_student(
        self, student_id: str, full_name: str, group_name: str,
        registered_at: date | str | None = None, is_active: bool = True,
    ) -> Student:
        student = Student(
            student_id, full_name, group_name,
            date.today() if registered_at is None else registered_at,
            is_active,
        )
        inverse = lambda: self.course._remove_student_if_same(student)
        with self.transaction("add_student", inverse):
            self.course.add_student(student)
        return self.course.get_student(student_id)

    @log_operation
    def add_laboratory(
        self, laboratory_id: str, title: str, max_score: float,
        deadline: str | date, tags: str = "", description: str = "",
    ) -> Laboratory:
        if not isinstance(tags, str):
            raise ValidationError("Теги должны передаваться строкой через запятую")
        if tags.strip():
            raw_tags = tags.split(",")
            if any(not part.strip() for part in raw_tags):
                raise ValidationError("В списке тегов нет пустых элементов")
            normalized_tags = frozenset(part.strip() for part in raw_tags)
        else:
            normalized_tags = frozenset()
        laboratory = Laboratory(
            laboratory_id, title, description, max_score, deadline, normalized_tags
        )
        inverse = lambda: self.course._remove_laboratory_if_same(laboratory)
        with self.transaction("add_laboratory", inverse):
            self.course.add_laboratory(laboratory)
        return self.course.get_laboratory(laboratory_id)

    @log_operation
    def set_student_active(self, student_id: str, is_active: bool) -> Student:
        if type(is_active) is not bool:
            raise ValidationError("Признак активности должен быть bool")
        student = self.course.get_student(student_id)
        previous = student.is_active
        inverse = lambda: student._set_active(previous)
        with self.transaction("set_student_active", inverse):
            student._set_active(is_active)
        return student

    @log_operation
    def submit(
        self, student_id: str, laboratory_id: str, score: float,
        comment: str = "", submitted_at: datetime | None = None,
        status: str = "submitted", review_comment: str = "",
    ) -> Submission:
        created: list[Submission] = []

        def inverse() -> None:
            if created:
                self.course._remove_submission_if_same(student_id, created[0])

        with self.transaction("submit", inverse):
            created.append(self.course.add_submission(
                student_id, laboratory_id, score, comment, submitted_at,
                status, review_comment,
            ))
        return created[0]

    @log_operation
    def change_submission_status(
        self, student_id: str, laboratory_id: str, attempt: int,
        status: str, reason: str = "",
    ) -> Submission:
        old = self.course.get_submission(student_id, laboratory_id, attempt)
        replacement: list[Submission] = []

        def inverse() -> None:
            if replacement:
                self.course._restore_submission(student_id, replacement[0], old)

        with self.transaction("change_submission_status", inverse):
            replacement.append(self.course.set_submission_status(
                student_id, laboratory_id, attempt, status, reason
            ))
        return replacement[0]

    def snapshot_create(self) -> None:
        self._manual_snapshot = self.course.to_dict()

    def snapshot_restore(self) -> None:
        if self._manual_snapshot is None:
            raise SnapshotError("Сначала создайте снимок: snapshot create")
        before = self.course.to_dict()
        # Восстановление всего курса является барьером истории: старые обратные
        # действия относились к состоянию, которое сейчас заменяется целиком.
        # Оставляем ровно один обратный снимок, иначе серия restore могла бы
        # удерживать сотни полных копий курса в памяти.
        self.course.load_dict(self._manual_snapshot)
        self._undo_stack.clear()
        self._push_undo(_UndoEntry(
            "snapshot_restore", lambda state=before: self.course.load_dict(state)
        ))

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        entry = self._undo_stack.pop()
        try:
            entry.action()
        except BaseException:
            self._undo_stack.append(entry)
            raise
        logger.info("Отменена операция %s", entry.label)
        return True

    def student_report(
        self, student_id: str, include_submissions: bool = True,
        include_missing: bool = True,
    ) -> dict:
        if type(include_submissions) is not bool or type(include_missing) is not bool:
            raise ValidationError("Флаги состава отчёта должны иметь тип bool")
        student = self.course.get_student(student_id)

        # Агрегируем историю одним проходом. В компактном режиме не создаются
        # промежуточные списки всех попыток/процентов и не копируется история.
        attempts_count = 0
        accepted_attempts_count = 0
        average_score = 0.0
        average_percentage = 0.0
        best_score = 0.0
        best_percentage = 0.0
        best_accepted: tuple[Submission, float] | None = None
        completed_labs: set[str] = set()

        for item in student:
            laboratory = self.course.get_laboratory(item.laboratory_id)
            percentage = _percentage(item.score, laboratory.max_score)
            attempts_count += 1
            average_score += (item.score - average_score) / attempts_count
            average_percentage += (percentage - average_percentage) / attempts_count
            best_score = max(best_score, item.score)
            best_percentage = max(best_percentage, percentage)

            if item.status == "accepted":
                accepted_attempts_count += 1
                completed_labs.add(item.laboratory_id)
                if best_accepted is None or percentage > best_accepted[1]:
                    best_accepted = (item, percentage)

        report = {
            "student_id": student.student_id,
            "full_name": student.full_name,
            "group_name": student.group_name,
            "active": student.is_active,
            "attempts_count": attempts_count,
            "accepted_attempts_count": accepted_attempts_count,
            "best_score": best_score,
            "average_score": average_score,
            "best_percentage": best_percentage,
            "average_percentage": average_percentage,
            "best_accepted_score": best_accepted[0].score if best_accepted else None,
            "best_accepted_lab_id": best_accepted[0].laboratory_id if best_accepted else None,
            "best_accepted_percentage": best_accepted[1] if best_accepted else None,
            "completed_count": len(completed_labs),
            "laboratory_count": self.course.laboratory_count,
            "progress_percent": (
                100.0 * len(completed_labs) / self.course.laboratory_count
                if self.course.laboratory_count else 0.0
            ),
        }
        if include_missing:
            report["missing_labs"] = [
                lab.laboratory_id for lab in self.course.laboratories
                if lab.laboratory_id not in completed_labs
            ]
        if include_submissions:
            report["submissions"] = list(student)
        return report

    def iter_student_reports(
        self, include_submissions: bool = False, include_missing: bool = False,
    ):
        """Лениво создаёт отчёты; компактный режим не копирует историю и пропуски."""
        for student in self.course:
            yield self.student_report(
                student.student_id,
                include_submissions=include_submissions,
                include_missing=include_missing,
            )

    @staticmethod
    def _bucket(percent: float) -> str:
        if percent < 50.0:
            return "<50%"
        if percent < 70.0:
            return "50–<70%"
        if percent < 90.0:
            return "70–<90%"
        return "90–100%"

    def group_report(self) -> dict:
        reports = list(self.iter_student_reports())
        group_stats: dict[str, dict] = {}
        student_to_group: dict[str, str] = {}
        for row in reports:
            group_name = row["group_name"]
            student_to_group[row["student_id"]] = group_name
            group_stats.setdefault(group_name, {
                "student_count": 0,
                "ranked_student_count": 0,
                "attempt_count": 0,
                "average_score": 0.0,
                "average_attempt_percentage": 0.0,
                "average_accepted_percentage": 0.0,
                "distribution": {"<50%": 0, "50–<70%": 0, "70–<90%": 0, "90–100%": 0},
            })["student_count"] += 1

        total_attempts = 0
        average_score = 0.0
        average_attempt_percentage = 0.0
        for submission in self.course.iter_submissions():
            lab = self.course.get_laboratory(submission.laboratory_id)
            percent = _percentage(submission.score, lab.max_score)
            group = group_stats[student_to_group[submission.student_id]]
            total_attempts += 1
            average_score += (submission.score - average_score) / total_attempts
            average_attempt_percentage += (percent - average_attempt_percentage) / total_attempts
            group["attempt_count"] += 1
            count = group["attempt_count"]
            group["average_score"] += (submission.score - group["average_score"]) / count
            group["average_attempt_percentage"] += (
                percent - group["average_attempt_percentage"]
            ) / count

        # Распределение и рейтинг групп считают каждого студента один раз:
        # используется его лучший ПРИНЯТЫЙ процент. Неуспешные/непроверенные
        # попытки не дают студенту место в рейтинговом распределении.
        ranked_student_count = 0
        average_accepted_percentage = 0.0
        for row in reports:
            best = row["best_accepted_percentage"]
            if best is None:
                continue
            ranked_student_count += 1
            average_accepted_percentage += (
                best - average_accepted_percentage
            ) / ranked_student_count
            bucket = self._bucket(best)
            group = group_stats[row["group_name"]]
            group["ranked_student_count"] += 1
            count = group["ranked_student_count"]
            group["average_accepted_percentage"] += (
                best - group["average_accepted_percentage"]
            ) / count
            group["distribution"][bucket] += 1

        distribution = {"<50%": 0, "50–<70%": 0, "70–<90%": 0, "90–100%": 0}
        for stats in group_stats.values():
            for label, amount in stats["distribution"].items():
                distribution[label] += amount

        return {
            "student_count": len(reports),
            "ranked_student_count": ranked_student_count,
            "attempt_count": total_attempts,
            "average_score": average_score,
            "average_attempt_percentage": average_attempt_percentage,
            "average_accepted_percentage": average_accepted_percentage,
            "distribution": distribution,
            "groups": group_stats,
            "students": reports,
        }

    def laboratory_reports(self) -> dict[str, dict]:
        """Строит отчёты по всем лабораторным за один проход по попыткам: O(A + L)."""
        buckets: dict[str, list[Submission]] = {
            lab.laboratory_id: [] for lab in self.course.laboratories
        }
        for submission in self.course.iter_submissions():
            buckets[submission.laboratory_id].append(submission)

        result: dict[str, dict] = {}
        for lab_id, submissions in buckets.items():
            lab = self.course.get_laboratory(lab_id)
            scores = [item.score for item in submissions]
            percentages = [_percentage(item.score, lab.max_score) for item in submissions]
            accepted = [item for item in submissions if item.status == "accepted"]
            accepted_percentages = [
                _percentage(item.score, lab.max_score) for item in accepted
            ]
            best_by_student: dict[str, float] = {}
            for item in submissions:
                best_by_student[item.student_id] = max(
                    item.score, best_by_student.get(item.student_id, 0.0)
                )
            best_accepted = max(accepted, key=lambda item: item.score, default=None)
            result[lab_id] = {
                "laboratory": lab,
                "attempt_count": len(submissions),
                "student_count": len(best_by_student),
                "accepted_attempt_count": len(accepted),
                "best_score": max(scores, default=0.0),
                "average_score": _safe_mean(scores),
                "best_percentage": max(percentages, default=0.0),
                "average_percentage": _safe_mean(percentages),
                "best_accepted_score": best_accepted.score if best_accepted else None,
                "best_accepted_percentage": max(accepted_percentages, default=None),
                "best_by_student": best_by_student,
            }
        return result

    def laboratory_report(self, laboratory_id: str) -> dict:
        self.course.get_laboratory(laboratory_id)
        return self.laboratory_reports()[laboratory_id]

    def missing_report(self) -> list[tuple[str, str, list[str]]]:
        result = []
        for student in self.course:
            missing = self.course.missing_laboratories(student.student_id)
            if missing:
                result.append((student.student_id, student.full_name,
                               [lab.laboratory_id for lab in missing]))
        return result

    def top_students(self, limit: int = 5) -> list[dict]:
        if type(limit) is not int or limit < 1:
            raise ValidationError("Количество лидеров должно быть положительным целым числом")
        # В рейтинг входят только студенты хотя бы с одной принятой попыткой.
        ranked = [
            row for row in self.iter_student_reports()
            if row["best_accepted_percentage"] is not None
        ]
        ranked.sort(key=lambda row: (
            -row["best_accepted_percentage"], row["full_name"].casefold(), row["student_id"]
        ))
        if len(ranked) <= limit:
            return ranked
        boundary = ranked[limit - 1]["best_accepted_percentage"]
        return [
            row for row in ranked
            if row["best_accepted_percentage"] > boundary
            or math.isclose(
                row["best_accepted_percentage"], boundary, rel_tol=0.0, abs_tol=1e-9
            )
        ]

    def memory_report(self) -> dict:
        if not tracemalloc.is_tracing():
            tracemalloc.start()
            tracking_scope = "частичный: трассировка запущена после создания курса"
        elif self._tracing_started_before_course_load:
            tracking_scope = "полный: трассировка активна до загрузки состояния"
        else:
            tracking_scope = "частичный: трассировка активирована после создания курса"
        current, peak = tracemalloc.get_traced_memory()
        undo_shallow = getsizeof(self._undo_stack) + sum(
            getsizeof(entry)
            + getsizeof(entry.action)
            + getsizeof(entry.action.__closure__ or ())
            + sum(getsizeof(cell) for cell in (entry.action.__closure__ or ()))
            + getsizeof(entry.action.__defaults__ or ())
            + sum(getsizeof(value) for value in (entry.action.__defaults__ or ()))
            for entry in self._undo_stack
        )
        return {
            "students": self.course.student_count,
            "laboratories": self.course.laboratory_count,
            "submissions": sum(len(student) for student in self.course),
            "students_dict_bytes": getsizeof(self.course._students),
            "laboratories_dict_bytes": getsizeof(self.course._laboratories),
            "student_submissions_bytes": sum(
                getsizeof(student._submissions) for student in self.course
            ),
            "student_attempt_indexes_bytes": sum(
                getsizeof(student._attempts_by_lab)
                + getsizeof(student._max_attempt_by_lab)
                + sum(getsizeof(numbers) for numbers in student._attempts_by_lab.values())
                for student in self.course
            ),
            "undo_entries": len(self._undo_stack),
            "undo_history_limit": self.MAX_UNDO_HISTORY,
            "undo_stack_shallow_bytes": undo_shallow,
            "current_bytes": current,
            "peak_bytes": peak,
            "tracking_scope": tracking_scope,
        }

    @staticmethod
    def compare_list_generator(size: int = 100_000) -> dict:
        """Измеряет список и генератор в отдельном процессе, не меняя пик приложения."""
        if type(size) is not int or size < 1:
            raise ValidationError("Размер эксперимента должен быть положительным целым числом")
        worker = r'''
import gc, json, sys, tracemalloc
from course_tracker.models import Course, Laboratory, Student
from course_tracker.services import CourseService
size = int(sys.argv[1])
tracemalloc.start()
course = Course()
course.add_laboratory(Laboratory("lab_profile", "Профиль", "", 100, "2026-10-15"))
for index in range(size):
    student_id = f"s{index:06d}"
    student = Student(student_id, f"Студент {index}", "PROFILE")
    course.add_student(student)
    course.add_submission(student_id, "lab_profile", float(index % 101), status="accepted")
service = CourseService(course)
gc.collect()
tracemalloc.reset_peak()
base, _ = tracemalloc.get_traced_memory()
reports = list(service.iter_student_reports())
list_count = len(reports)
list_score_sum = sum(row["best_percentage"] for row in reports)
_, list_peak = tracemalloc.get_traced_memory()
list_extra = max(0, list_peak - base)
del reports
gc.collect()
tracemalloc.reset_peak()
base, _ = tracemalloc.get_traced_memory()
generator_count = 0
generator_score_sum = 0.0
for row in service.iter_student_reports():
    generator_count += 1
    generator_score_sum += row["best_percentage"]
_, generator_peak = tracemalloc.get_traced_memory()
generator_extra = max(0, generator_peak - base)
print(json.dumps({"size": size, "list_peak_bytes": list_extra,
 "generator_peak_bytes": generator_extra, "list_count": list_count,
 "generator_count": generator_count, "list_score_sum": list_score_sum,
 "generator_score_sum": generator_score_sum}))
'''

        project_root = Path(__file__).resolve().parents[1]
        try:
            completed = subprocess.run(
                [sys.executable, "-c", worker, str(size)],
                cwd=project_root, check=True, capture_output=True, text=True, timeout=60,
            )
            result = json.loads(completed.stdout)
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Не удалось выполнить изолированный профиль памяти: {exc}") from exc
        if result["list_count"] != result["generator_count"]:
            raise RuntimeError("Список и генератор обработали разное число записей")
        if not math.isclose(result["list_score_sum"], result["generator_score_sum"]):
            raise RuntimeError("Список и генератор дали разные контрольные суммы")
        return result
