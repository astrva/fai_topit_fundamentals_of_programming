import pytest

from course_tracker.exceptions import DuplicateStudentError, ValidationError
from course_tracker.services import CourseService


def make_service():
    service = CourseService()
    service.add_student("s001", "Анна Смирнова", "P3120")
    service.add_student("s002", "Иван Петров", "P3120")
    service.add_laboratory("lab_01", "Базовые типы", 100, "2026-10-15", "python,types")
    service.add_laboratory("lab_02", "Функции", 50, "2026-10-22", "python")
    return service


def test_duplicate_student_registration_is_rejected():
    service = make_service()

    with pytest.raises(DuplicateStudentError):
        service.add_student("s001", "Другой студент", "P3120")
    assert len(service.course) == 2


def test_submission_rejects_score_above_laboratory_maximum():
    service = make_service()

    with pytest.raises(ValidationError):
        service.submit("s001", "lab_02", 50.1)
    assert len(service.course.get_student("s001")) == 0


def test_multiple_attempts_receive_sequential_numbers_and_best_score():
    service = make_service()

    first = service.submit("s001", "lab_01", 60, "Первая попытка")
    second = service.submit("s001", "lab_01", 85, "Вторая попытка")
    report = service.student_report("s001")

    assert first.attempt == 1
    assert second.attempt == 2
    assert report["attempts_count"] == 2
    assert report["best_score"] == 85
    assert report["average_score"] == pytest.approx(72.5)


def test_student_average_score_is_calculated():
    service = make_service()
    service.submit("s001", "lab_01", 80)
    service.submit("s001", "lab_02", 40)

    assert service.student_report("s001")["average_score"] == pytest.approx(60)


def test_missing_laboratories_include_not_accepted_work():
    service = make_service()
    service.submit("s001", "lab_01", 80)

    assert [lab.laboratory_id for lab in
            service.course.missing_laboratories("s001")] == ["lab_01", "lab_02"]

    service.change_submission_status("s001", "lab_01", 1, "accepted")
    assert [lab.laboratory_id for lab in
            service.course.missing_laboratories("s001")] == ["lab_02"]


def test_undo_restores_previous_state():
    service = make_service()
    service.add_student("s003", "Мария Иванова", "P3120")

    assert "s003" in service.course
    assert service.undo() is True
    assert "s003" not in service.course


def test_transaction_rolls_back_after_failed_change():
    service = make_service()
    before = len(service.course)

    with pytest.raises(DuplicateStudentError):
        service.add_student("s001", "Дубликат", "P3120")

    assert len(service.course) == before


def test_snapshot_is_independent_from_later_changes():
    service = make_service()
    service.snapshot_create()
    service.add_student("s003", "Мария Иванова", "P3120")
    service.snapshot_restore()

    assert "s003" not in service.course


def test_top_includes_students_tied_at_limit():
    service = make_service()
    service.submit("s001", "lab_01", 90)
    service.submit("s002", "lab_01", 90)
    service.change_submission_status("s001", "lab_01", 1, "accepted")
    service.change_submission_status("s002", "lab_01", 1, "accepted")

    assert {row["student_id"] for row in service.top_students(1)} == {"s001", "s002"}


def test_service_keeps_the_exact_empty_course_instance():
    from course_tracker.models import Course

    course = Course()
    service = CourseService(course)
    assert service.course is course


def test_service_ranks_students_by_normalized_percentage_not_raw_score():
    service = CourseService()
    service.add_student("s001", "Анна", "P3120")
    service.add_student("s002", "Борис", "P3120")
    service.add_laboratory("lab_100", "Работа из 100", 100, "2026-10-15")
    service.add_laboratory("lab_050", "Работа из 50", 50, "2026-10-15")
    service.submit("s001", "lab_100", 90)
    service.submit("s002", "lab_050", 45)
    service.change_submission_status("s001", "lab_100", 1, "accepted")
    service.change_submission_status("s002", "lab_050", 1, "accepted")

    leaders = service.top_students(1)
    assert {row["student_id"] for row in leaders} == {"s001", "s002"}
    assert all(row["best_accepted_percentage"] == pytest.approx(90) for row in leaders)


