# Отчёт по лабораторной работе № 5

## Итоговое консольное приложение «CourseTracker»

**Результат:** многофайловое консольное приложение для учёта студентов, лабораторных работ и попыток сдачи. Состояние курса хранится в JSON; данные можно импортировать и экспортировать в CSV и JSON; приложение формирует индивидуальные, групповые и лабораторные отчёты, поддерживает ручной снимок состояния, отмену изменений, журналирование в файл и анализ памяти.

**Среда проверки:** Python 3.13.5 (`requirements.txt`: `pytest>=8.0`, `pytest-cov>=5.0`).  
**Запуск приложения:** `python -m course_tracker`.  
**Запуск тестов:** `python -m pytest -q`.  
**Последний автоматический прогон:** `71 passed` (24 теста в `tests/test_models.py` и 47 тестов в `tests/test_services.py`).

> `REPORT.md` — основной архитектурно-аналитический отчёт проекта. `README.md` содержит инструкцию пользователя; этот документ фиксирует архитектуру, инварианты, алгоритмы, работу с памятью, результаты тестирования и исправленные дефекты по фактическому коду пакета `course_tracker`.

## 1. Структура проекта и разделение ответственности

```text
coursetracker_project/
├── course_tracker/
│   ├── __init__.py          # публичный API пакета (__all__, __version__ = "1.0.0")
│   ├── __main__.py          # точка входа python -m course_tracker (SystemExit(main()))
│   ├── cli.py               # интерактивный цикл, shlex.split(), диспетчеризация команд
│   ├── csv_import.py        # построчный импорт студентов и попыток из CSV через сервис
│   ├── exceptions.py        # иерархия предметных исключений CourseTrackerError
│   ├── logging_config.py    # настройка RotatingFileHandler в logs/course_tracker.log
│   ├── models.py            # Student, Laboratory, Submission, Course и валидация JSON-схемы
│   ├── services.py          # CourseService, декоратор log_operation, транзакции, отчёты, память
│   └── storage.py           # atomic_text_writer, JsonStorage, export_json, export_csv
├── tests/
│   ├── test_models.py       # 24 модульных теста моделей, инвариантов и схемы Course
│   └── test_services.py     # 47 тестов сервисов, транзакций, CSV/JSON, CLI и памяти
├── data/
│   ├── students.example.csv
│   └── submissions.example.csv
├── exports/
├── logs/
├── README.md
├── REPORT.md
└── requirements.txt
```

Назначение модулей:

- `models.py` — модели `Student`, `Laboratory`, `Submission`, агрегат `Course`, сериализация (`to_dict`, `from_dict`, `load_dict`) и проверка целостности состояния.
- `services.py` — прикладные операции (`CourseService`), декоратор `log_operation`, контекстный менеджер `transaction`, ограниченная история `undo` (до 500 записей), ручной снимок `snapshot_create`/`snapshot_restore`, отчёты, рейтинги, генераторы и измерение памяти.
- `storage.py` — загрузка и сохранение JSON (`JsonStorage`) и атомарный экспорт JSON/CSV (`atomic_text_writer`, `export_json`, `export_csv`). Модуль не зависит от сервисного слоя.
- `csv_import.py` — проверка заголовков и строк CSV, подсчёт принятых/отклонённых записей (`ImportSummary`) и вызов операций `CourseService`.
- `cli.py` — интерактивный цикл `main()` и диспетчер команд `CourseCLI.execute()` с разбором аргументов через `shlex.split()`, вызовом сервисов и форматированием вывода.
- `exceptions.py` — иерархия ошибок приложения.
- `logging_config.py` — ротируемый файловый журнал без вывода traceback в пользовательскую консоль.
- `tests/` — проверки моделей, сервисов, транзакций, импорта/экспорта, CLI-диспетчера и регрессий.

CLI не содержит вычислений предметной области. `Course` поддерживает согласованность реестров и связей. `CourseService` задаёт транзакционные границы и строит отчёты. `JsonStorage` отвечает за постоянное хранение. `csv_import.py` вынесен отдельно от `storage.py`, так как импорт является прикладной операцией и обязан проходить через сервисные проверки.

## 2. Диаграмма классов

