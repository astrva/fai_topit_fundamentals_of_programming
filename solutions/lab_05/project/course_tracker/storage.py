"""JSON-хранилище, атомарная запись и экспорт отчётов."""

from __future__ import annotations

import csv
import json
import os
import secrets
import stat
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, TextIO

from .exceptions import CourseTrackerError, PersistenceError
from .models import Course


@contextmanager
def atomic_text_writer(path: str | Path, encoding: str = "utf-8") -> Iterator[TextIO]:
    """Пишет рядом с целью и заменяет её атомарно, сохраняя права существующего файла.

    Для нового файла режим 0o666 применяется с учётом системного umask через os.open.
    Для уже существующего файла сохраняются его права доступа.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        previous_mode = stat.S_IMODE(target.stat().st_mode) if target.exists() else None
    except OSError:
        previous_mode = None

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_BINARY"):
        flags |= os.O_BINARY
    file_descriptor = -1
    temporary_path: Path | None = None
    for _ in range(20):
        candidate = target.parent / f".{target.name}.{secrets.token_hex(8)}.tmp"
        try:
            file_descriptor = os.open(candidate, flags, 0o666)
            temporary_path = candidate
            break
        except FileExistsError:
            continue
    if file_descriptor < 0 or temporary_path is None:
        raise PersistenceError(f"Не удалось создать временный файл рядом с {target}")

    try:
        if previous_mode is not None:
            if hasattr(os, "fchmod"):
                os.fchmod(file_descriptor, previous_mode)
            else:
                # На платформах без fchmod применяем переносимый режим по пути.
                os.chmod(temporary_path, previous_mode)
        stream = os.fdopen(file_descriptor, "w", encoding=encoding, newline="")
        file_descriptor = -1
        with stream:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, target)
        # Синхронизация каталога повышает надёжность фиксации rename на POSIX.
        if hasattr(os, "O_DIRECTORY"):
            try:
                directory_fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(directory_fd)
                finally:
                    os.close(directory_fd)
            except OSError:
                # На некоторых файловых системах fsync каталога не поддерживается;
                # основная атомарная замена уже выполнена.
                pass
    except BaseException:
        if file_descriptor >= 0:
            try:
                os.close(file_descriptor)
            except OSError:
                pass
        try:
            temporary_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


class JsonStorage:
    def __init__(self, path: str | Path = "data/course_tracker.json"):
        self.path = Path(path)

    def load(self) -> Course:
        if not self.path.exists():
            return Course()
        try:
            with self.path.open("r", encoding="utf-8") as stream:
                data = json.load(stream)
            if not isinstance(data, dict):
                raise PersistenceError("Корень JSON-файла должен быть объектом")
            # from_dict проверяет обязательные поля, вложенные типы и связи.
            return Course.from_dict(data)
        except PersistenceError:
            raise
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError,
                AttributeError, IndexError, OverflowError, CourseTrackerError) as exc:
            raise PersistenceError(f"Не удалось загрузить {self.path}: {exc}") from exc

    def save(self, course: Course) -> None:
        try:
            with atomic_text_writer(self.path) as stream:
                json.dump(
                    course.to_dict(), stream, ensure_ascii=False,
                    indent=2, sort_keys=True, allow_nan=False,
                )
                stream.write("\n")
        except PersistenceError:
            raise
        except (OSError, TypeError, ValueError) as exc:
            raise PersistenceError(f"Не удалось сохранить {self.path}: {exc}") from exc


def export_json(path: str | Path, data: dict) -> None:
    try:
        with atomic_text_writer(path) as stream:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except PersistenceError:
        raise
    except (OSError, TypeError, ValueError) as exc:
        raise PersistenceError(f"Не удалось экспортировать JSON: {exc}") from exc


def export_csv(path: str | Path, rows: list[dict], fieldnames: list[str]) -> None:
    try:
        with atomic_text_writer(path) as stream:
            writer = csv.DictWriter(stream, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
    except PersistenceError:
        raise
    except (OSError, csv.Error, TypeError, ValueError) as exc:
        raise PersistenceError(f"Не удалось экспортировать CSV: {exc}") from exc