def test_student_average_percentage_normalizes_each_lab_attempt():
    service = make_service()
    service.submit("s001", "lab_01", 80)  # 80 %
    service.submit("s001", "lab_02", 25)  # 50 %

    report = service.student_report("s001")
    assert report["average_score"] == pytest.approx(52.5)
    assert report["average_percentage"] == pytest.approx(65)


def test_status_change_keeps_student_comment_and_stores_review_comment_separately():
    service = make_service()
    original = service.submit("s001", "lab_01", 80, "Ссылка на решение")
    rejected = service.change_submission_status(
        "s001", "lab_01", 1, "rejected", "Не пройдены тесты"
    )

    assert original.status == "submitted"
    assert rejected.status == "rejected"
    assert rejected.comment == "Ссылка на решение"
    assert rejected.review_comment == "Не пройдены тесты"
    accepted = service.change_submission_status("s001", "lab_01", 1, "accepted")
    assert accepted.comment == "Ссылка на решение"
    assert accepted.review_comment == ""
    assert service.course.get_submission("s001", "lab_01", 1) is accepted


def test_next_attempt_uses_max_existing_number_plus_one_after_json_restore():
    from course_tracker.models import Course

    service = make_service()
    state = service.course.to_dict()
    state["students"][0]["submissions"] = [{
        "student_id": "s001", "laboratory_id": "lab_01", "attempt": 3,
        "score": 70, "submitted_at": "2026-09-01T10:00:00",
        "comment": "Импортированная попытка", "status": "submitted",
    }]
    restored = Course.from_dict(state)
    service = CourseService(restored)

    created = service.submit("s001", "lab_01", 80)
    assert created.attempt == 4


def test_service_rejects_non_boolean_activity_update():
    service = make_service()
    with pytest.raises(ValidationError):
        service.set_student_active("s001", "false")
    assert service.course.get_student("s001").is_active is True


def test_top_limit_must_be_positive_integer():
    service = make_service()
    for value in (0, -1, 1.5, True, "2"):
        with pytest.raises(ValidationError):
            service.top_students(value)


def test_student_csv_import_validates_optional_fields_before_mutation(tmp_path):
    from course_tracker.csv_import import import_students_csv

    path = tmp_path / "students.csv"
    path.write_text(
        "student_id,full_name,group_name,registered_at,is_active\n"
        "s001,Анна,P3120,not-a-date,true\n"
        "s002,Борис,P3120,2026-09-01,false\n",
        encoding="utf-8",
    )
    service = CourseService()
    result = import_students_csv(path, service)

    assert (result.accepted, result.rejected) == (1, 1)
    assert "s001" not in service.course
    assert service.course.get_student("s002").is_active is False


def test_submission_csv_import_validates_timestamp_before_mutation(tmp_path):
    from course_tracker.csv_import import import_submissions_csv

    service = make_service()
    path = tmp_path / "submissions.csv"
    path.write_text(
        "student_id,laboratory_id,score,submitted_at\n"
        "s001,lab_01,80,not-a-timestamp\n"
        "s001,lab_01,75,2026-09-01T10:00:00\n",
        encoding="utf-8",
    )
    result = import_submissions_csv(path, service)

    assert (result.accepted, result.rejected) == (1, 1)
    assert len(service.course.get_student("s001")) == 1
    assert service.course.get_submission("s001", "lab_01", 1).score == 75


def test_csv_import_rejects_duplicate_headers_and_extra_columns(tmp_path):
    from course_tracker.exceptions import PersistenceError
    from course_tracker.csv_import import import_students_csv

    duplicate = tmp_path / "duplicate.csv"
    duplicate.write_text(
        "student_id,full_name,full_name,group_name\ns001,Анна,Ещё, P3120\n",
        encoding="utf-8",
    )
    with pytest.raises(PersistenceError):
        import_students_csv(duplicate, CourseService())

    extra = tmp_path / "extra.csv"
    extra.write_text(
        "student_id,full_name,group_name\ns001,Анна,P3120,лишнее\n",
        encoding="utf-8",
    )
    result = import_students_csv(extra, CourseService())
    assert (result.accepted, result.rejected) == (0, 1)


