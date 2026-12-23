"""Интерактивный CLI. Предметная логика находится в Course/Service."""

from __future__ import annotations

import shlex
from pathlib import Path

from .csv_import import import_students_csv, import_submissions_csv
from .exceptions import CourseTrackerError
from .logging_config import configure_logging
from .services import CourseService
from .storage import JsonStorage, export_csv, export_json


HELP_TEXT = """CourseTracker 1.0 — команды

Справка и сохранение:
  help | save | exit | undo

Студенты:
  student add <id> \"Полное имя\" <группа>
  student list [name|group|id]
  student show <id>
  student activate <id> | student deactivate <id>
  student search <строка>

Лабораторные работы:
  lab add <id> \"Название\" <макс.балл> <YYYY-MM-DD> <тег1,тег2> [\"описание\"]
  lab list [title|id]
  lab show <id>
  lab search <строка>

Попытки и история:
  submit <student_id> <lab_id> <балл> \"комментарий\"
  submission accept <student_id> <lab_id> <номер>
  submission reject <student_id> <lab_id> <номер> [\"причина\"]
  history <student_id>

Отчеты:
  report student <id> | report group | report lab <id> | report missing
  top [N]                 (по лучшей принятой попытке; без принятых попыток в рейтинг не входят)

Импорт и экспорт:
  import students <файл.csv>
  import submissions <файл.csv>
  export json <файл.json> | export csv <файл.csv>

Снимки и память:
  snapshot create | snapshot restore
  memory | memory profile

Названия с пробелами заключайте в кавычки. Для выхода используйте exit.
"""


