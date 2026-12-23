"""Модели предметной области CourseTracker и проверки их инвариантов."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import date, datetime
from math import isfinite
from typing import Iterator

from .exceptions import (
    DuplicateLaboratoryError,
    DuplicateStudentError,
    NotFoundError,
    ValidationError,
)

VALID_STATUSES = frozenset({"submitted", "accepted", "rejected"})


def _required_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"Поле «{field_name}» должно быть непустой строкой")
    return value.strip()


def _finite_number(value: object, field_name: str) -> float:
    if isinstance(value, bool):
        raise ValidationError(f"Поле «{field_name}» должно быть числом, а не bool")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError(f"Поле «{field_name}» должно быть числом") from exc
    if not isfinite(number):
        raise ValidationError(f"Поле «{field_name}» должно быть конечным числом")
    return number


def _positive_attempt_number(value: object) -> int:
    """Проверяет целочисленный номер; bool, float и строки не маскируются под int."""
    if type(value) is not int:
        raise ValidationError("Номер попытки должен быть положительным целым числом")
    if value < 1:
        raise ValidationError("Номер попытки должен быть положительным")
    return value


def _parse_date(value: object, field_name: str) -> date:
    if isinstance(value, str):
        try:
            value = date.fromisoformat(value)
        except ValueError as exc:
            raise ValidationError(f"Некорректная дата в поле «{field_name}»") from exc
    if not isinstance(value, date) or isinstance(value, datetime):
        raise ValidationError(f"Поле «{field_name}» должно быть календарной датой")
    return value


@dataclass
class Student:
    """Студент с профилем, изменяемым только через контролируемые методы курса."""

    student_id: str
    full_name: str
    group_name: str
    registered_at: date = field(default_factory=date.today)
    is_active: bool = True
    _submissions: list[Submission] = field(default_factory=list, init=False, repr=False)
    _attempts_by_lab: dict[str, set[int]] = field(default_factory=dict, init=False, repr=False)
    _max_attempt_by_lab: dict[str, int] = field(default_factory=dict, init=False, repr=False)

    _PROFILE_FIELDS = frozenset({
        "student_id", "full_name", "group_name", "registered_at", "is_active",
    })

    def __setattr__(self, name: str, value: object) -> None:
        if name in self._PROFILE_FIELDS and name in self.__dict__:
            raise ValidationError(
                f"Поле Student.{name} нельзя изменять напрямую; используйте CourseService"
            )
        if name == "student_id":
            value = _required_text(value, name)
            if any(char.isspace() for char in value):
                raise ValidationError("Идентификатор студента не должен содержать пробелы")
        elif name in {"full_name", "group_name"}:
            value = _required_text(value, name)
        elif name == "registered_at":
            value = _parse_date(value, name)
        elif name == "is_active" and type(value) is not bool:
            raise ValidationError("is_active должен иметь логическое значение bool")
        elif name == "_submissions":
            if "_submissions" in self.__dict__:
                raise ValidationError("Внутреннюю историю нельзя заменять напрямую")
            if not isinstance(value, list) or any(not isinstance(x, Submission) for x in value):
                raise ValidationError("Внутренняя история должна быть списком Submission")
        elif name == "_attempts_by_lab":
            if "_attempts_by_lab" in self.__dict__ or not isinstance(value, dict):
                raise ValidationError("Индекс номеров попыток нельзя изменять напрямую")
        elif name == "_max_attempt_by_lab":
            if "_max_attempt_by_lab" in self.__dict__ or not isinstance(value, dict):
                raise ValidationError("Индекс последней попытки нельзя изменять напрямую")
        object.__setattr__(self, name, value)

    @property
    def submissions(self) -> tuple[Submission, ...]:
        """Неизменяемый снимок внутренней истории с frozen-записями попыток."""
        return tuple(self._submissions)

    def _append_submission(self, submission: Submission) -> None:
        if not isinstance(submission, Submission):
            raise ValidationError("История может содержать только объекты Submission")
        if submission.student_id != self.student_id:
            raise ValidationError("Попытка принадлежит другому студенту")
        numbers = self._attempts_by_lab.get(submission.laboratory_id)
        if numbers is not None and submission.attempt in numbers:
            raise ValidationError(
                f"Попытка №{submission.attempt} для работы "
                f"{submission.laboratory_id} уже существует"
            )
        self._submissions.append(submission)
        self._attempts_by_lab.setdefault(submission.laboratory_id, set()).add(
            submission.attempt
        )
        self._max_attempt_by_lab[submission.laboratory_id] = max(
            submission.attempt,
            self._max_attempt_by_lab.get(submission.laboratory_id, 0),
        )

    def _next_attempt_number(self, laboratory_id: str) -> int:
        return self._max_attempt_by_lab.get(laboratory_id, 0) + 1

    def _replace_submission(self, old: Submission, new: Submission) -> None:
        if (
            old.student_id != new.student_id
            or old.laboratory_id != new.laboratory_id
            or old.attempt != new.attempt
        ):
            raise ValidationError("Нельзя менять ключевые поля существующей попытки")
        for index, item in enumerate(self._submissions):
            if item is old:
                self._submissions[index] = new
                return
        raise ValidationError("Попытка больше не находится в истории студента")

    def _remove_submission(self, target: Submission) -> None:
        for index, item in enumerate(self._submissions):
            if item is target:
                del self._submissions[index]
                numbers = self._attempts_by_lab.get(target.laboratory_id)
                if numbers is not None:
                    numbers.discard(target.attempt)
                    if numbers:
                        if self._max_attempt_by_lab.get(target.laboratory_id) == target.attempt:
                            self._max_attempt_by_lab[target.laboratory_id] = max(numbers)
                    else:
                        self._attempts_by_lab.pop(target.laboratory_id, None)
                        self._max_attempt_by_lab.pop(target.laboratory_id, None)
                return

    def _set_active(self, value: bool) -> None:
        if type(value) is not bool:
            raise ValidationError("is_active должен иметь логическое значение bool")
        object.__setattr__(self, "is_active", value)

    def _restore_profile(self, other: Student) -> None:
        """Внутреннее восстановление из уже валидированной модели."""
        for name in ("full_name", "group_name", "registered_at", "is_active"):
            object.__setattr__(self, name, getattr(other, name))
        object.__setattr__(self, "_submissions", list(other._submissions))
        object.__setattr__(
            self, "_attempts_by_lab",
            {lab_id: set(numbers) for lab_id, numbers in other._attempts_by_lab.items()},
        )
        object.__setattr__(self, "_max_attempt_by_lab", dict(other._max_attempt_by_lab))

    def __iter__(self) -> Iterator[Submission]:
        """Новый независимый итератор; изменение истории во время обхода не допускается."""
        return iter(self._submissions)

    def __len__(self) -> int:
        return len(self._submissions)


@dataclass
class Laboratory:
    """Неизменяемое описание работы: её шкала не меняется задним числом."""

    laboratory_id: str
    title: str
    description: str
    max_score: float
    deadline: date
    tags: frozenset[str] = field(default_factory=frozenset)

    _FIELDS = frozenset({"laboratory_id", "title", "description", "max_score", "deadline", "tags"})

    def __setattr__(self, name: str, value: object) -> None:
        if name in self._FIELDS and name in self.__dict__:
            raise ValidationError(
                f"Поле Laboratory.{name} нельзя изменять напрямую после создания"
            )
        if name == "laboratory_id":
            value = _required_text(value, name)
            if any(char.isspace() for char in value):
                raise ValidationError("Идентификатор лабораторной не должен содержать пробелы")
        elif name == "title":
            value = _required_text(value, name)
        elif name == "description":
            if not isinstance(value, str):
                raise ValidationError("description должен быть строкой")
            value = value.strip()
        elif name == "max_score":
            value = _finite_number(value, name)
            if value <= 0:
                raise ValidationError("Максимальный результат должен быть положительным")
        elif name == "deadline":
            value = _parse_date(value, name)
        elif name == "tags":
            if isinstance(value, (str, bytes)):
                raise ValidationError("tags должен быть набором строк, а не одной строкой")
            try:
                normalized: set[str] = set()
                for tag in value:
                    if not isinstance(tag, str) or not tag.strip():
                        raise ValidationError("Теги не должны содержать пустых значений")
                    normalized.add(tag.strip().casefold())
            except TypeError as exc:
                raise ValidationError("tags должен быть итерируемой коллекцией строк") from exc
            value = frozenset(normalized)
        object.__setattr__(self, name, value)

    def _restore_from(self, other: Laboratory) -> None:
        """Внутреннее восстановление из уже валидированной модели."""
        for name in ("title", "description", "max_score", "deadline", "tags"):
            object.__setattr__(self, name, getattr(other, name))


@dataclass(frozen=True)
class Submission:
    """Неизменяемая запись попытки с отдельным комментарием проверки."""

    student_id: str
    laboratory_id: str
    attempt: int
    score: float
    submitted_at: datetime = field(default_factory=datetime.now)
    comment: str = ""
    status: str = "submitted"
    review_comment: str = ""

    def __post_init__(self) -> None:
        student_id = _required_text(self.student_id, "student_id")
        laboratory_id = _required_text(self.laboratory_id, "laboratory_id")
        if any(char.isspace() for char in student_id + laboratory_id):
            raise ValidationError("Идентификаторы попытки не должны содержать пробелы")
        object.__setattr__(self, "student_id", student_id)
        object.__setattr__(self, "laboratory_id", laboratory_id)
        object.__setattr__(self, "attempt", _positive_attempt_number(self.attempt))

        score = _finite_number(self.score, "score")
        if score < 0:
            raise ValidationError("Результат должен быть неотрицательным")
        object.__setattr__(self, "score", score)

        submitted_at = self.submitted_at
        if isinstance(submitted_at, str):
            try:
                submitted_at = datetime.fromisoformat(submitted_at)
            except ValueError as exc:
                raise ValidationError("Некорректная дата и время сдачи") from exc
        if not isinstance(submitted_at, datetime):
            raise ValidationError("submitted_at должен быть датой и временем")
        object.__setattr__(self, "submitted_at", submitted_at)

        if not isinstance(self.comment, str):
            raise ValidationError("comment должен быть строкой")
        if not isinstance(self.review_comment, str):
            raise ValidationError("review_comment должен быть строкой")
        object.__setattr__(self, "comment", self.comment.strip())
        object.__setattr__(self, "review_comment", self.review_comment.strip())

        if not isinstance(self.status, str):
            raise ValidationError("status должен быть строкой")
        status = self.status.strip().casefold()
        if status not in VALID_STATUSES:
            raise ValidationError(f"Неизвестный статус: {self.status}")
        object.__setattr__(self, "status", status)


class Course:
    """Агрегат курса: единственная публичная точка изменения связей сущностей."""

    _ROOT_FIELDS = {"version", "students", "laboratories"}
    _LAB_FIELDS = {"laboratory_id", "title", "description", "max_score", "deadline", "tags"}
    _STUDENT_FIELDS = {
        "student_id", "full_name", "group_name", "registered_at", "is_active", "submissions",
    }
    _SUBMISSION_FIELDS = {
        "student_id", "laboratory_id", "attempt", "score", "submitted_at", "comment", "status",
    }

    def __init__(self) -> None:
        self._students: dict[str, Student] = {}
        self._laboratories: dict[str, Laboratory] = {}

    @staticmethod
    def _check_mapping_fields(
        value: object, required: set[str], optional: set[str], label: str,
    ) -> dict:
        if not isinstance(value, dict):
            raise ValidationError(f"{label} должен быть JSON-объектом")
        keys = set(value)
        missing = required - keys
        unknown = keys - required - optional
        if missing:
            raise ValidationError(f"{label}: отсутствуют обязательные поля {', '.join(sorted(missing))}")
        if unknown:
            raise ValidationError(f"{label}: неизвестные поля {', '.join(sorted(unknown))}")
        return value

    def add_student(self, student: Student) -> None:
        if not isinstance(student, Student):
            raise ValidationError("В реестр можно добавить только Student")
        if student.student_id in self._students:
            raise DuplicateStudentError(f"Студент {student.student_id} уже зарегистрирован")
        if len(student):
            raise ValidationError(
                "Нельзя регистрировать студента с готовой историей; попытки добавляются через Course"
            )
        self._students[student.student_id] = student

    def _register_loaded_student(self, student: Student) -> None:
        """Внутренняя регистрация полностью проверенного объекта при загрузке."""
        if student.student_id in self._students:
            raise DuplicateStudentError(f"Студент {student.student_id} уже зарегистрирован")
        self._students[student.student_id] = student

    def _remove_student_if_same(self, student: Student) -> None:
        if self._students.get(student.student_id) is student:
            del self._students[student.student_id]

    def add_laboratory(self, laboratory: Laboratory) -> None:
        if not isinstance(laboratory, Laboratory):
            raise ValidationError("В реестр можно добавить только Laboratory")
        if laboratory.laboratory_id in self._laboratories:
            raise DuplicateLaboratoryError(
                f"Лабораторная работа {laboratory.laboratory_id} уже существует"
            )
        self._laboratories[laboratory.laboratory_id] = laboratory

    def _remove_laboratory_if_same(self, laboratory: Laboratory) -> None:
        if self._laboratories.get(laboratory.laboratory_id) is laboratory:
            del self._laboratories[laboratory.laboratory_id]

    def get_student(self, student_id: str) -> Student:
        try:
            return self._students[student_id]
        except (KeyError, TypeError) as exc:
            raise NotFoundError(f"Студент {student_id} не найден") from exc

    def get_laboratory(self, laboratory_id: str) -> Laboratory:
        try:
            return self._laboratories[laboratory_id]
        except (KeyError, TypeError) as exc:
            raise NotFoundError(f"Лабораторная работа {laboratory_id} не найдена") from exc

    def add_submission(
        self,
        student_id: str,
        laboratory_id: str,
        score: float,
        comment: str = "",
        submitted_at: datetime | None = None,
        status: str = "submitted",
        review_comment: str = "",
    ) -> Submission:
        student = self.get_student(student_id)
        laboratory = self.get_laboratory(laboratory_id)
        if not student.is_active:
            raise ValidationError("Деактивированный студент не может сдавать работу")
        score_value = _finite_number(score, "score")
        if not 0 <= score_value <= laboratory.max_score:
            raise ValidationError(
                f"Результат должен находиться в диапазоне 0..{laboratory.max_score:g}"
            )
        attempt = student._next_attempt_number(laboratory_id)
        submission = Submission(
            student_id=student_id,
            laboratory_id=laboratory_id,
            attempt=attempt,
            score=score_value,
            submitted_at=datetime.now() if submitted_at is None else submitted_at,
            comment=comment,
            status=status,
            review_comment=review_comment,
        )
        student._append_submission(submission)
        return submission

    def _remove_submission_if_same(self, student_id: str, submission: Submission) -> None:
        student = self._students.get(student_id)
        if student is not None:
            student._remove_submission(submission)

    def get_submission(self, student_id: str, laboratory_id: str, attempt: int) -> Submission:
        attempt_number = _positive_attempt_number(attempt)
        student = self.get_student(student_id)
        for submission in student:
            if submission.laboratory_id == laboratory_id and submission.attempt == attempt_number:
                return submission
        raise NotFoundError(
            f"Попытка №{attempt_number} для {student_id}/{laboratory_id} не найдена"
        )

    def set_submission_status(
        self, student_id: str, laboratory_id: str, attempt: int,
        status: str, reason: str = "",
    ) -> Submission:
        if not isinstance(status, str) or status.strip().casefold() not in {"accepted", "rejected"}:
            raise ValidationError("Новый статус должен быть accepted или rejected")
        if not isinstance(reason, str):
            raise ValidationError("Причина должна быть строкой")
        student = self.get_student(student_id)
        old = self.get_submission(student_id, laboratory_id, attempt)
        normalized_status = status.strip().casefold()
        new = replace(
            old,
            status=normalized_status,
            review_comment=reason.strip() if normalized_status == "rejected" else "",
        )
        student._replace_submission(old, new)
        return new

    def _restore_submission(self, student_id: str, current: Submission, previous: Submission) -> None:
        self.get_student(student_id)._replace_submission(current, previous)

    def search_students(self, query: str) -> list[Student]:
        if not isinstance(query, str) or not query.strip():
            raise ValidationError("Строка поиска студентов не должна быть пустой")
        needle = query.casefold().strip()
        return [
            student for student in self._students.values()
            if needle in student.student_id.casefold()
            or needle in student.full_name.casefold()
            or needle in student.group_name.casefold()
        ]

    def search_laboratories(self, query: str) -> list[Laboratory]:
        if not isinstance(query, str) or not query.strip():
            raise ValidationError("Строка поиска лабораторных работ не должна быть пустой")
        needle = query.casefold().strip()
        return [
            lab for lab in self._laboratories.values()
            if needle in lab.title.casefold()
            or needle in lab.description.casefold()
            or any(needle in tag for tag in lab.tags)
        ]

    def iter_submissions(self):
        """Ленивая выборка всех попыток курса."""
        for student in self._students.values():
            yield from student

    def missing_laboratories(self, student_id: str) -> list[Laboratory]:
        student = self.get_student(student_id)
        completed = {
            item.laboratory_id for item in student if item.status == "accepted"
        }
        return [lab for lab_id, lab in self._laboratories.items() if lab_id not in completed]

    def __iter__(self) -> Iterator[Student]:
        """Возвращает новый обход реестра; менять реестр во время обхода нельзя."""
        return iter(self._students.values())

    def __len__(self) -> int:
        return len(self._students)

    def __contains__(self, student_id: object) -> bool:
        try:
            return student_id in self._students
        except TypeError:
            return False

    @property
    def students(self) -> tuple[Student, ...]:
        return tuple(self._students.values())

    @property
    def laboratories(self) -> tuple[Laboratory, ...]:
        return tuple(self._laboratories.values())

    @property
    def student_count(self) -> int:
        return len(self._students)

    @property
    def laboratory_count(self) -> int:
        return len(self._laboratories)

    def to_dict(self) -> dict:
        return {
            "version": 1,
            "students": [
                {
                    "student_id": student.student_id,
                    "full_name": student.full_name,
                    "group_name": student.group_name,
                    "registered_at": student.registered_at.isoformat(),
                    "is_active": student.is_active,
                    "submissions": [
                        {
                            "student_id": item.student_id,
                            "laboratory_id": item.laboratory_id,
                            "attempt": item.attempt,
                            "score": item.score,
                            "submitted_at": item.submitted_at.isoformat(),
                            "comment": item.comment,
                            "status": item.status,
                            "review_comment": item.review_comment,
                        }
                        for item in student
                    ],
                }
                for student in self._students.values()
            ],
            "laboratories": [
                {
                    "laboratory_id": lab.laboratory_id,
                    "title": lab.title,
                    "description": lab.description,
                    "max_score": lab.max_score,
                    "deadline": lab.deadline.isoformat(),
                    "tags": sorted(lab.tags),
                }
                for lab in self._laboratories.values()
            ],
        }

    def load_dict(self, data: dict) -> None:
        """Восстанавливает данные после полной валидации, сохраняя сущности по ID."""
        replacement = self.from_dict(data)
        restored_students: dict[str, Student] = {}
        for student_id, restored in replacement._students.items():
            current = self._students.get(student_id)
            if current is None:
                restored_students[student_id] = restored
            else:
                current._restore_profile(restored)
                restored_students[student_id] = current

        restored_laboratories: dict[str, Laboratory] = {}
        for laboratory_id, restored in replacement._laboratories.items():
            current = self._laboratories.get(laboratory_id)
            if current is None:
                restored_laboratories[laboratory_id] = restored
            else:
                current._restore_from(restored)
                restored_laboratories[laboratory_id] = current

        self._students = restored_students
        self._laboratories = restored_laboratories

    @classmethod
    def from_dict(cls, data: dict) -> Course:
        data = cls._check_mapping_fields(data, cls._ROOT_FIELDS, set(), "Корень состояния")
        if type(data["version"]) is not int or data["version"] != 1:
            raise ValidationError(f"Неподдерживаемая версия состояния: {data['version']!r}")
        raw_labs = data["laboratories"]
        raw_students = data["students"]
        if not isinstance(raw_labs, list) or not isinstance(raw_students, list):
            raise ValidationError("students и laboratories должны быть списками")

        course = cls()
        for index, raw in enumerate(raw_labs, start=1):
            raw = cls._check_mapping_fields(raw, cls._LAB_FIELDS, set(), f"laboratories[{index}]")
            if isinstance(raw["max_score"], bool) or not isinstance(raw["max_score"], (int, float)):
                raise ValidationError(f"laboratories[{index}].max_score должен быть JSON-числом")
            if not isinstance(raw["tags"], list) or any(not isinstance(tag, str) for tag in raw["tags"]):
                raise ValidationError(f"laboratories[{index}].tags должен быть списком строк")
            course.add_laboratory(Laboratory(
                raw["laboratory_id"], raw["title"], raw["description"],
                raw["max_score"], raw["deadline"], raw["tags"],
            ))

        for index, raw in enumerate(raw_students, start=1):
            raw = cls._check_mapping_fields(raw, cls._STUDENT_FIELDS, set(), f"students[{index}]")
            student = Student(
                raw["student_id"], raw["full_name"], raw["group_name"],
                raw["registered_at"], raw["is_active"],
            )
            raw_submissions = raw["submissions"]
            if not isinstance(raw_submissions, list):
                raise ValidationError(f"students[{index}].submissions должен быть списком")
            seen_attempts: set[tuple[str, int]] = set()
            for sub_index, item in enumerate(raw_submissions, start=1):
                item = cls._check_mapping_fields(
                    item, cls._SUBMISSION_FIELDS, {"review_comment"},
                    f"students[{index}].submissions[{sub_index}]",
                )
                if isinstance(item["score"], bool) or not isinstance(item["score"], (int, float)):
                    raise ValidationError(
                        f"students[{index}].submissions[{sub_index}].score должен быть JSON-числом"
                    )
                submission = Submission(
                    item["student_id"], item["laboratory_id"], item["attempt"],
                    item["score"], item["submitted_at"], item["comment"],
                    item["status"], item.get("review_comment", ""),
                )
                lab = course.get_laboratory(submission.laboratory_id)
                if submission.student_id != student.student_id:
                    raise ValidationError("Попытка в JSON связана с другим студентом")
                if submission.score > lab.max_score:
                    raise ValidationError("Результат в JSON превышает максимум работы")
                attempt_key = (submission.laboratory_id, submission.attempt)
                if attempt_key in seen_attempts:
                    raise ValidationError(
                        f"Повторный номер попытки {submission.attempt} для {submission.laboratory_id}"
                    )
                seen_attempts.add(attempt_key)
                student._append_submission(submission)
            course._register_loaded_student(student)
        return course