def test_json_storage_round_trip_and_corrupt_file_error(tmp_path):
    from course_tracker.exceptions import PersistenceError
    from course_tracker.storage import JsonStorage

    service = make_service()
    service.submit("s001", "lab_01", 88, "Проверка сохранения")
    storage = JsonStorage(tmp_path / "course.json")
    storage.save(service.course)
    restored = storage.load()
    assert restored.get_submission("s001", "lab_01", 1).score == 88

    broken = tmp_path / "broken.json"
    broken.write_text('{"version": true, "students": [], "laboratories": []}', encoding="utf-8")
    with pytest.raises(PersistenceError):
        JsonStorage(broken).load()


def test_failed_atomic_export_does_not_replace_existing_file(tmp_path):
    from course_tracker.exceptions import PersistenceError
    from course_tracker.storage import export_json

    target = tmp_path / "report.json"
    target.write_text('{"previous": true}', encoding="utf-8")
    with pytest.raises(PersistenceError):
        export_json(target, {"not_json": float("nan")})

    assert target.read_text(encoding="utf-8") == '{"previous": true}'
    assert not list(tmp_path.glob("*.tmp"))



def test_failed_transaction_preserves_identity_of_existing_student():
    service = make_service()
    original_student = service.course.get_student("s001")

    with pytest.raises(DuplicateStudentError):
        service.add_student("s001", "Дубликат", "P3120")

    assert service.course.get_student("s001") is original_student


def test_failed_operation_does_not_add_an_undo_entry():
    service = CourseService()
    service.add_student("s001", "Анна", "P3120")

    with pytest.raises(DuplicateStudentError):
        service.add_student("s001", "Дубликат", "P3120")

    assert service.undo() is True
    assert "s001" not in service.course
    assert service.undo() is False


def test_student_report_can_include_history_but_group_summary_stays_compact():
    service = make_service()
    service.submit("s001", "lab_01", 80)

    detailed = service.student_report("s001")
    compact = service.student_report(
        "s001", include_submissions=False, include_missing=False
    )
    group = service.group_report()

    assert len(detailed["submissions"]) == 1
    assert "submissions" not in compact
    assert "missing_labs" not in compact
    assert all("submissions" not in row for row in group["students"])
    assert all("missing_labs" not in row for row in group["students"])




def test_group_report_builds_per_academic_group_breakdown():
    service = CourseService()
    service.add_student("s001", "Анна", "P3120")
    service.add_student("s002", "Борис", "P3121")
    service.add_laboratory("lab_100", "Работа из 100", 100, "2026-10-15")
    service.add_laboratory("lab_050", "Работа из 50", 50, "2026-10-15")
    service.submit("s001", "lab_100", 80)
    service.submit("s002", "lab_050", 45)
    service.change_submission_status("s001", "lab_100", 1, "accepted")
    service.change_submission_status("s002", "lab_050", 1, "accepted")

    report = service.group_report()
    assert report["groups"]["P3120"]["student_count"] == 1
    assert report["groups"]["P3120"]["average_attempt_percentage"] == pytest.approx(80)
    assert report["groups"]["P3121"]["average_attempt_percentage"] == pytest.approx(90)
    assert report["groups"]["P3120"]["ranked_student_count"] == 1
    assert report["groups"]["P3121"]["ranked_student_count"] == 1
    assert report["groups"]["P3121"]["average_accepted_percentage"] == pytest.approx(90)


def test_add_laboratory_rejects_empty_tag_between_commas():
    service = CourseService()
    with pytest.raises(ValidationError):
        service.add_laboratory(
            "lab_01", "Работа", 100, "2026-10-15", "python,,pytest"
        )


def test_csv_export_contains_normalized_result_columns(tmp_path):
    from course_tracker.cli import CourseCLI
    from course_tracker.storage import JsonStorage

    service = make_service()
    service.submit("s001", "lab_01", 80)
    cli = CourseCLI(service, JsonStorage(tmp_path / "course.json"))
    output_path = tmp_path / "students.csv"

    cli.execute(f'export csv "{output_path}"')
    content = output_path.read_text(encoding="utf-8")
    header = content.splitlines()[0]
    assert "best_percentage" in header
    assert "average_percentage" in header


