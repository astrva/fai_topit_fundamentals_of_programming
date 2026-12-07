from abc import ABC, abstractmethod
from collections.abc import Callable, Iterator
from datetime import datetime

from task_4 import Submission


class CourseEvent(ABC):
    """Абстрактное событие курса с общим временем создания."""

    def __init__(self, created_at: datetime | None = None) -> None:
        self.created_at = created_at if created_at is not None else datetime.now()

    @property
    @abstractmethod
    def student_id(self) -> str:
        """Идентификатор студента, к которому относится событие."""

    @abstractmethod
    def describe(self) -> str:
        """Человекочитаемое описание события."""


class SubmissionEvent(CourseEvent):
    """Сдача лабораторной работы: хранит готовый объект Submission."""

    def __init__(self, submission: Submission, created_at: datetime | None = None) -> None:
        super().__init__(created_at)
        self.submission = submission

    @property
    def student_id(self) -> str:
        """Идентификатор берется из вложенной попытки."""
        return self.submission.student_id

    @property
    def score(self) -> float:
        """Балл вложенной попытки."""
        return self.submission.score

    def describe(self) -> str:
        item = self.submission
        return f"{item.student_id}: сдача {item.laboratory_id}, попытка {item.attempt}, балл {item.score:.1f}"


class AttendanceEvent(CourseEvent):
    """Посещение занятия."""

    def __init__(self, student_id: str, topic: str, present: bool, created_at: datetime | None = None) -> None:
        super().__init__(created_at)
        self._student_id = student_id
        self.topic = topic
        self.present = present

    @property
    def student_id(self) -> str:
        """Идентификатор студента."""
        return self._student_id

    def describe(self) -> str:
        mark = "присутствовал" if self.present else "отсутствовал"
        return f"{self._student_id}: занятие «{self.topic}» — {mark}"


class CommentEvent(CourseEvent):
    """Текстовая обратная связь."""

    def __init__(self, student_id: str, author: str, text: str, created_at: datetime | None = None) -> None:
        super().__init__(created_at)
        self._student_id = student_id
        self.author = author
        self.text = text

    @property
    def student_id(self) -> str:
        """Идентификатор студента."""
        return self._student_id

    def describe(self) -> str:
        return f"{self._student_id}: комментарий ({self.author}): {self.text}"


class DeadlineEvent(CourseEvent):
    """Срок сдачи работы: добавлен без изменения render_timeline()."""

    def __init__(self, student_id: str, laboratory_id: str, due_at: datetime, created_at: datetime | None = None) -> None:
        super().__init__(created_at)
        self._student_id = student_id
        self.laboratory_id = laboratory_id
        self.due_at = due_at

    @property
    def student_id(self) -> str:
        """Идентификатор студента."""
        return self._student_id

    def describe(self) -> str:
        return f"{self._student_id}: срок сдачи {self.laboratory_id} — {self.due_at:%d.%m.%Y}"


class CourseJournal:
    """Журнал событий курса в порядке добавления."""

    def __init__(self) -> None:
        self._events: list[CourseEvent] = []

    def add(self, event: CourseEvent) -> None:
        """Добавляет событие в конец журнала."""
        self._events.append(event)

    def __len__(self) -> int:
        """Число событий."""
        return len(self._events)

    def __iter__(self) -> Iterator[CourseEvent]:
        """Обход событий в порядке добавления."""
        return iter(self._events)

    def __getitem__(self, index: int | slice) -> "CourseEvent | list[CourseEvent]":
        """Доступ по индексу и срезу."""
        return self._events[index]

    def __str__(self) -> str:
        return f"Журнал курса: {len(self._events)} событий"

    def __repr__(self) -> str:
        return f"CourseJournal(events={len(self._events)})"

    def events_for_student(self, student_id: str) -> Iterator[CourseEvent]:
        """Ленивая выборка событий одного студента."""
        for event in self._events:
            if event.student_id == student_id:
                yield event

    def events_by_type(self, event_type: type) -> Iterator[CourseEvent]:
        """Ленивая выборка событий одного типа."""
        for event in self._events:
            if isinstance(event, event_type):
                yield event

    def summary(self) -> dict:
        """Агрегированные данные без раскрытия внутреннего списка."""
        counts: dict[str, int] = {}
        students: set[str] = set()
        for event in self._events:
            name = type(event).__name__
            counts[name] = counts.get(name, 0) + 1
            students.add(event.student_id)
        return {"total": len(self._events), "by_type": counts, "students": sorted(students)}


