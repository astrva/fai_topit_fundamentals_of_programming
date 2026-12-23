"""Настройка файлового журнала приложения."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def configure_logging(path: str = "logs/course_tracker.log") -> None:
    """Пишет traceback в файл, но не дублирует технический стек в консоль.

    Пользовательские ошибки CLI выводит самостоятельно коротким сообщением.
    Файл журнала ограничен по размеру и хранит несколько резервных копий.
    """
    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s"
    ))
    logging.basicConfig(
        level=logging.INFO,
        handlers=[handler],
        force=True,
    )