def test_top_excludes_students_without_an_accepted_attempt():
    service = make_service()
    service.submit("s001", "lab_01", 100)
    service.submit("s002", "lab_01", 75)
    service.change_submission_status("s001", "lab_01", 1, "rejected", "Не принято")
    service.change_submission_status("s002", "lab_01", 1, "accepted")

    rows = service.top_students(5)
    assert [row["student_id"] for row in rows] == ["s002"]
    assert rows[0]["best_accepted_percentage"] == pytest.approx(75)


def test_rejected_perfect_score_does_not_beat_accepted_lower_score():
    service = make_service()
    service.submit("s001", "lab_01", 100)
    service.change_submission_status("s001", "lab_01", 1, "rejected", "Не зачтено")
    service.submit("s002", "lab_01", 70)
    service.change_submission_status("s002", "lab_01", 1, "accepted")

    assert [row["student_id"] for row in service.top_students(1)] == ["s002"]


def test_attempt_lookup_rejects_bool_and_float_numbers():
    service = make_service()
    service.submit("s001", "lab_01", 80)
    for invalid in (True, 1.0, "1", 0, -1):
        with pytest.raises(ValidationError):
            service.course.get_submission("s001", "lab_01", invalid)


def test_normalization_and_average_do_not_overflow_for_large_finite_scores():
    service = CourseService()
    service.add_student("s001", "Анна", "P3120")
    service.add_laboratory("lab_big", "Большая шкала", 1e308, "2026-10-15")
    service.submit("s001", "lab_big", 1e308)
    report = service.student_report("s001")

    assert report["best_percentage"] == pytest.approx(100.0)
    assert report["average_percentage"] == pytest.approx(100.0)
    assert report["average_score"] == pytest.approx(1e308)


def test_student_and_laboratory_profiles_cannot_be_mutated_directly():
    service = make_service()
    student = service.course.get_student("s001")
    lab = service.course.get_laboratory("lab_01")
    with pytest.raises(ValidationError):
        student.full_name = "Подмена"
    with pytest.raises(ValidationError):
        lab.title = "Подмена"
    assert student.full_name == "Анна Смирнова"
    assert lab.title == "Базовые типы"


def test_json_schema_requires_all_top_level_fields(tmp_path):
    from course_tracker.exceptions import PersistenceError
    from course_tracker.storage import JsonStorage

    path = tmp_path / "incomplete.json"
    path.write_text('{"version": 1}', encoding="utf-8")
    with pytest.raises(PersistenceError):
        JsonStorage(path).load()


def test_json_schema_requires_nested_fields_and_rejects_unknown_fields():
    from course_tracker.models import Course

    incomplete = {"version": 1, "students": [], "laboratories": [{
        "laboratory_id": "lab_01", "title": "Работа", "max_score": 100,
        "deadline": "2026-10-15", "tags": []
    }]}
    with pytest.raises(ValidationError):
        Course.from_dict(incomplete)

    unknown = {"version": 1, "students": [], "laboratories": [], "labs": []}
    with pytest.raises(ValidationError):
        Course.from_dict(unknown)


def test_json_load_rejects_submission_for_nonexistent_lab():
    from course_tracker.exceptions import NotFoundError
    from course_tracker.models import Course

    raw = {
        "version": 1,
        "laboratories": [{"laboratory_id": "lab_01", "title": "Работа",
                          "description": "", "max_score": 100,
                          "deadline": "2026-10-15", "tags": []}],
        "students": [{"student_id": "s001", "full_name": "Анна", "group_name": "P3120",
                      "registered_at": "2026-09-01", "is_active": True,
                      "submissions": [{"student_id": "s001", "laboratory_id": "NO_LAB",
                                       "attempt": 1, "score": 50,
                                       "submitted_at": "2026-09-02T10:00:00",
                                       "comment": "", "status": "submitted"}]}],
    }
    with pytest.raises(NotFoundError):
        Course.from_dict(raw)