```mermaid
classDiagram
    class Student {
        +str student_id
        +str full_name
        +str group_name
        +date registered_at
        +bool is_active
        -list _submissions
        -dict _attempts_by_lab
        -dict _max_attempt_by_lab
        +tuple submissions
        +__iter__()
        +__len__()
        -_append_submission(submission)
        -_next_attempt_number(laboratory_id)
        -_replace_submission(old, new)
        -_remove_submission(target)
        -_set_active(value)
        -_restore_profile(other)
    }
    class Laboratory {
        +str laboratory_id
        +str title
        +str description
        +float max_score
        +date deadline
        +frozenset tags
        -_restore_from(other)
    }
    class Submission {
        +str student_id
        +str laboratory_id
        +int attempt
        +float score
        +datetime submitted_at
        +str comment
        +str status
        +str review_comment
    }
    class Course {
        -dict _students
        -dict _laboratories
        +tuple students
        +tuple laboratories
        +int student_count
        +int laboratory_count
        +add_student(student)
        +add_laboratory(laboratory)
        +add_submission(...)
        +get_student(id)
        +get_laboratory(id)
        +get_submission(student_id, lab_id, attempt)
        +set_submission_status(...)
        +search_students(query)
        +search_laboratories(query)
        +missing_laboratories(id)
        +iter_submissions()
        +to_dict()
        +from_dict(data)
        +load_dict(data)
        +__iter__()
        +__len__()
        +__contains__(student_id)
    }
    class CourseService {
        +Course course
        +int MAX_UNDO_HISTORY = 500
        -list _undo_stack
        -dict _manual_snapshot
        -bool _tracing_started_before_course_load
        +transaction(label, inverse_action)
        +add_student(...)
        +add_laboratory(...)
        +set_student_active(student_id, is_active)
        +submit(...)
        +change_submission_status(...)
        +undo()
        +snapshot_create()
        +snapshot_restore()
        +student_report(id, include_submissions, include_missing)
        +iter_student_reports(...)
        +group_report()
        +laboratory_reports()
        +laboratory_report(id)
        +missing_report()
        +top_students(limit)
        +memory_report()
        +compare_list_generator(size)
    }
    class JsonStorage {
        +Path path
        +load()
        +save(course)
    }
    Course "1" *-- "0..*" Student : реестр _students
    Course "1" *-- "0..*" Laboratory : реестр _laboratories
    Student "1" *-- "0..*" Submission : история _submissions
    CourseService --> Course : управляет
    JsonStorage ..> Course : сериализует
    Submission ..> Student : student_id
    Submission ..> Laboratory : laboratory_id
```

`Course` владеет реестрами студентов (`_students`) и лабораторных работ (`_laboratories`). `Student` содержит приватный список истории `_submissions` и индексы номеров попыток `_attempts_by_lab` и `_max_attempt_by_lab`; наружу история доступна как неизменяемый кортеж-снимок через свойство `submissions`. Это сохраняет быстрый O(1) append без публичного доступа к изменяемому списку. `Submission` хранит идентификаторы связанных сущностей (`student_id`, `laboratory_id`), а не ссылки на объекты. Запись `Submission` неизменяема (`@dataclass(frozen=True)`): смена статуса через `Course.set_submission_status()` создаёт новую запись через `dataclasses.replace()` и заменяет старую в истории. Публичный метод `Student.add_submission()` отсутствует: новая попытка создаётся только через `Course.add_submission()`, где доступны сведения о студенте, работе, максимальном балле и следующем номере.

### Основные инварианты

- **Student:** `student_id`, `full_name` и `group_name` должны быть непустыми строками; `student_id` не содержит пробелов и не меняется после создания; `registered_at` — календарная дата `date` (не `datetime`); `is_active` — строго `bool` (`type(value) is bool`), в том числе при последующем изменении через `_set_active()`. Поля профиля и внутренние коллекции защищены в `__setattr__` от прямого присваивания в обход сервисного слоя.
- **Laboratory:** `laboratory_id` и `title` непустые; `laboratory_id` не содержит пробелов и не меняется; `description` — строка; `max_score` — конечное положительное число (`math.isfinite(value)` и `value > 0`, `bool` отклоняется) и неизменяем после создания; `deadline` — дата `date`; `tags` не пустые, нормализуются через `.strip().casefold()` и хранятся как `frozenset`.
- **Submission:** `student_id` и `laboratory_id` непустые и без пробелов; `attempt` — положительное целое (`type(value) is int` и `value >= 1`; `bool`, `float` и строка отклоняются); `score` — конечное неотрицательное число (`score >= 0`); `submitted_at` — `datetime`; `comment` и `review_comment` — строки; `status` входит в `{"submitted", "accepted", "rejected"}`.
- **Course:** `student_id` и `laboratory_id` уникальны; нельзя зарегистрировать студента с уже заполненной историей попыток; при добавлении попытки проверяются существование студента и работы, активность студента (`student.is_active is True`) и диапазон `0 <= score <= laboratory.max_score`; номер следующей попытки вычисляется как `_max_attempt_by_lab.get(laboratory_id, 0) + 1`.

Верхняя граница балла проверяется в `Course.add_submission()`, поскольку только агрегат `Course` знает максимальный балл соответствующей работы. Изменение `max_score` после создания запрещено: иначе ранее корректная попытка могла бы оказаться выше нового максимума.

## 3. Диаграмма зависимостей модулей

