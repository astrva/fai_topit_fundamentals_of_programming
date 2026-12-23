"""CourseTracker — консольное приложение для учета учебных работ."""

from .models import Course, Laboratory, Student, Submission
from .services import CourseService

__all__ = ["Course", "Laboratory", "Student", "Submission", "CourseService"]
__version__ = "1.0.0"