def test_undo_stack_stores_compact_inverse_actions_not_course_snapshots():
    from sys import getsizeof

    service = CourseService()
    for index in range(250):
        service.add_student(f"s{index:04d}", f"Студент {index}", "P3120")

    assert len(service._undo_stack) == 250
    assert all(not isinstance(entry.action, dict) for entry in service._undo_stack)
    assert getsizeof(service._undo_stack) < 10_000
    for _ in range(250):
        assert service.undo() is True
    assert len(service.course) == 0


def test_undo_restores_status_without_overwriting_student_comment():
    service = make_service()
    original = service.submit("s001", "lab_01", 80, "Комментарий студента")
    rejected = service.change_submission_status(
        "s001", "lab_01", 1, "rejected", "Не пройдены тесты"
    )
    assert rejected.review_comment == "Не пройдены тесты"
    assert service.undo() is True
    restored = service.course.get_submission("s001", "lab_01", 1)
    assert restored is original
    assert restored.status == "submitted"
    assert restored.comment == "Комментарий студента"


def test_group_distribution_counts_each_student_once_not_each_retry():
    service = make_service()
    for score in (20, 40, 60, 80):
        service.submit("s001", "lab_01", score)
    service.change_submission_status("s001", "lab_01", 4, "accepted")
    service.submit("s002", "lab_01", 90)
    service.change_submission_status("s002", "lab_01", 1, "accepted")

    report = service.group_report()
    assert sum(report["distribution"].values()) == 2
    assert report["ranked_student_count"] == 2
    assert report["distribution"]["70–<90%"] == 1
    assert report["distribution"]["90–100%"] == 1


def test_laboratory_reports_scan_all_attempts_once():
    service = make_service()
    service.submit("s001", "lab_01", 80)
    service.submit("s001", "lab_02", 40)
    original = service.course.iter_submissions
    calls = {"count": 0}

    def counted():
        calls["count"] += 1
        yield from original()

    service.course.iter_submissions = counted
    reports = service.laboratory_reports()
    assert set(reports) == {"lab_01", "lab_02"}
    assert calls["count"] == 1


def test_laboratory_report_has_accepted_result_metrics():
    service = make_service()
    service.submit("s001", "lab_02", 45)
    service.change_submission_status("s001", "lab_02", 1, "accepted")
    report = service.laboratory_report("lab_02")
    assert report["best_accepted_score"] == pytest.approx(45)
    assert report["best_accepted_percentage"] == pytest.approx(90)


def test_memory_report_includes_undo_entries_and_tracking_scope():
    service = make_service()
    report = service.memory_report()
    assert report["undo_entries"] >= 4
    assert report["undo_stack_shallow_bytes"] > 0
    assert report["tracking_scope"].startswith(("частичный", "полный"))


def test_memory_profile_runs_in_isolated_process_and_returns_equal_checksums():
    service = make_service()
    result = service.compare_list_generator(1000)
    assert result["list_count"] == result["generator_count"] == 1000
    assert result["list_score_sum"] == pytest.approx(result["generator_score_sum"])
    assert tracemalloc_is_still_tracing()


def tracemalloc_is_still_tracing():
    import tracemalloc
    return tracemalloc.is_tracing()


def test_json_round_trip_preserves_review_comment():
    from course_tracker.models import Course

    service = make_service()
    service.submit("s001", "lab_01", 75, "Решение на Git")
    service.change_submission_status("s001", "lab_01", 1, "rejected", "Ошибка в тесте")
    restored = Course.from_dict(service.course.to_dict())
    attempt = restored.get_submission("s001", "lab_01", 1)
    assert attempt.comment == "Решение на Git"
    assert attempt.review_comment == "Ошибка в тесте"


def test_undo_history_is_bounded_to_latest_500_operations():
    service = CourseService()
    for index in range(520):
        service.add_student(f"s{index:04d}", f"Студент {index}", "P3120")
    assert len(service._undo_stack) == service.MAX_UNDO_HISTORY == 500
    for _ in range(500):
        assert service.undo() is True
    assert service.undo() is False
    assert len(service.course) == 20