```mermaid
flowchart TD
    MAIN[__main__.py] --> CLI[cli.py]
    CLI --> SERVICE[services.py]
    CLI --> STORE[storage.py]
    CLI --> CSV[csv_import.py]
    CLI --> LOG[logging_config.py]
    SERVICE --> MODELS[models.py]
    SERVICE --> EXC[exceptions.py]
    MODELS --> EXC
    STORE --> MODELS
    STORE --> EXC
    CSV --> SERVICE
    CSV --> EXC
```

Зависимости направлены строго от интерфейса к прикладному слою и моделям. `models.py` зависит только от `exceptions.py` и стандартной библиотеки. `storage.py` не импортирует `CourseService`; CSV-импорт вынесен в `csv_import.py`, который вызывает методы `CourseService`. Это исключает циклические зависимости и смешение ответственности между сериализацией и прикладной оркестрацией.

## 4. Выбор коллекций

| Коллекция | Где используется | Обоснование |
|---|---|---|
| `dict[str, Student]` | Реестр `_students` в `Course` | Поиск по `student_id` в среднем за O(1), естественная проверка уникальности ключа |
| `dict[str, Laboratory]` | Реестр `_laboratories` в `Course` | Прямой доступ к параметрам лабораторной работы в среднем за O(1) |
| `list[Submission]` + `tuple[Submission, ...]` | Приватная история `_submissions` и свойство `Student.submissions` | Внутренний список даёт O(1) добавление в конец; наружу выдаётся неизменяемый кортеж-снимок, а элементы `Submission` неизменяемы (`frozen=True`) |
| `dict[str, set[int]]` и `dict[str, int]` | Индексы `_attempts_by_lab` и `_max_attempt_by_lab` в `Student` | Проверка уникальности номера попытки и вычисление следующего номера за O(1) без сканирования всей истории |
| `frozenset[str]` | Теги `Laboratory.tags` и допустимые статусы `VALID_STATUSES` | Исключает повторы и защищает набор от изменения после создания |
| `set[str]` | Множество `completed` в `missing_laboratories()` и `student_report()` | Хранение уникальных ID принятых работ и проверка принадлежности в среднем за O(1) |
| Генераторы | `Course.iter_submissions()`, `CourseService.iter_student_reports()` | Элементы выдаются лениво по мере потребления без обязательной материализации полной выборки в памяти |
| `list[_UndoEntry]` | Стек `_undo_stack` в `CourseService` | Хранит компактные обратные действия (до 500 записей), а не полные копии состояния курса после каждой мутации |
| `dict`/`list` из JSON-совместимых примитивов | Ручной снимок `_manual_snapshot` (`Course.to_dict()`) | Полностью отделён от ссылок на объекты текущего `Course`, безопасно сериализуется и восстанавливается |

## 5. Алгоритмы и оценка сложности

### 5.1. Поиск несданных лабораторных работ (`Course.missing_laboratories`)

Критерий выполнения: лабораторная считается закрытой, если у студента существует хотя бы одна попытка со статусом `accepted`. Попытки со статусами `submitted` и `rejected` работу не закрывают.

Псевдокод:

```text
function missing_laboratories(student_id):
    student = get_student(student_id)
    completed = empty set
    for item in student:
        if item.status == "accepted":
            completed.add(item.laboratory_id)

    missing = empty list
    for lab_id, lab in _laboratories.items():
        if lab_id not in completed:
            missing.append(lab)
    return missing
```

Пусть `A_i` — количество попыток конкретного студента, `L` — общее число лабораторных работ в курсе, `U` — число различных работ со статусом `accepted` у этого студента (`U <= min(A_i, L)`). Построение множества `completed` требует O(A_i) в среднем; обход словаря `_laboratories` — O(L) в среднем. Итоговая временная сложность — **O(A_i + L)**, дополнительная память — **O(U + M)**, где `M` — количество возвращаемых несданных работ.

### 5.2. Рейтинг студентов по лучшему принятому проценту (`CourseService.top_students`)

Абсолютные баллы разных лабораторных напрямую сравнивать некорректно: `90/100` и `45/50` дают одинаковый относительный результат — 90%. Для каждой попытки процент рассчитывается функцией `_percentage(score, maximum)` без промежуточного переполнения `100 * score`:

\[
P = \left(rac{score}{max\_score}ight) \cdot 100.0
\]

Рейтинг использует лучший процент только среди попыток со статусом `accepted` (`best_accepted_percentage`). Студенты без принятых попыток в рейтинг не входят. При сортировке по убыванию дополнительно используются `full_name.casefold()` и `student_id` по возрастанию для детерминированного порядка. Граничная ничья сохраняется с абсолютным допуском `abs_tol=1e-9` через `math.isclose()`; все лидеры с одинаковым граничным процентом остаются в выдаче, а в CLI (`CourseCLI._top`) получают одинаковую соревновательную позицию.

Псевдокод:

```text
function top_students(limit):
    validate limit is positive int
    ranked = [
        row for row in iter_student_reports(include_submissions=False, include_missing=False)
        if row["best_accepted_percentage"] is not None
    ]
    sort ranked by (-row["best_accepted_percentage"], row["full_name"].casefold(), row["student_id"])
    if len(ranked) <= limit:
        return ranked
    boundary = ranked[limit - 1]["best_accepted_percentage"]
    return [
        row for row in ranked
        if row["best_accepted_percentage"] > boundary
           or isclose(row["best_accepted_percentage"], boundary, rel_tol=0.0, abs_tol=1e-9)
    ]
```

Пусть `S` — число студентов, `A` — общее число попыток, `U_max` — максимальное число различных принятых лабораторных у одного студента. Компактный `student_report()` обходит историю каждого студента за один проход, не материализует список попыток и не строит список несданных работ. Формирование всех компактных отчётов требует O(A + S), сортировка — O(S log S), фильтрация граничной ничьей — O(S). Итоговая временная сложность — **O(A + S log S)**. Дополнительная память — **O(S + U_max)**. Полный индивидуальный отчёт (по умолчанию в `student_report()`) дополнительно формирует `submissions` и `missing_labs` за O(A_i + L), но в рейтинге и групповой статистике не используется.

### 5.3. Групповая статистика (`CourseService.group_report`)

Групповой отчёт строит компактный отчёт по каждому студенту (`iter_student_reports()`), затем одним проходом просматривает все попытки курса (`iter_submissions()`) и обновляет средние значения методом онлайн-усреднения. Средний абсолютный балл (`average_score`) и средний процент попытки (`average_attempt_percentage`) взвешены по попыткам: студент с большим числом пересдач имеет пропорционально больший вес. Отдельно рассчитывается средний лучший принятый процент (`average_accepted_percentage`), где каждый студент с хотя бы одной принятой попыткой учитывается ровно один раз. Распределение по диапазонам (`distribution`) также учитывает только студентов с принятой попыткой и каждого из них один раз.

Временная сложность — **O(A + S + G)**, где `G` — количество учебных групп; поскольку `G <= S`, итоговая оценка — **O(A + S)**. Дополнительная память — **O(S + G + U_max)**.

Диапазоны распределения непрерывны и не перекрываются: `<50%`, `50–<70%`, `70–<90%`, `90–100%`.

### 5.4. Назначение номера следующей попытки и пакетные отчёты по лабораторным

- **Назначение номера попытки:** у каждого `Student` поддерживаются индекс множеств использованных номеров `_attempts_by_lab` и индекс максимального номера `_max_attempt_by_lab`. Проверка дубликата и вычисление следующего номера `max_attempt + 1` выполняются в среднем за **O(1)** без повторного сканирования истории. При откате/удалении попытки номер удаляется из множества; если был удалён текущий максимум, новое максимальное значение пересчитывается по оставшемуся множеству (O(k) для редкой операции отмены).
- **Отчёты по всем лабораторным (`CourseService.laboratory_reports`):** создаёт корзину для каждой лабораторной, за один проход по `iter_submissions()` распределяет попытки по `laboratory_id`, затем вычисляет агрегаты (включая безопасное инкрементальное среднее `_safe_mean()`). Временная сложность — **O(A + L)**, дополнительная память — **O(A + L)**. Именно этот пакетный метод используется в CLI при JSON-экспорте (`export json`).

## 6. Итераторы и генераторы

- `Course.__iter__()` при каждом вызове возвращает новый независимый итератор `iter(self._students.values())` без копирования реестра в кортеж или список. Как и для любого словаря Python, изменять размер реестра во время обхода нельзя.
- `Student.__iter__()` возвращает новый независимый итератор `iter(self._submissions)` по приватному списку попыток без копирования; свойство `submissions` выдаёт неизменяемый кортеж-снимок.
- `Course.iter_submissions()` — генератор, последовательно выдающий попытки всех студентов через `yield from student`.
- `CourseService.iter_student_reports()` — генератор индивидуальных отчётов. По умолчанию вызывается в компактном режиме (`include_submissions=False, include_missing=False`), поэтому при обходе не создаются списки истории попыток и списки несданных работ.

## 7. Схема ссылок: текущее состояние и снимок

```mermaid
flowchart TB
    subgraph CURRENT[Текущее состояние Course]
        C[Course]
        SD[dict _students]
        LD[dict _laboratories]
        S1[Student s001]
        S2[Student s002]
        L1[Laboratory lab_01]
        A1[Immutable Submission attempt 1]
        C --> SD
        C --> LD
        SD --> S1
        SD --> S2
        LD --> L1
        S1 --> A1
    end
    SNAP[Независимые dict/list/скаляры _manual_snapshot]
    CURRENT -. Course.to_dict .-> SNAP
```

