import pytest

from course_tracker.exceptions import ValidationError
from course_tracker.models import Laboratory, Student, Submission


def test_student_is_created():
    student = Student("s001", "Анна Смирнова", "P3120")

    assert student.student_id == "s001"
    assert student.full_name == "Анна Смирнова"
    assert student.group_name == "P3120"
    assert student.is_active is True


@pytest.mark.parametrize(
    "student_id, full_name",
    [("", "Анна Смирнова"), ("s 001", "Анна Смирнова"), ("s001", "  ")],
)
def test_student_rejects_invalid_identifier_or_name(student_id, full_name):
    with pytest.raises(ValidationError):
        Student(student_id, full_name, "P3120")


def test_laboratory_is_created_and_normalizes_tags():
    laboratory = Laboratory(
        "lab_01", "Базовые типы", "Типы Python", 100,
        "2026-10-15", {"Python", " types ", "python"},
    )

    assert laboratory.max_score == 100
    assert laboratory.tags == frozenset({"python", "types"})


def test_laboratory_rejects_non_positive_max_score():
    with pytest.raises(ValidationError):
        Laboratory("lab_01", "Базовые типы", "", 0, "2026-10-15")


def test_submission_rejects_invalid_attempt_and_negative_score():
    with pytest.raises(ValidationError):
        Submission("s001", "lab_01", 0, 10)
    with pytest.raises(ValidationError):
        Submission("s001", "lab_01", 1, -0.1)


def test_student_submission_collection_is_read_only():
    student = Student("s001", "Анна Смирнова", "P3120")

    assert student.submissions == ()
    assert len(student) == 0
    assert list(student) == []


def test_student_rejects_string_boolean_instead_of_coercing_it():
    with pytest.raises(ValidationError):
        Student("s001", "Анна", "P3120", is_active="false")


def test_submission_is_immutable_after_creation():
    from dataclasses import FrozenInstanceError

    from course_tracker.models import Submission

    submission = Submission("s001", "lab_01", 1, 80)
    with pytest.raises(FrozenInstanceError):
        submission.status = "accepted"


def test_submission_rejects_wrong_comment_and_status_types():
    with pytest.raises(ValidationError):
        Submission("s001", "lab_01", 1, 80, comment=42)
    with pytest.raises(ValidationError):
        Submission("s001", "lab_01", 1, 80, status=[])


def test_models_reject_boolean_score_and_invalid_description_type():
    with pytest.raises(ValidationError):
        Laboratory("lab_01", "Работа", "", True, "2026-10-15")
    with pytest.raises(ValidationError):
        Laboratory("lab_01", "Работа", None, 100, "2026-10-15")


def test_student_has_no_public_api_to_append_unvalidated_submissions():
    student = Student("s001", "Анна", "P3120")

    assert not hasattr(student, "add_submission")
    assert student.submissions == ()
    with pytest.raises(ValidationError):
        student._submissions = ()


def test_submission_attempt_must_be_an_exact_integer():
    for invalid in (True, 1.0, "1", 0, -1):
        with pytest.raises(ValidationError):
            Submission("s001", "lab_01", invalid, 50)


def test_course_from_dict_rejects_duplicate_attempt_numbers():
    from course_tracker.models import Course

    raw = {
        "version": 1,
        "laboratories": [{
            "laboratory_id": "lab_01", "title": "Работа", "description": "",
            "max_score": 100, "deadline": "2026-10-15", "tags": []
        }],
        "students": [{
            "student_id": "s001", "full_name": "Анна", "group_name": "P3120",
            "registered_at": "2026-09-01", "is_active": True,
            "submissions": [
                {"student_id": "s001", "laboratory_id": "lab_01", "attempt": 1,
                 "score": 50, "submitted_at": "2026-09-02T10:00:00"},
                {"student_id": "s001", "laboratory_id": "lab_01", "attempt": 1,
                 "score": 60, "submitted_at": "2026-09-03T10:00:00"},
            ],
        }],
    }
    with pytest.raises(ValidationError):
        Course.from_dict(raw)