def test_atomic_writer_preserves_existing_file_permissions(tmp_path):
    import os
    import stat
    from course_tracker.storage import export_json

    if os.name == "nt":
        pytest.skip("POSIX permission bits are not fully represented on Windows")
    target = tmp_path / "shared.json"
    target.write_text('{"old": true}', encoding="utf-8")
    os.chmod(target, 0o640)
    export_json(target, {"new": True})
    assert stat.S_IMODE(target.stat().st_mode) == 0o640


def test_memory_profile_does_not_reset_parent_tracemalloc_peak():
    import tracemalloc

    service = make_service()
    before_current, before_peak = tracemalloc.get_traced_memory()
    result = service.compare_list_generator(250)
    after_current, after_peak = tracemalloc.get_traced_memory()

    assert result["list_count"] == result["generator_count"] == 250
    assert after_peak >= before_peak
    assert after_current >= 0


def test_json_rejects_missing_student_and_submission_fields():
    from course_tracker.models import Course

    raw = {
        "version": 1,
        "laboratories": [{"laboratory_id": "lab_01", "title": "Работа",
                          "description": "", "max_score": 100,
                          "deadline": "2026-10-15", "tags": []}],
        "students": [{"student_id": "s001", "full_name": "Анна", "group_name": "P3120",
                      "registered_at": "2026-09-01", "is_active": True}],
    }
    with pytest.raises(ValidationError):
        Course.from_dict(raw)


def test_main_returns_nonzero_and_preserves_incomplete_state_file(tmp_path, monkeypatch, capsys):
    from course_tracker.cli import main

    monkeypatch.chdir(tmp_path)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    state_file = data_dir / "course_tracker.json"
    original = '{"version": 1}'
    state_file.write_text(original, encoding="utf-8")

    exit_code = main()
    output = capsys.readouterr().out
    assert exit_code == 2
    assert "не удалось загрузить" in output.casefold()
    assert state_file.read_text(encoding="utf-8") == original


def test_logging_keeps_traceback_in_file_not_user_console(tmp_path, capsys):
    from course_tracker.logging_config import configure_logging

    log_path = tmp_path / "logs" / "application.log"
    configure_logging(str(log_path))
    service = CourseService()
    service.add_student("s001", "Анна", "P3120")
    with pytest.raises(DuplicateStudentError):
        service.add_student("s001", "Дубликат", "P3120")

    captured = capsys.readouterr()
    assert "Traceback" not in captured.out
    assert "Traceback" not in captured.err
    assert "Ошибка операции add_student" in log_path.read_text(encoding="utf-8")


def test_csv_import_preserves_student_comment_and_review_comment_separately(tmp_path):
    from course_tracker.csv_import import import_submissions_csv

    service = make_service()
    path = tmp_path / "attempts.csv"
    path.write_text(
        "student_id,laboratory_id,score,comment,status,review_comment\n"
        "s001,lab_01,80,Моя ссылка,rejected,Провалены тесты\n",
        encoding="utf-8",
    )
    summary = import_submissions_csv(path, service)
    item = service.course.get_submission("s001", "lab_01", 1)
    assert summary.accepted == 1
    assert item.comment == "Моя ссылка"
    assert item.review_comment == "Провалены тесты"


def test_top_report_does_not_rank_a_student_with_only_rejected_attempts():
    service = make_service()
    service.submit("s001", "lab_01", 100)
    service.change_submission_status("s001", "lab_01", 1, "rejected", "Не принято")
    report = service.student_report("s001")
    assert report["best_percentage"] == 100
    assert report["best_accepted_percentage"] is None
    assert service.top_students() == []