Ручной снимок создаётся вызовом `Course.to_dict()`: метод формирует новые словари, списки и неизменяемые скалярные значения (`str`, `int`, `float`, `bool`), не содержащие ссылок на изменяемые структуры текущего `Course`. Последующие изменения курса не влияют на ранее созданный `_manual_snapshot`.

Обычный `undo` отслеживает только мутации, выполненные через `CourseService` (включая все команды CLI); прямые вызовы методов `Course` вне сервисного слоя в журнал отмены не попадают. Вместо копирования всего курса перед каждой операцией сервис формирует компактное обратное действие (`_UndoEntry`): удалить добавленного студента/работу/попытку, восстановить прежний флаг `is_active` либо заменить обновлённую попытку предыдущей неизменяемой записью `Submission`. Стек `_undo_stack` ограничен последними **500** операциями (`MAX_UNDO_HISTORY = 500`).

`snapshot_restore()` — барьер истории: перед заменой состояния сохраняется снимок `before = self.course.to_dict()`, выполняется `self.course.load_dict(self._manual_snapshot)`, старый `_undo_stack` очищается и в него помещается ровно одна запись восстановления `before`. Это предотвращает накопление множества полных копий курса в стеке при серии восстановлений. Метод `Course.load_dict()` сначала полностью валидирует данные во временном объекте через `from_dict()`, а затем обновляет уже существующие экземпляры `Student` и `Laboratory` по их идентификаторам (`_restore_profile`, `_restore_from`), благодаря чему внешние ссылки на сущности с теми же ID сохраняют идентичность.

## 8. Анализ памяти и сравнение списка с генератором

### Инструменты измерения в приложении

- **`memory` (`CourseService.memory_report`):** возвращает число студентов, лабораторных работ и попыток, размеры основных контейнеров через `sys.getsizeof()` (`_students`, `_laboratories`, списки `_submissions`, индексы `_attempts_by_lab` и `_max_attempt_by_lab`), число записей в `_undo_stack`, лимит истории (`500`), неглубокую оценку памяти стека отмены (включая замыкания и значения по умолчанию `undo`-функций), а также текущую и пиковую память по `tracemalloc` и область трассировки (`tracking_scope`). В документации и отчёте учитывается, что `sys.getsizeof()` возвращает размер самого контейнера без рекурсивного обхода всех вложенных объектов.
- **Область трассировки `tracemalloc`:** в `cli.main()` вызов `tracemalloc.start()` выполняется **до** `storage.load()`, поэтому `CourseService(course, memory_tracking_complete=True)` фиксирует полную область измерения с момента загрузки состояния. Если `CourseService` создаётся поверх уже существующего внешнего `Course` без активной до этого трассировки, область помечается как частичная.
- **`memory profile` (`CourseService.compare_list_generator(size=100_000)`):** запускает изолированный дочерний процесс (`subprocess.run([sys.executable, "-c", worker, str(size)])`), чтобы не сбрасывать пик `tracemalloc` родительского процесса CLI. В дочернем процессе создаётся курс на `size` (по умолчанию 100 000) реальных объектов `Student` и `Submission`, после чего замеряется дополнительный пик памяти над базовым уровнем (`list_peak - base` против `generator_peak - base`) при материализации `list(service.iter_student_reports())` и при последовательном обходе генератора `for row in service.iter_student_reports()`. Дополнительно сверяются количество обработанных записей (`list_count == generator_count`) и контрольная сумма `best_percentage` (`math.isclose(list_score_sum, generator_score_sum)`).

Принципиальная разница между подходами:

| Способ получения отчётов | Поведение в памяти | Оценка дополнительной памяти |
|---|---|---|
| Материализация списком `list(service.iter_student_reports())` | Создаёт и одновременно удерживает в памяти все `N` словарей отчётов и сам массив указателей списка | **O(N)** — растёт линейно с числом студентов |
| Потоковый обход генератора `for row in service.iter_student_reports()` | Формирует один словарь компактного отчёта на текущую итерацию и освобождает его при переходе к следующему студенту | **O(1)** относительно числа студентов (плюс O(U_max) на множество принятых работ одного студента) |

## 9. Иерархия исключений

```mermaid
classDiagram
    Exception <|-- CourseTrackerError
    CourseTrackerError <|-- ValidationError
    ValidationError <|-- DuplicateStudentError
    ValidationError <|-- DuplicateLaboratoryError
    CourseTrackerError <|-- NotFoundError
    CourseTrackerError <|-- PersistenceError
    CourseTrackerError <|-- SnapshotError
```