class CourseCLI:
    def __init__(self, service: CourseService, storage: JsonStorage):
        self.service = service
        self.storage = storage
        self.running = True

    @staticmethod
    def _need(args: list[str], count: int, usage: str) -> None:
        if len(args) != count:
            raise ValueError(f"Использование: {usage}")

    def execute(self, line: str) -> None:
        try:
            parts = shlex.split(line)
            if not parts:
                return
            command, *args = parts

            if command == "help":
                self._need(args, 0, "help")
                print(HELP_TEXT)
            elif command == "exit":
                self._need(args, 0, "exit")
                self.storage.save(self.service.course)
                print("Данные сохранены. Работа завершена.")
                self.running = False
            elif command == "save":
                self._need(args, 0, "save")
                self.storage.save(self.service.course)
                print(f"Состояние сохранено: {self.storage.path}")
            elif command == "undo":
                self._need(args, 0, "undo")
                print("Последнее изменение отменено." if self.service.undo()
                      else "Нет изменений для отмены.")
            elif command == "student":
                self._student(args)
            elif command == "lab":
                self._laboratory(args)
            elif command == "submit":
                self._submit(args)
            elif command == "submission":
                self._submission_status(args)
            elif command == "history":
                self._history(args)
            elif command == "report":
                self._report(args)
            elif command == "top":
                limit = int(args[0]) if args else 5
                if len(args) > 1:
                    raise ValueError("Использование: top [N]")
                self._top(limit)
            elif command == "import":
                self._import(args)
            elif command == "export":
                self._export(args)
            elif command == "snapshot":
                self._snapshot(args)
            elif command == "memory":
                self._memory(args)
            else:
                print(f"Неизвестная команда: {command}. Введите help.")
        except (CourseTrackerError, ValueError, TypeError, OSError) as exc:
            print(f"Ошибка: {exc}")

    def _student(self, args: list[str]) -> None:
        if not args:
            raise ValueError("Использование: student <add|list|show|activate|deactivate|search>")
        action, *values = args
        if action == "add":
            self._need(values, 3, 'student add <id> "Полное имя" <группа>')
            student = self.service.add_student(*values)
            print(f"Студент {student.student_id} добавлен.")
        elif action == "list":
            sort_by = values[0] if values else "name"
            if len(values) > 1 or sort_by not in {"name", "group", "id"}:
                raise ValueError("Использование: student list [name|group|id]")
            keys = {"name": lambda s: s.full_name.casefold(),
                    "group": lambda s: s.group_name.casefold(),
                    "id": lambda s: s.student_id.casefold()}
            students = sorted(self.service.course.students, key=keys[sort_by])
            for student in students:
                state = "активен" if student.is_active else "неактивен"
                print(f"{student.student_id}: {student.full_name} | {student.group_name} | {state}")
            if not students:
                print("Студентов пока нет.")
        elif action == "show":
            self._need(values, 1, "student show <id>")
            report = self.service.student_report(values[0], include_submissions=False, include_missing=False)
            print(f"{report['full_name']} ({report['student_id']}), группа {report['group_name']}")
            print(f"Статус: {'активен' if report['active'] else 'неактивен'}; попыток: {report['attempts_count']}")
            print(f"Лучший абсолютный балл: {report['best_score']:.2f}; средний абсолютный: {report['average_score']:.2f}")
            print(f"Лучший процент по всем попыткам: {report['best_percentage']:.1f}%; средний: {report['average_percentage']:.1f}%")
            accepted_best = report["best_accepted_percentage"]
            accepted_lab = report["best_accepted_lab_id"]
            print(
                "Лучший принятый результат: "
                + (f"{accepted_best:.1f}% по работе {accepted_lab}"
                   if accepted_best is not None else "нет принятых попыток")
            )
        elif action in {"activate", "deactivate"}:
            self._need(values, 1, f"student {action} <id>")
            self.service.set_student_active(values[0], action == "activate")
            print(f"Студент {values[0]} {'активирован' if action == 'activate' else 'деактивирован'}.")
        elif action == "search":
            self._need(values, 1, "student search <строка>")
            found = self.service.course.search_students(values[0])
            for student in found:
                print(f"{student.student_id}: {student.full_name} | {student.group_name}")
            print(f"Найдено: {len(found)}")
        else:
            raise ValueError(f"Неизвестное действие student: {action}")

    def _laboratory(self, args: list[str]) -> None:
        if not args:
            raise ValueError("Использование: lab <add|list|show|search>")
        action, *values = args
        if action == "add":
            if len(values) not in {5, 6}:
                raise ValueError('Использование: lab add <id> "Название" <макс.балл> <YYYY-MM-DD> <теги> ["описание"]')
            lab = self.service.add_laboratory(
                values[0], values[1], values[2], values[3], values[4],
                values[5] if len(values) == 6 else ""
            )
            print(f"Лабораторная работа {lab.laboratory_id} добавлена.")
        elif action == "list":
            sort_by = values[0] if values else "title"
            if len(values) > 1 or sort_by not in {"title", "id"}:
                raise ValueError("Использование: lab list [title|id]")
            key = (lambda lab: lab.title.casefold()) if sort_by == "title" else (lambda lab: lab.laboratory_id)
            labs = sorted(self.service.course.laboratories, key=key)
            for lab in labs:
                print(f"{lab.laboratory_id}: {lab.title} | максимум {lab.max_score:g} | срок {lab.deadline}")
            if not labs:
                print("Лабораторных работ пока нет.")
        elif action == "show":
            self._need(values, 1, "lab show <id>")
            lab = self.service.course.get_laboratory(values[0])
            print(f"{lab.title} ({lab.laboratory_id})\n{lab.description}")
            print(f"Максимум: {lab.max_score:g}; срок: {lab.deadline}; теги: {', '.join(sorted(lab.tags))}")
        elif action == "search":
            self._need(values, 1, "lab search <строка>")
            found = self.service.course.search_laboratories(values[0])
            for lab in found:
                print(f"{lab.laboratory_id}: {lab.title} [{', '.join(sorted(lab.tags))}]")
            print(f"Найдено: {len(found)}")
        else:
            raise ValueError(f"Неизвестное действие lab: {action}")

    def _submit(self, args: list[str]) -> None:
        self._need(args, 4, 'submit <student_id> <lab_id> <балл> "комментарий"')
        submission = self.service.submit(args[0], args[1], float(args[2]), args[3])
        print(f"Сохранена попытка № {submission.attempt}.")

    def _submission_status(self, args: list[str]) -> None:
        valid_shape = (
            len(args) == 4 if args and args[0] == "accept"
            else len(args) in {4, 5} if args and args[0] == "reject"
            else False
        )
        if not valid_shape:
            raise ValueError('Использование: submission accept <student_id> <lab_id> <номер> или submission reject <student_id> <lab_id> <номер> ["причина"]')
        status = "accepted" if args[0] == "accept" else "rejected"
        submission = self.service.change_submission_status(
            args[1], args[2], int(args[3]), status, args[4] if len(args) == 5 else ""
        )
        print(f"Попытка получила статус {submission.status}.")

    def _history(self, args: list[str]) -> None:
        self._need(args, 1, "history <student_id>")
        student = self.service.course.get_student(args[0])
        for item in student:
            print(
                f"{item.laboratory_id} | попытка {item.attempt} | {item.score:g} | "
                f"{item.status} | {item.submitted_at:%Y-%m-%d %H:%M:%S} | "
                f"комментарий: {item.comment or '—'} | "
                f"замечание: {item.review_comment or '—'}"
            )
        if not len(student):
            print("Попыток пока нет.")

    def _report(self, args: list[str]) -> None:
        if not args:
            raise ValueError("Использование: report <student|group|lab|missing>")
        kind, *values = args
        if kind == "student":
            self._need(values, 1, "report student <id>")
            report = self.service.student_report(values[0], include_submissions=False)
            print(f"{report['full_name']} ({report['student_id']})")
            print(f"Попыток: {report['attempts_count']}; лучший балл: {report['best_score']:.2f}; средний балл: {report['average_score']:.2f}")
            print(f"Лучший процент по всем попыткам: {report['best_percentage']:.1f}%; средний: {report['average_percentage']:.1f}%")
            accepted_best = report["best_accepted_percentage"]
            accepted_lab = report["best_accepted_lab_id"]
            print(
                "Лучший принятый результат: "
                + (f"{accepted_best:.1f}% по работе {accepted_lab}"
                   if accepted_best is not None else "нет принятых попыток")
            )
            print(f"Прогресс: {report['completed_count']}/{report['laboratory_count']} ({report['progress_percent']:.1f}%)")
            print("Несданные работы:", ", ".join(report["missing_labs"]) or "нет")
        elif kind == "group":
            self._need(values, 0, "report group")
            report = self.service.group_report()
            print(f"Студентов: {report['student_count']}; попыток: {report['attempt_count']}; средний абсолютный балл: {report['average_score']:.2f}")
            print(f"Средний процент по всем попыткам: {report['average_attempt_percentage']:.1f}%")
            accepted_average = (
                f"{report['average_accepted_percentage']:.1f}%"
                if report["ranked_student_count"] else "нет данных"
            )
            print(
                f"Средний лучший принятый процент на студента: {accepted_average} "
                f"({report['ranked_student_count']} студентов с принятыми попытками)"
            )
            print("Распределение результатов по курсу:")
            for label, amount in report["distribution"].items():
                print(f"  {label}: {amount}")
            if report["groups"]:
                print("Статистика по учебным группам:")
                for group_name, stats in sorted(
                    report["groups"].items(), key=lambda item: item[0].casefold()
                ):
                    accepted_average = (
                        f"{stats['average_accepted_percentage']:.1f}%"
                        if stats["ranked_student_count"] else "нет данных"
                    )
                    print(
                        f"  {group_name}: студентов {stats['student_count']}, "
                        f"попыток {stats['attempt_count']}, "
                        f"средний процент попытки {stats['average_attempt_percentage']:.1f}%, "
                        f"лучший принятый процент на студента {accepted_average} "
                        f"({stats['ranked_student_count']} с принятыми попытками)"
                    )
        elif kind == "lab":
            self._need(values, 1, "report lab <id>")
            report = self.service.laboratory_report(values[0])
            lab = report["laboratory"]
            print(f"{lab.title}: попыток {report['attempt_count']}, студентов {report['student_count']}")
            print(f"Лучший абсолютный балл: {report['best_score']:.2f}; средний абсолютный: {report['average_score']:.2f}")
            print(f"Лучший процент по всем попыткам: {report['best_percentage']:.1f}%; средний: {report['average_percentage']:.1f}%")
            accepted_best = report["best_accepted_percentage"]
            print(
                "Лучший принятый результат по этой работе: "
                + (f"{accepted_best:.1f}%" if accepted_best is not None else "нет принятых попыток")
            )
            print("Лучший абсолютный балл каждого студента среди всех попыток (включая submitted/rejected):")
            for student_id, score in sorted(report["best_by_student"].items()):
                print(f"  {student_id}: {score:g}/{lab.max_score:g}")
        elif kind == "missing":
            self._need(values, 0, "report missing")
            rows = self.service.missing_report()
            for student_id, full_name, missing in rows:
                print(f"{student_id} {full_name}: {', '.join(missing)}")
            if not rows:
                print("Несданных работ нет.")
        else:
            raise ValueError(f"Неизвестный тип отчета: {kind}")

    def _top(self, limit: int) -> None:
        rows = self.service.top_students(limit)
        rank = 0
        previous_score: float | None = None
        for index, row in enumerate(rows, start=1):
            current_score = row["best_accepted_percentage"]
            if previous_score is None or abs(current_score - previous_score) > 1e-9:
                rank = index
            print(
                f"{rank}. {row['full_name']} ({row['student_id']}) — "
                f"{current_score:.1f}% (принятая попытка по работе "
                f"{row['best_accepted_lab_id']}: {row['best_accepted_score']:.2f} балла)"
            )
            previous_score = current_score
        if not rows:
            print("Данных для рейтинга пока нет.")

    def _import(self, args: list[str]) -> None:
        self._need(args, 2, "import students|submissions <файл.csv>")
        kind, path = args
        if kind == "students":
            result = import_students_csv(path, self.service)
        elif kind == "submissions":
            result = import_submissions_csv(path, self.service)
        else:
            raise ValueError("Тип импорта должен быть students или submissions")
        print(f"Принято: {result.accepted}; отклонено: {result.rejected}")
        for error in result.errors:
            print(f"  {error}")

    def _export(self, args: list[str]) -> None:
        self._need(args, 2, "export json|csv <файл>")
        kind, path = args
        if kind not in {"json", "csv"}:
            raise ValueError("Формат экспорта должен быть json или csv")
        group = self.service.group_report()
        if kind == "json":
            payload = {
                "group": {key: value for key, value in group.items() if key != "students"},
                "students": [
                    {key: value for key, value in row.items() if key != "submissions"}
                    for row in group["students"]
                ],
                "laboratories": [
                    {
                        "laboratory": {
                            "laboratory_id": report["laboratory"].laboratory_id,
                            "title": report["laboratory"].title,
                            "description": report["laboratory"].description,
                            "max_score": report["laboratory"].max_score,
                            "deadline": report["laboratory"].deadline.isoformat(),
                            "tags": sorted(report["laboratory"].tags),
                        },
                        "attempt_count": report["attempt_count"],
                        "student_count": report["student_count"],
                        "best_score": report["best_score"],
                        "average_score": report["average_score"],
                        "best_percentage": report["best_percentage"],
                        "average_percentage": report["average_percentage"],
                        "best_accepted_score": report["best_accepted_score"],
                        "best_accepted_percentage": report["best_accepted_percentage"],
                        "accepted_attempt_count": report["accepted_attempt_count"],
                        "best_by_student": report["best_by_student"],
                    }
                    for report in self.service.laboratory_reports().values()
                ],
            }
            export_json(path, payload)
        elif kind == "csv":
            rows = [{key: value for key, value in row.items()
                     if key in {"student_id", "full_name", "group_name", "attempts_count",
                                "best_score", "average_score", "best_percentage",
                                "average_percentage", "best_accepted_score",
                                "best_accepted_percentage", "best_accepted_lab_id",
                                "accepted_attempts_count",
                                "completed_count",
                                "laboratory_count", "progress_percent"}}
                    for row in group["students"]]
            fields = ["student_id", "full_name", "group_name", "attempts_count",
                      "best_score", "average_score", "best_percentage",
                      "average_percentage", "best_accepted_score",
                      "best_accepted_percentage", "best_accepted_lab_id",
                      "accepted_attempts_count",
                      "completed_count",
                      "laboratory_count", "progress_percent"]
            export_csv(path, rows, fields)
        else:
            raise ValueError("Формат экспорта должен быть json или csv")
        print(f"Отчет экспортирован: {Path(path)}")

    def _snapshot(self, args: list[str]) -> None:
        self._need(args, 1, "snapshot create|restore")
        if args[0] == "create":
            self.service.snapshot_create()
            print("Снимок состояния создан.")
        elif args[0] == "restore":
            self.service.snapshot_restore()
            print("Состояние восстановлено из снимка.")
        else:
            raise ValueError("Использование: snapshot create|restore")

    def _memory(self, args: list[str]) -> None:
        if not args:
            report = self.service.memory_report()
            print(f"Студенты: {report['students']}; работы: {report['laboratories']}; попытки: {report['submissions']}")
            print(f"Размер словаря студентов: {report['students_dict_bytes']} байт")
            print(f"Размер словаря работ: {report['laboratories_dict_bytes']} байт")
            print(f"Списки истории студентов: {report['student_submissions_bytes']} байт")
            print(f"Индексы номеров попыток: {report['student_attempt_indexes_bytes']} байт")
            print(f"Записей undo: {report['undo_entries']}; оценка контейнера undo: {report['undo_stack_shallow_bytes']} байт")
            print(f"Текущая память: {report['current_bytes']} байт; пиковая: {report['peak_bytes']} байт")
            print(f"Область измерения: {report['tracking_scope']}")
        elif args == ["profile"]:
            result = self.service.compare_list_generator()
            print(f"Отчетных записей: {result['size']}; проверка обработано: {result['list_count']}/{result['generator_count']}")
            print(f"Сумма лучших процентов: {result['list_score_sum']:.1f}/{result['generator_score_sum']:.1f}")
            print(f"Пик списка: {result['list_peak_bytes']} байт")
            print(f"Пик генератора: {result['generator_peak_bytes']} байт")
        else:
            raise ValueError("Использование: memory [profile]")


def main() -> int:
    import tracemalloc

    # Запускаем до загрузки JSON, чтобы memory действительно видел курс с момента чтения.
    if not tracemalloc.is_tracing():
        tracemalloc.start()
    configure_logging()
    storage = JsonStorage()
    try:
        course = storage.load()
    except CourseTrackerError as exc:
        # Не запускаем пустой курс поверх повреждённого файла.
        print(f"Не удалось загрузить сохраненное состояние: {exc}")
        print("Файл оставлен без изменений. Исправьте или переместите его и повторите запуск.")
        return 2
    cli = CourseCLI(
        CourseService(course, memory_tracking_complete=True), storage
    )
    print("CourseTracker 1.0")
    print("Введите help для просмотра команд.")
    while cli.running:
        try:
            line = input("course-tracker> ")
        except (EOFError, KeyboardInterrupt):
            print()
            try:
                storage.save(cli.service.course)
                print("Данные сохранены. Работа завершена.")
            except CourseTrackerError as exc:
                print(f"Ошибка сохранения: {exc}")
                return 1
            break
        cli.execute(line)
    return 0