def test_cli_command_handlers_end_to_end_without_interactive_input(tmp_path, monkeypatch, capsys):
    from course_tracker.cli import CourseCLI
    from course_tracker.storage import JsonStorage

    service = CourseService()
    storage = JsonStorage(tmp_path / "state.json")
    cli = CourseCLI(service, storage)

    students_csv = tmp_path / "students.csv"
    students_csv.write_text(
        "student_id,full_name,group_name,registered_at,is_active\n"
        "s102,Иван Петров,P3121,2026-09-01,true\n",
        encoding="utf-8",
    )
    submissions_csv = tmp_path / "submissions.csv"
    submissions_csv.write_text(
        "student_id,laboratory_id,score,comment,status,review_comment\n"
        "s102,lab_01,45,Ссылка,accepted,\n",
        encoding="utf-8",
    )
    json_export = tmp_path / "report.json"
    csv_export = tmp_path / "report.csv"

    commands = [
        "help",
        'student add s001 "Анна Иванова" P3120',
        "student list name",
        "student show s001",
        "student search иван",
        "student deactivate s001",
        "student activate s001",
        'lab add lab_01 "Типы данных" 100 2026-10-15 python,types "Основы Python"',
        "lab list title",
        "lab show lab_01",
        "lab search python",
        'submit s001 lab_01 90 "Решение в репозитории"',
        "history s001",
        'submission reject s001 lab_01 1 "Не пройдены тесты"',
        "history s001",
        "submission accept s001 lab_01 1",
        "report student s001",
        "report group",
        "report lab lab_01",
        "report missing",
        "top 1",
        f'import students "{students_csv}"',
        f'import submissions "{submissions_csv}"',
        f'export json "{json_export}"',
        f'export csv "{csv_export}"',
        "snapshot create",
        'student add s103 "Мария" P3120',
        "snapshot restore",
        "undo",
        "memory",
        "unknown-command",
        'student add "unterminated',
    ]
    for command in commands:
        cli.execute(command)

    # Не запускаем 100 000 отчётов в тесте CLI: проверяем маршрутизацию memory profile.
    monkeypatch.setattr(service, "compare_list_generator", lambda: {
        "size": 1, "list_count": 1, "generator_count": 1,
        "list_score_sum": 100.0, "generator_score_sum": 100.0,
        "list_peak_bytes": 100, "generator_peak_bytes": 10,
    })
    cli.execute("memory profile")
    cli.execute("save")
    cli.execute("exit")

    output = capsys.readouterr().out
    assert "Неизвестная команда" in output
    assert "Ошибка:" in output
    assert "замечание: Не пройдены тесты" in output
    assert "Лучший принятый результат" in output
    assert json_export.exists()
    assert csv_export.exists()
    assert storage.path.exists()
    assert cli.running is False



def test_group_distribution_bucket_boundaries_are_contiguous():
    service = CourseService()
    service.add_laboratory("lab_01", "Работа", 100, "2026-10-15")
    for index, score in enumerate((49.99, 50.0, 69.99, 70.0, 89.99, 90.0, 100.0)):
        student_id = f"s{index:03d}"
        service.add_student(student_id, f"Студент {index}", "G1")
        service.submit(student_id, "lab_01", score)
        service.change_submission_status(student_id, "lab_01", 1, "accepted")

    report = service.group_report()
    assert report["distribution"] == {
        "<50%": 1,
        "50–<70%": 2,
        "70–<90%": 2,
        "90–100%": 2,
    }


def test_snapshot_restore_clears_obsolete_inverse_history_and_keeps_one_restore_undo():
    service = make_service()
    service.snapshot_create()
    service.add_student("s003", "Мария", "P3120")
    service.add_laboratory("lab_03", "Дополнительная", 25, "2026-10-30")
    assert len(service._undo_stack) >= 6

    service.snapshot_restore()
    assert len(service._undo_stack) == 1
    assert "s003" not in service.course
    assert "lab_03" not in service.course

    assert service.undo() is True
    assert "s003" in service.course
    assert service.course.get_laboratory("lab_03").title == "Дополнительная"
    assert service.undo() is False


def test_memory_scope_is_not_claimed_complete_for_preexisting_external_course():
    import tracemalloc
    from course_tracker.models import Course

    if not tracemalloc.is_tracing():
        tracemalloc.start()
    course = Course()
    service = CourseService(course)
    assert service.memory_report()["tracking_scope"].startswith("частичный")


def test_memory_scope_is_complete_when_service_creates_course_after_starting_trace():
    service = CourseService()
    assert service.memory_report()["tracking_scope"].startswith("полный")