- `CourseTrackerError` — базовое исключение предметной области.
- `ValidationError` — нарушение инвариантов моделей, типов или допустимых диапазонов значений.
- `DuplicateStudentError` и `DuplicateLaboratoryError` — наследники `ValidationError` при попытке повторно зарегистрировать существующий ID.
- `NotFoundError` — студент, лабораторная работа или попытка с заданными ключами не найдены.
- `PersistenceError` — ошибка чтения/записи файлов, неполная или повреждённая структура JSON, неподдерживаемая версия схемы, некорректные заголовки CSV.
- `SnapshotError` — попытка вызвать `snapshot restore` до создания снимка (`snapshot create`).
- В `CourseCLI.execute()` перехватываются `(CourseTrackerError, ValueError, TypeError, OSError)` с выводом понятного сообщения пользователю без аварийного завершения цикла.
- В `cli.main()` при ошибке загрузки состояния (`CourseTrackerError`) приложение не перезаписывает повреждённый файл пустым курсом и завершается с кодом `2`; при ошибке сохранения на `EOFError`/`KeyboardInterrupt` возвращает код `1`; при штатном завершении возвращает `0`.

## 10. Атомарное сохранение и транзакция

### Атомарная запись JSON и CSV (`atomic_text_writer` в `storage.py`)

1. Целевой каталог создаётся через `target.parent.mkdir(parents=True, exist_ok=True)`.
2. Если целевой файл уже существует, считываются его биты прав доступа (`stat.S_IMODE(target.stat().st_mode)`).
3. В том же каталоге создаётся временный файл со случайным именем `.{target.name}.{token_hex(8)}.tmp` с флагами `os.O_WRONLY | os.O_CREAT | os.O_EXCL` и базовым режимом `0o666` (с учётом системного `umask`).
4. Для существующего целевого файла восстанавливаются его права доступа (`os.fchmod` на POSIX или `os.chmod` на платформах без `fchmod`).
5. Данные записываются в UTF-8 (`allow_nan=False` для JSON), затем выполняются `stream.flush()` и `os.fsync(stream.fileno())`.
6. Атомарная замена целевого файла выполняется через `os.replace(temporary_path, target)` в пределах одного каталога/файловой системы.
7. На POSIX-системах (при наличии `os.O_DIRECTORY`) выполняется best-effort `os.fsync()` родительского каталога для фиксации переименования.
8. При любом исключении или прерывании (`except BaseException`) до завершения замены файловый дескриптор закрывается, временный файл удаляется (`unlink(missing_ok=True)`), а исходный целевой файл остаётся нетронутым.

### Транзакция прикладной операции (`CourseService.transaction` в `services.py`)

```python
@contextmanager
def transaction(self, label: str, inverse_action: UndoAction) -> Iterator[None]:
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
```

Перед изменением состояния каждая операция `CourseService` подготавливает обратное действие `inverse_action`. При любом сбое или прерывании (`BaseException`, включая `KeyboardInterrupt`) выполняется немедленный откат без добавления записи в `_undo_stack`. При успешном завершении обратное действие помещается в стек отмены (с вытеснением самой старой записи при превышении лимита `500`). Если при вызове `undo()` само обратное действие выбросит исключение, запись возвращается обратно в `_undo_stack`.

## 11. Импорт, экспорт и логирование

- **JSON-хранилище (`JsonStorage`):** хранит корневой объект с обязательными ключами `version` (`1`), `students` и `laboratories`. Все поля, типы и связи строго валидируются в `Course.from_dict()`; `review_comment` поддерживается как необязательное поле попытки для совместимости с ранними файлами версии 1.
- **CSV студентов (`import_students_csv`):** обязательные столбцы `student_id`, `full_name`, `group_name`; необязательные `registered_at` (ISO `YYYY-MM-DD`) и `is_active` (`true/false`, `1/0`, `yes/no`).
- **CSV попыток (`import_submissions_csv`):** обязательные столбцы `student_id`, `laboratory_id`, `score`; необязательные `comment`, `status`, `submitted_at` (ISO 8601), `review_comment`. Комментарий студента (`comment`) и замечание проверяющего (`review_comment`) хранятся раздельно.
- **Устойчивость импорта:** поддерживаются UTF-8 и UTF-8 с BOM (`utf-8-sig`); проверяются дубликаты заголовков, лишние и недостающие колонки; некорректная строка увеличивает `summary.rejected` и записывает причину в `summary.errors`, не прерывая импорт остальных строк.
- **Экспорт (`export json`, `export csv`):** использует атомарную запись; при JSON-экспорте отчёт по всем лабораторным строится одним пакетным проходом `laboratory_reports()` за O(A + L); при CSV-экспорте выгружается сводная таблица по студентам с абсолютными и процентными показателями.
- **Логирование (`configure_logging` + `@log_operation`):** `RotatingFileHandler` пишет в `logs/course_tracker.log` (лимит `1_000_000` байт, `backupCount=3`, UTF-8). Декоратор `log_operation` фиксирует длительность успешных операций и полный traceback исключений в лог-файл, не засоряя пользовательскую консоль.

## 12. Тестирование и проверенные сценарии