def render_timeline(events) -> str:
    """Формирует временную шкалу, вызывая describe() у каждого события."""
    return "\n".join(event.describe() for event in events)


class ScoreView:
    """Ленивое представление баллов событий сдачи; поддерживает повторный обход."""

    def __init__(self, journal: CourseJournal) -> None:
        self._journal = journal

    def __iter__(self) -> Iterator[float]:
        """Каждый обход создает новый генератор по событиям сдачи."""
        for event in self._journal.events_by_type(SubmissionEvent):
            yield event.score


class FilteredJournalView:
    """Ленивое представление журнала с предикатом; повторный обход поддерживается."""

    def __init__(self, journal: CourseJournal, predicate: Callable[[CourseEvent], bool]) -> None:
        self._journal = journal
        self._predicate = predicate

    def __iter__(self) -> Iterator[CourseEvent]:
        """Выдает только события, удовлетворяющие предикату."""
        for event in self._journal:
            if self._predicate(event):
                yield event


def is_submission(event: CourseEvent) -> bool:
    """Именованный предикат: событие является сдачей работы."""
    return isinstance(event, SubmissionEvent)


if __name__ == "__main__":
    journal = CourseJournal()
    journal.add(SubmissionEvent(Submission("s1", "lab_01", 1, 60.0)))
    journal.add(AttendanceEvent("s1", "Итераторы", True))
    journal.add(CommentEvent("s1", "преподаватель", "Добавьте аннотации типов"))
    journal.add(SubmissionEvent(Submission("s2", "lab_01", 1, 75.0)))
    journal.add(AttendanceEvent("s2", "Итераторы", False))
    journal.add(SubmissionEvent(Submission("s1", "lab_01", 2, 85.0)))
    journal.add(CommentEvent("s2", "преподаватель", "Хорошая работа"))
    journal.add(AttendanceEvent("s3", "Генераторы", True))
    journal.add(SubmissionEvent(Submission("s3", "lab_01", 1, 90.0)))
    journal.add(CommentEvent("s3", "преподаватель", "Отлично"))

    print("len(journal):", len(journal))
    print("str:", str(journal))
    print("repr:", repr(journal))
    print("journal[0]:", journal[0].describe())
    print("срез journal[2:5]:")
    for event in journal[2:5]:
        print(" ", event.describe())

    print("события s1:")
    for event in journal.events_for_student("s1"):
        print(" ", event.describe())

    print("события типа AttendanceEvent:")
    for event in journal.events_by_type(AttendanceEvent):
        print(" ", event.describe())

    print("временная шкала:")
    print(render_timeline(journal))

    scores = ScoreView(journal)
    print("баллы, первый обход:", list(scores))
    print("баллы, повторный обход:", list(scores))
    total = sum(scores)
    count = sum(1 for _ in scores)
    print("сумма:", total, "число:", count, "средний:", total / count, "лучший:", max(scores))

    print("summary:", journal.summary())

    journal.add(DeadlineEvent("s1", "lab_02", datetime(2026, 12, 20)))
    print("шкала после DeadlineEvent:")
    print(render_timeline(journal))

    submissions_view = FilteredJournalView(journal, is_submission)
    print("фильтр именованной функцией, обход 1:", [event.describe() for event in submissions_view])
    print("фильтр именованной функцией, обход 2:", [event.describe() for event in submissions_view])
    s2_view = FilteredJournalView(journal, lambda event: event.student_id == "s2")
    print("фильтр lambda:", [event.describe() for event in s2_view])