def test_student_activity_flag_remains_strict_after_initialization():
    student = Student("s001", "Анна", "P3120")
    with pytest.raises(ValidationError):
        student.is_active = "false"
    assert student.is_active is True


def test_course_rejects_non_list_tags_in_json():
    from course_tracker.models import Course

    raw = {
        "version": 1,
        "laboratories": [{
            "laboratory_id": "lab_01", "title": "Работа", "description": "",
            "max_score": 100, "deadline": "2026-10-15", "tags": "python"
        }],
        "students": [],
    }
    with pytest.raises(ValidationError):
        Course.from_dict(raw)


def test_registry_identifiers_cannot_be_changed_after_creation():
    student = Student("s001", "Анна", "P3120")
    laboratory = Laboratory("lab_01", "Работа", "", 100, "2026-10-15")
    with pytest.raises(ValidationError):
        student.student_id = "s002"
    with pytest.raises(ValidationError):
        laboratory.laboratory_id = "lab_02"


def test_laboratory_invariants_are_kept_when_fields_are_reassigned():
    laboratory = Laboratory("lab_01", "Работа", "Описание", 100, "2026-10-15")
    with pytest.raises(ValidationError):
        laboratory.max_score = float("inf")
    with pytest.raises(ValidationError):
        laboratory.title = "   "
    assert laboratory.max_score == 100
    assert laboratory.title == "Работа"


def test_submission_rejects_identifiers_with_spaces():
    with pytest.raises(ValidationError):
        Submission("s 001", "lab_01", 1, 50)
    with pytest.raises(ValidationError):
        Submission("s001", "lab 01", 1, 50)


def test_laboratory_max_score_cannot_change_after_creation():
    laboratory = Laboratory("lab_01", "Работа", "", 100, "2026-10-15")

    with pytest.raises(ValidationError):
        laboratory.max_score = 50

    assert laboratory.max_score == 100


def test_student_profile_is_read_only_outside_service_layer():
    student = Student("s001", "Анна", "P3120")
    with pytest.raises(ValidationError):
        student.full_name = "Новое имя"
    with pytest.raises(ValidationError):
        student.group_name = "P9999"
    with pytest.raises(ValidationError):
        student.is_active = False
    assert student.full_name == "Анна"
    assert student.group_name == "P3120"
    assert student.is_active is True


def test_laboratory_fields_are_read_only_outside_restore_path():
    lab = Laboratory("lab_01", "Работа", "Описание", 100, "2026-10-15")
    for name, value in (("title", "Другое"), ("description", "Другое"),
                        ("deadline", "2026-11-01"), ("tags", frozenset({"new"}))):
        with pytest.raises(ValidationError):
            setattr(lab, name, value)
    assert lab.title == "Работа"
    assert lab.description == "Описание"
    assert lab.deadline.isoformat() == "2026-10-15"


def test_submission_has_separate_student_comment_and_review_comment():
    submission = Submission(
        "s001", "lab_01", 1, 80, comment="Ссылка на решение",
        status="rejected", review_comment="Не пройдены тесты",
    )
    assert submission.comment == "Ссылка на решение"
    assert submission.review_comment == "Не пройдены тесты"


def test_course_does_not_accept_student_with_prebuilt_attempt_history():
    from course_tracker.models import Course, Submission

    course = Course()
    course.add_laboratory(Laboratory("lab_01", "Работа", "", 100, "2026-10-15"))
    student = Student("s001", "Анна", "P3120")
    student._append_submission(Submission("s001", "lab_01", 1, 50))
    with pytest.raises(ValidationError):
        course.add_student(student)



def test_course_iteration_returns_independent_iterators_without_materializing_registry():
    from course_tracker.models import Course

    course = Course()
    course.add_student(Student("s001", "Анна", "G1"))
    course.add_student(Student("s002", "Борис", "G1"))

    first = iter(course)
    second = iter(course)
    assert next(first).student_id == "s001"
    assert next(second).student_id == "s001"
    assert [student.student_id for student in first] == ["s002"]
    assert [student.student_id for student in second] == ["s002"]