def test_json_rejects_numeric_strings_for_score_and_lab_maximum():
    import copy
    from course_tracker.models import Course

    service = make_service()
    service.submit("s001", "lab_01", 50)
    valid = service.course.to_dict()

    raw_lab = copy.deepcopy(valid)
    raw_lab["laboratories"][0]["max_score"] = "100"
    with pytest.raises(ValidationError):
        Course.from_dict(raw_lab)

    raw_score = copy.deepcopy(valid)
    raw_score["students"][0]["submissions"][0]["score"] = "50"
    with pytest.raises(ValidationError):
        Course.from_dict(raw_score)


def test_module_entrypoint_propagates_main_exit_code(monkeypatch):
    import runpy
    import sys
    import course_tracker.cli as cli_module

    monkeypatch.setattr(cli_module, "main", lambda: 7)
    with pytest.raises(SystemExit) as result:
        runpy.run_module("course_tracker", run_name="__main__")
    assert result.value.code == 7



def test_atomic_writer_new_file_permissions_respect_umask(tmp_path):
    import os
    import stat
    from course_tracker.storage import export_json

    if os.name == "nt":
        pytest.skip("POSIX umask semantics are tested on POSIX")
    path = tmp_path / "new.json"
    previous_umask = os.umask(0o027)
    try:
        export_json(path, {"ok": True})
    finally:
        os.umask(previous_umask)
    assert stat.S_IMODE(path.stat().st_mode) == 0o640



def test_student_csv_import_accepts_utf8_bom(tmp_path):
    from course_tracker.csv_import import import_students_csv

    path = tmp_path / "students_bom.csv"
    path.write_text(
        "\ufeffstudent_id,full_name,group_name\n"
        "s001,Анна,G1\n",
        encoding="utf-8",
    )
    service = CourseService()
    summary = import_students_csv(path, service)
    assert summary.accepted == 1
    assert service.course.get_student("s001").full_name == "Анна"



def test_memory_complete_flag_cannot_override_trace_started_after_external_course():
    import tracemalloc
    from course_tracker.models import Course

    was_tracing = tracemalloc.is_tracing()
    tracemalloc.stop()
    try:
        course = Course()
        service = CourseService(course, memory_tracking_complete=True)
        assert service.memory_report()["tracking_scope"].startswith("частичный")
    finally:
        if was_tracing and not tracemalloc.is_tracing():
            tracemalloc.start()



def test_transaction_rolls_back_even_when_interrupted():
    from course_tracker.models import Student

    service = CourseService()
    student = Student("s_interrupt", "Временный", "G1")
    with pytest.raises(KeyboardInterrupt):
        with service.transaction(
            "interrupted_add", lambda: service.course._remove_student_if_same(student)
        ):
            service.course.add_student(student)
            raise KeyboardInterrupt

    assert "s_interrupt" not in service.course
    assert service.undo() is False


def test_atomic_writer_cleans_up_temporary_file_on_interrupt(tmp_path):
    from course_tracker.storage import atomic_text_writer

    target = tmp_path / "report.txt"
    target.write_text("original", encoding="utf-8")
    with pytest.raises(KeyboardInterrupt):
        with atomic_text_writer(target) as stream:
            stream.write("partial replacement")
            raise KeyboardInterrupt

    assert target.read_text(encoding="utf-8") == "original"
    assert list(tmp_path.glob(".report.txt.*.tmp")) == []



def test_undoing_latest_attempt_restores_next_attempt_number():
    service = make_service()
    first = service.submit("s001", "lab_01", 60)
    second = service.submit("s001", "lab_01", 70)

    assert (first.attempt, second.attempt) == (1, 2)
    assert service.undo() is True
    replacement = service.submit("s001", "lab_01", 80)
    assert replacement.attempt == 2


def test_student_submissions_property_is_an_immutable_snapshot():
    service = make_service()
    student = service.course.get_student("s001")
    old_snapshot = student.submissions

    service.submit("s001", "lab_01", 60)

    assert old_snapshot == ()
    assert len(student.submissions) == 1
    assert isinstance(student.submissions, tuple)



def test_snapshot_restore_rebuilds_attempt_number_indexes():
    service = make_service()
    service.submit("s001", "lab_01", 60)
    service.snapshot_create()
    service.submit("s001", "lab_01", 70)

    service.snapshot_restore()
    next_submission = service.submit("s001", "lab_01", 80)

    assert next_submission.attempt == 2
