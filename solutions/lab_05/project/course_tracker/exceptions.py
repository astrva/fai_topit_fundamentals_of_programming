"""Иерархия исключений предметной области CourseTracker."""


class CourseTrackerError(Exception):
    """Базовая ошибка приложения."""


class ValidationError(CourseTrackerError):
    """Нарушен инвариант модели или допустимый диапазон значения."""


class DuplicateStudentError(ValidationError):
    """Студент с таким идентификатором уже зарегистрирован."""


class DuplicateLaboratoryError(ValidationError):
    """Лабораторная работа с таким идентификатором уже существует."""


class NotFoundError(CourseTrackerError):
    """Запрошенный объект не найден."""


class PersistenceError(CourseTrackerError):
    """Ошибка чтения или сохранения состояния."""


class SnapshotError(CourseTrackerError):
    """Невозможно создать или восстановить снимок состояния."""
