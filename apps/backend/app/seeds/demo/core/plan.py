"""The static shape of the demo school: classes, sections, subjects, teaching load.

Everything here is plain data so the seeders (and the docs generator) agree on it.
"""

from __future__ import annotations

from app.modules.core_academics.models import SubjectType

CLASSES = [f"Class {n}" for n in range(1, 11)]
# Classes with two sections; the rest only have "A".
TWO_SECTIONS = {"Class 1", "Class 2", "Class 5", "Class 9", "Class 10"}


def sections_of(class_name: str) -> list[str]:
    return ["A", "B"] if class_name in TWO_SECTIONS else ["A"]


CLASS_SECTIONS: list[tuple[str, str]] = [(c, s) for c in CLASSES for s in sections_of(c)]

# name -> (code, type)
SUBJECTS: dict[str, tuple[str, SubjectType]] = {
    "English": ("ENG", SubjectType.THEORY),
    "Mathematics": ("MATH", SubjectType.THEORY),
    "Science": ("SCI", SubjectType.THEORY),
    "Social Studies": ("SST", SubjectType.THEORY),
    "Hindi": ("HIN", SubjectType.THEORY),
    "Computer Science": ("CS", SubjectType.PRACTICAL),
    "Physics": ("PHY", SubjectType.THEORY),
    "Chemistry": ("CHEM", SubjectType.THEORY),
    "Biology": ("BIO", SubjectType.THEORY),
    "Art": ("ART", SubjectType.PRACTICAL),
    "Physical Education": ("PE", SubjectType.PRACTICAL),
}

# Weekly periods per subject (5 days x 7 periods = 35 slots).
_PRIMARY = {
    "English": 7,
    "Hindi": 6,
    "Mathematics": 7,
    "Science": 6,
    "Art": 4,
    "Physical Education": 4,
}
_MIDDLE = {
    "English": 6,
    "Hindi": 5,
    "Mathematics": 6,
    "Science": 6,
    "Social Studies": 5,
    "Computer Science": 3,
    "Art": 2,
    "Physical Education": 2,
}
_SECONDARY = {
    "English": 5,
    "Hindi": 4,
    "Mathematics": 6,
    "Physics": 4,
    "Chemistry": 4,
    "Biology": 4,
    "Social Studies": 4,
    "Computer Science": 2,
    "Physical Education": 2,
}


def class_number(class_name: str) -> int:
    return int(class_name.split()[-1])


def weekly_periods(class_name: str) -> dict[str, int]:
    n = class_number(class_name)
    if n <= 4:
        return dict(_PRIMARY)
    if n <= 8:
        return dict(_MIDDLE)
    return dict(_SECONDARY)


def class_subjects(class_name: str) -> list[str]:
    return list(weekly_periods(class_name))


# Timetables are generated for these class-sections (teachers never double-booked).
TIMETABLED: list[tuple[str, str]] = [
    ("Class 1", "A"),
    ("Class 5", "A"),
    ("Class 5", "B"),
    ("Class 9", "A"),
    ("Class 9", "B"),
    ("Class 10", "A"),
]

# (start, end) of the 7 daily periods.
PERIODS: list[tuple[str, str]] = [
    ("08:00", "08:45"),
    ("08:45", "09:30"),
    ("09:30", "10:15"),
    ("10:30", "11:15"),
    ("11:15", "12:00"),
    ("12:40", "13:25"),
    ("13:25", "14:10"),
]
DAYS = range(5)  # Monday .. Friday


def _cs(classes: list[int], sections: str = "AB") -> list[tuple[str, str]]:
    out = []
    for n in classes:
        name = f"Class {n}"
        out.extend((name, s) for s in sections_of(name) if s in sections)
    return out


# Teaching assignments: staff key -> [(subject, [class-sections])].
TEACHING: dict[str, list[tuple[str, list[tuple[str, str]]]]] = {
    "demo.teacher": [
        ("English", _cs([5, 6, 7])),
        ("Social Studies", [("Class 5", "A")]),
        ("Art", _cs([5])),
    ],
    "demo.teacher2": [("Mathematics", _cs([5, 6, 7, 8]))],
    "demo.newhire": [("Art", _cs([6, 7, 8]))],
    "t.ritu": [("English", _cs([1, 2, 3, 4])), ("Art", _cs([1, 2, 3, 4]))],
    "t.deepak": [("Mathematics", _cs([1, 2, 3, 4]))],
    "t.farhan": [("Science", _cs([1, 2, 3, 4, 5, 6, 7, 8]))],
    "t.lakshmi": [("Hindi", _cs([1, 2, 3, 4, 5]))],
    "t.gopal": [("Hindi", _cs([6, 7, 8, 9, 10]))],
    "t.thomas": [("English", _cs([8, 9, 10]))],
    "demo.nisha": [("Mathematics", _cs([9, 10]))],
    "t.rahul": [("Physics", _cs([9, 10]))],
    "t.swati": [("Chemistry", _cs([9, 10]))],
    "t.imran": [("Biology", _cs([9, 10]))],
    "t.pooja": [("Social Studies", [("Class 5", "B"), *_cs([6, 7, 8, 9, 10])])],
    "t.kiran": [("Computer Science", _cs([5, 6, 7, 8, 9, 10]))],
    "t.harpreet": [("Physical Education", _cs(list(range(1, 11))))],
}

# Class teachers: class-section -> staff key (the rest get one of the subject teachers).
CLASS_TEACHERS: dict[tuple[str, str], str] = {
    ("Class 1", "A"): "t.ritu",
    ("Class 1", "B"): "t.lakshmi",
    ("Class 2", "A"): "t.deepak",
    ("Class 2", "B"): "t.farhan",
    ("Class 5", "A"): "demo.teacher",
    ("Class 5", "B"): "t.pooja",
    ("Class 6", "A"): "demo.teacher2",
    ("Class 7", "A"): "t.kiran",
    ("Class 8", "A"): "t.gopal",
    ("Class 9", "A"): "demo.nisha",
    ("Class 9", "B"): "t.rahul",
    ("Class 10", "A"): "t.thomas",
    ("Class 10", "B"): "t.swati",
    ("Class 3", "A"): "t.harpreet",
    ("Class 4", "A"): "t.imran",
}


def teacher_for(class_name: str, section: str, subject: str) -> str | None:
    for key, items in TEACHING.items():
        for subj, sections in items:
            if subj == subject and (class_name, section) in sections:
                return key
    return None
