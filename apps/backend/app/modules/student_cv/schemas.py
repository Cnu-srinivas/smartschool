"""Request/response models for the student CV."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

from app.core.schemas import InputModel


class CvSection(StrEnum):
    OBJECTIVE = "objective"
    EDUCATION = "education"
    EXPERIENCE = "experience"
    SKILLS = "skills"
    ACHIEVEMENTS = "achievements"
    LANGUAGES = "languages"
    HOBBIES = "hobbies"
    REFERENCES = "references"


Req50 = Annotated[str, Field(min_length=1, max_length=50)]
Req100 = Annotated[str, Field(min_length=1, max_length=100)]
Req150 = Annotated[str, Field(min_length=1, max_length=150)]
Req200 = Annotated[str, Field(min_length=1, max_length=200)]
Opt20 = Annotated[str | None, Field(max_length=20)]
Opt50 = Annotated[str | None, Field(max_length=50)]
Opt100 = Annotated[str | None, Field(max_length=100)]
Opt150 = Annotated[str | None, Field(max_length=150)]
Opt200 = Annotated[str | None, Field(max_length=200)]
Opt500 = Annotated[str | None, Field(max_length=500)]
Opt1000 = Annotated[str | None, Field(max_length=1000)]
Opt2000 = Annotated[str | None, Field(max_length=2000)]


class CvSettings(BaseModel):
    """``school_settings.extra["student_cv"]``."""

    sections: list[CvSection] = Field(default_factory=lambda: list(CvSection))
    show_photo: bool = True
    show_contact: bool = True
    show_guardian: bool = False
    # Students may fill in their own CV in the portal.
    portal_edit: bool = False
    # Students and parents may download the CV PDF from the portal.
    portal_download: bool = False


class CvSettingsUpdate(InputModel):
    sections: Annotated[list[CvSection] | None, Field(max_length=len(CvSection))] = None
    show_photo: bool | None = None
    show_contact: bool | None = None
    show_guardian: bool | None = None
    portal_edit: bool | None = None
    portal_download: bool | None = None


class CvEducation(InputModel):
    course: Req150
    institution: Opt200 = None
    year: Opt20 = None
    detail: Opt1000 = None


class CvExperience(InputModel):
    organisation: Req200
    role: Opt150 = None
    period: Opt50 = None
    location: Opt150 = None
    detail: Opt1000 = None


class CvSkill(InputModel):
    name: Req100
    detail: Opt500 = None


class CvAchievement(InputModel):
    title: Req200
    year: Opt20 = None
    detail: Opt1000 = None


class CvLanguage(InputModel):
    language: Req50
    proficiency: Opt50 = None


class CvReference(InputModel):
    name: Req150
    relation: Opt100 = None
    profession: Opt150 = None
    contact: Opt150 = None


MAX_ITEMS = 20


class CvData(InputModel):
    """The whole CV (PUT replaces it)."""

    objective: Opt2000 = None
    education: Annotated[list[CvEducation], Field(max_length=MAX_ITEMS)] = []
    experience: Annotated[list[CvExperience], Field(max_length=MAX_ITEMS)] = []
    skills: Annotated[list[CvSkill], Field(max_length=MAX_ITEMS)] = []
    achievements: Annotated[list[CvAchievement], Field(max_length=MAX_ITEMS)] = []
    languages: Annotated[list[CvLanguage], Field(max_length=MAX_ITEMS)] = []
    hobbies: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=100)]], Field(max_length=MAX_ITEMS)
    ] = []
    references: Annotated[list[CvReference], Field(max_length=MAX_ITEMS)] = []


class CvStudentBrief(BaseModel):
    id: int
    admission_no: str
    full_name: str
    class_section_label: str | None
    roll_no: str | None
    photo_url: str | None


class CvRead(CvData):
    student: CvStudentBrief
    exists: bool
    updated_at: datetime | None


class CvStudentListItem(BaseModel):
    student_id: int
    admission_no: str
    full_name: str
    class_section_id: int
    class_section_label: str
    roll_no: str | None
    has_cv: bool
    cv_updated_at: datetime | None


class CvBulkDownload(InputModel):
    student_ids: Annotated[list[Annotated[int, Field(ge=1)]], Field(min_length=1, max_length=100)]


class PortalCvRead(BaseModel):
    cv: CvRead
    sections: list[CvSection]
    can_edit: bool
    can_download: bool