Модульные и интеграционные тесты размещены в двух файлах, как предусмотрено заданием: `tests/test_models.py` (24 теста) и `tests/test_services.py` (47 тестов) — суммарно **71 тест**. В тестах проверяются модели и сервисы напрямую, а маршрутизация команд CLI проверяется прямым вызовом `CourseCLI.execute()` во временных каталогах `tmp_path` без интерактивного ввода и без изменения рабочих данных проекта.

| Файл | Проверяемая область | Ключевые тестовые сценарии (фактические тесты проекта) |
|---|---|---|
| `tests/test_models.py` | `Student` | Создание валидного студента; отклонение пустого ID, пробелов в ID и пустого имени; строгий тип `is_active` при инициализации и присваивании; запрет прямого изменения полей профиля и `_submissions`; отсутствие публичного `add_submission()`; неизменяемый кортеж `submissions` |
| `tests/test_models.py` | `Laboratory` | Создание работы и нормализация тегов в `frozenset`; отклонение неположительного или бесконечного `max_score`, `bool` вместо числа и некорректного типа `description`; запрет изменения полей после создания |
| `tests/test_models.py` | `Submission` | Отклонение `attempt < 1`, `bool`, `float` и строк в номере попытки; отклонение отрицательного `score` и пробелов в ID; валидация типов `comment` и `status`; неизменяемость `Submission` (`FrozenInstanceError`); раздельное хранение `comment` и `review_comment` |
| `tests/test_models.py` | `Course` и JSON-схема | Независимые повторные итераторы `iter(course)`; запрет регистрации студента с готовой историей; отклонение дубликатов номеров попыток и несписочных `tags` при загрузке из словаря |
| `tests/test_services.py` | Регистрация и попытки | Отклонение дубликата студента и балла выше максимума работы; последовательная нумерация попыток, лучший и средний балл; вычисление `missing_laboratories()` до и после `accepted`; раздельное сохранение `comment` и `review_comment` |
| `tests/test_services.py` | Рейтинг и отчёты | Нормализованный рейтинг (`90/100` и `45/50`); исключение студентов без `accepted`; граничная ничья в `top_students()`; компактный режим отчёта в `group_report()`; разбивка по учебным группам; непрерывные границы корзин распределения; отсутствие переполнения на `1e308`; пакетный `laboratory_reports()` за один проход |
| `tests/test_services.py` | Транзакции, `undo` и снимки | Откат при ошибке и при `KeyboardInterrupt`; сохранение идентичности объектов при ошибке и `load_dict()`; отсутствие записи в `undo` при сбое; восстановление следующего номера попытки после `undo` и `snapshot_restore()`; ограничение стека в 500 операций; барьер `snapshot_restore()` |
| `tests/test_services.py` | CSV, JSON и атомарная запись | Валидация дат/времени до мутации; поддержка UTF-8 BOM; отклонение дубликатов заголовков и лишних колонок; продолжение импорта после ошибочной строки; round-trip JSON с `review_comment`; строгая проверка схемы и числовых типов; сохранение исходного файла при ошибке и `KeyboardInterrupt`; сохранение прав существующего файла и учёт `umask` для нового |
| `tests/test_services.py` | CLI, точка входа и память | Сквозной прогон обработчиков `CourseCLI.execute()`; код завершения `2` в `main()` при повреждённом файле состояния; передача кода выхода в `__main__.py`; логирование traceback только в файл; проверка `tracking_scope` и изолированный запуск `compare_list_generator()` |

## 13. Найденные дефекты и исправления

В ходе разработки и аудита кода и документации были выявлены и устранены следующие дефекты:

| № | Дефект | Исправление |
|---:|---|---|
| 1 | Переданный пустой экземпляр `Course` терялся из-за проверки `course or Course()`, так как пустой `Course` имеет `__len__() == 0` | Заменено на явную проверку `course is not None` в `CourseService.__init__()`; добавлен тест идентичности экземпляра |
| 2 | Неполный JSON-файл вида `{"version": 1}` мог восприниматься как пустой курс, а последующий `exit` перезаписывал файл | Введена строгая проверка обязательных и неизвестных ключей в `Course.from_dict()`; при ошибке загрузки `main()` завершается с кодом `2` без перезаписи файла |
| 3 | Возможность прямого изменения полей профиля `Student` и параметров `Laboratory` (включая `max_score`) в обход сервисного слоя | В `Student.__setattr__()` и `Laboratory.__setattr__()` запрещено повторное присваивание публичных атрибутов после инициализации |
| 4 | Изменяемость записей истории попыток и риск затирания комментария студента при отклонении попытки | `Submission` сделан `frozen=True`, смена статуса выполняется через `dataclasses.replace()`, а причина отклонения вынесена в отдельное поле `review_comment` |
| 5 | Сравнение абсолютных баллов разных шкал в рейтинге и попадание отклонённых попыток в `top` | Рейтинг переведён на лучший процент среди попыток со статусом `accepted` (`best_accepted_percentage`); студенты без принятых попыток исключены |
| 6 | Промежуточное переполнение при вычислении процентов `100 * score` и суммы больших конечных `float` | Введены `_percentage(score, maximum)` через `(score / maximum) * 100.0` и инкрементальное среднее `_safe_mean()` |
| 7 | Приём `bool` и `float` вместо целочисленного номера попытки (`True == 1`) | Введена строгая проверка `type(value) is int` в `_positive_attempt_number()` |
| 8 | Копирование всего состояния курса перед каждой операцией для `undo` и накопление полных копий при серии `snapshot_restore()` | Обычные операции сохраняют компактные обратные действия (лимит 500), а `snapshot_restore()` очищает старый стек и оставляет один обратный снимок |
| 9 | Запуск `tracemalloc` после загрузки курса и сброс пика памяти основного приложения при вызове `memory profile` | `tracemalloc.start()` перенесён до `storage.load()` в `main()`, добавлен контроль `tracking_scope`, а `compare_list_generator()` вынесен в дочерний процесс |
| 10 | Прерывание `KeyboardInterrupt` могло обойти откат транзакции или оставить временный файл при записи | Обработка переведена на `except BaseException` в `CourseService.transaction()` и `atomic_text_writer()` |
| 11 | Несоответствие прежней версии отчёта фактической кодовой базе (завышенное число тестов в описании, ссылки на незафиксированные ручные замеры) | Отчёт синхронизирован с актуальным составом модулей, сигнатурами методов и 71 автоматическим тестом в `tests/test_models.py` и `tests/test_services.py` |

## 14. Пример работы приложения

```text
CourseTracker 1.0
Введите help для просмотра команд.
course-tracker> student add s001 "Анна Смирнова" P3120
Студент s001 добавлен.
course-tracker> lab add lab_01 "Базовые типы" 100 2026-10-15 python,types
Лабораторная работа lab_01 добавлена.
course-tracker> submit s001 lab_01 87.5 "Первая попытка"
Сохранена попытка № 1.
course-tracker> submission accept s001 lab_01 1
Попытка получила статус accepted.
course-tracker> report student s001
Анна Смирнова (s001)
Попыток: 1; лучший балл: 87.50; средний балл: 87.50
Лучший процент по всем попыткам: 87.5%; средний: 87.5%
Лучший принятый результат: 87.5% по работе lab_01
Прогресс: 1/1 (100.0%)
Несданные работы: нет
course-tracker> top 5
1. Анна Смирнова (s001) — 87.5% (принятая попытка по работе lab_01: 87.50 балла)
course-tracker> exit
Данные сохранены. Работа завершена.
```

## 15. Итоговый вывод

В рамках единого многофайлового приложения **CourseTracker** объединены ключевые механизмы и разделы курса Python:

- **Типы данных и коллекции:** словари `dict`, кортежи `tuple`, множества `set`, `frozenset`, списки `list` и генераторы применены в соответствии с требованиями к сложности доступа и неизменяемости.
- **Ссылочная модель и копирование:** связи между сущностями инкапсулированы в агрегате `Course`; ручные снимки строятся из независимых JSON-совместимых структур; восстановление через `load_dict()` сохраняет идентичность существующих объектов по ID.
- **Алгоритмы:** реализованы поиск без учёта регистра, фильтрация несданных работ за O(A_i + L), нормализованный рейтинг с сохранением граничных ничьих за O(A + S log S) и пакетная агрегация лабораторных за O(A + L).
- **Итераторы и генераторы:** классы `Course` и `Student` поддерживают независимый повторный обход (`__iter__`, `__len__`), а генераторы `iter_submissions()` и `iter_student_reports()` обеспечивают потоковую обработку без лишней материализации данных.
- **Объектная модель Python:** применены классы, `dataclass` (включая `frozen=True`), свойства `@property`, контроль атрибутов в `__setattr__` и инкапсуляция внутренних индексов.
- **Исключения:** выстроена иерархия `CourseTrackerError`, ошибки предметной области перехватываются на границах CLI и CSV-импорта без аварийного завершения.
- **Файлы и сериализация:** реализованы строгая JSON-схема (`JsonStorage`), устойчивый построчный импорт CSV (`csv_import.py`) и атомарная замена файлов (`atomic_text_writer`).
- **Декораторы и контекстные менеджеры:** декоратор `@log_operation` журналирует время выполнения и ошибки сервисных методов в ротируемый файл, а контекстные менеджеры `transaction()` и `atomic_text_writer()` гарантируют откат изменений и очистку временных файлов при сбоях.
- **Тестирование и анализ памяти:** 71 автоматический тест проверяет модели, сервисы, граничные случаи и регрессии; модули `sys.getsizeof()` и `tracemalloc` используются для диагностики коллекций и сравнения списка с генератором.
