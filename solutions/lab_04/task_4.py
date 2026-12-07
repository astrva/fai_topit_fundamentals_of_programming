from collections.abc import Iterator
from dataclasses import dataclass


@dataclass
class Submission:
    """Одна попытка сдачи лабораторной работы студентом."""

    student_id: str
    laboratory_id: str
    attempt: int
    score: float
    comment: str = ""

    def __post_init__(self) -> None:
        """Проверяет инварианты попытки сдачи."""
        if not self.student_id:
            raise ValueError("идентификатор студента не может быть пустым")
        if not self.laboratory_id:
            raise ValueError("идентификатор лабораторной не может быть пустым")
        if self.attempt <= 0:
            raise ValueError("номер попытки должен быть положительным")
        if not 0 <= self.score <= 100:
            raise ValueError("результат должен находиться в диапазоне от 0 до 100")


class Student:
    """Студент с приватным списком своих попыток сдачи."""

    def __init__(self, student_id: str, name: str) -> None:
        if not Student.is_valid_id(student_id):
            raise ValueError("некорректный идентификатор студента")
        if not name:
            raise ValueError("имя студента не может быть пустым")
        self.student_id = student_id
        self.name = name
        self._submissions: list[Submission] = []

    @staticmethod
    def is_valid_id(student_id: str) -> bool:
        """Идентификатор корректен, если он непустой и без пробелов."""
        return bool(student_id) and not any(symbol.isspace() for symbol in student_id)

    @classmethod
    def from_full_name(cls, student_id: str, full_name: str) -> "Student":
        """Альтернативный конструктор: нормализует полное имя."""
        return cls(student_id, " ".join(full_name.split()))

    def add_submission(self, submission: Submission) -> None:
        """Добавляет попытку, принадлежащую этому студенту."""
        if submission.student_id != self.student_id:
            raise ValueError("попытка принадлежит другому студенту")
        self._submissions.append(submission)

    @property
    def submissions(self) -> tuple[Submission, ...]:
        """Работы студента только для чтения: внутренний список скрыт."""
        return tuple(self._submissions)

    @property
    def average_score(self) -> float:
        """Средний балл по всем попыткам."""
        if not self._submissions:
            return 0.0
        return sum(item.score for item in self._submissions) / len(self._submissions)

    def best_score(self, laboratory_id: str) -> float:
        """Лучший результат по указанной лабораторной."""
        return max(
            (item.score for item in self._submissions if item.laboratory_id == laboratory_id),
            default=0.0,
        )

    def sorted_submissions(self) -> list[Submission]:
        """Сортировка по попытке и результату без изменения исходного порядка."""
        return sorted(self._submissions, key=lambda item: (item.attempt, item.score))

    def __len__(self) -> int:
        """Количество попыток студента."""
        return len(self._submissions)

    def __iter__(self) -> Iterator[Submission]:
        """Обход работ студента."""
        return iter(self._submissions)

    def __str__(self) -> str:
        return f"{self.name} ({self.student_id}): попыток {len(self)}, средний балл {self.average_score:.1f}"

    def __repr__(self) -> str:
        return f"Student(student_id={self.student_id!r}, name={self.name!r}, submissions={len(self._submissions)})"


class Course:
    """Курс: реестр студентов по идентификатору и прием работ."""

    def __init__(self, title: str) -> None:
        self.title = title
        self._students: dict[str, Student] = {}

    def add_student(self, student: Student) -> None:
        """Регистрирует студента с уникальным идентификатором."""
        if student.student_id in self._students:
            raise ValueError("студент с таким идентификатором уже зарегистрирован")
        self._students[student.student_id] = student

    def get_student(self, student_id: str) -> Student:
        """Возвращает студента по идентификатору."""
        if student_id not in self._students:
            raise KeyError("студент не зарегистрирован")
        return self._students[student_id]

    def submit(self, student_id: str, laboratory_id: str, attempt: int, score: float, comment: str = "") -> Submission:
        """Создает попытку сдачи и передает ее студенту."""
        submission = Submission(student_id, laboratory_id, attempt, score, comment)
        self.get_student(student_id).add_submission(submission)
        return submission

    def top_students(self, limit: int = 3) -> list[Student]:
        """Студенты с наивысшим средним баллом."""
        return sorted(self._students.values(), key=lambda student: student.average_score, reverse=True)[:limit]

    def __contains__(self, student_id: object) -> bool:
        """Проверка регистрации идентификатора."""
        return student_id in self._students

    def __len__(self) -> int:
        """Число зарегистрированных студентов."""
        return len(self._students)

    def __iter__(self) -> Iterator[Student]:
        """Обход студентов курса."""
        return iter(self._students.values())


if __name__ == "__main__":
    course = Course("Основы программирования на Python")
    anna = Student.from_full_name("s1", "  Анна   Смирнова ")
    boris = Student("s2", "Борис Иванов")
    vera = Student("s3", "Вера Кузнецова")
    for student in (anna, boris, vera):
        course.add_student(student)

    course.submit("s1", "lab_01", 2, 85.0)
    course.submit("s1", "lab_01", 1, 60.0, "нужны аннотации типов")
    course.submit("s1", "lab_02", 1, 70.0)
    course.submit("s2", "lab_01", 1, 75.0)
    course.submit("s3", "lab_01", 1, 90.0)

    print("len(course):", len(course))
    print("len(anna):", len(anna))
    print("'s1' in course:", "s1" in course)
    print("'s9' in course:", "s9" in course)
    print("next(iter(course)):", next(iter(course)))
    print("next(iter(anna)):", next(iter(anna)))

    print("str(anna):", str(anna))
    print("repr(anna):", repr(anna))
    print("average_score:", anna.average_score)
    print("best_score lab_01:", anna.best_score("lab_01"))
    print("top_students:", [student.name for student in course.top_students()])

    same_a = Submission("s1", "lab_01", 1, 60.0, "нужны аннотации типов")
    same_b = Submission("s1", "lab_01", 1, 60.0, "нужны аннотации типов")
    print("равенство по содержимому:", same_a == same_b, "is:", same_a is same_b)

    print("исходный порядок:", [(s.laboratory_id, s.attempt, s.score) for s in anna.submissions])
    print("сортировка:", [(s.laboratory_id, s.attempt, s.score) for s in anna.sorted_submissions()])

    try:
        anna.submissions.append(same_a)
    except AttributeError as error:
        print("защита списка:", error)

    print("is_valid_id('s 1'):", Student.is_valid_id("s 1"))
    try:
        Submission("", "lab_01", 1, 50.0)
    except ValueError as error:
        print("инвариант:", error)
    try:
        Submission("s1", "lab_01", 0, 50.0)
    except ValueError as error:
        print("инвариант:", error)
    try:
        Submission("s1", "lab_01", 1, 150.0)
    except ValueError as error:
        print("инвариант:", error)
