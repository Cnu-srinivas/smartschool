/**
 * MSW handlers for the lesson plan module (apps/backend/app/modules/lesson_plan): lessons,
 * topics, syllabus status, plan entries, copy preview and the portal views.
 */
import { http } from "msw";

import type {
  Lesson,
  LessonPlanEntry,
  SyllabusStatus,
  Topic,
} from "@/features/lesson-plan/schemas";

import { portalRoute } from "./homework-handlers";
import {
  API,
  apiError,
  body,
  classSection,
  currentYear,
  idParam,
  isoNow,
  json,
  must,
  newId,
  noContent,
  notFound,
  paginate,
  referenceData,
  route,
  scoped,
  today,
} from "./module-kit";

const state = scoped(() => {
  const ref = referenceData();
  const cs = must(ref.classSections[0]);
  const subject = must(ref.subjects[0]);
  const lesson: Lesson = {
    id: 8001,
    academic_year_id: currentYear().id,
    class_section: { id: cs.id, label: cs.label },
    subject: { id: subject.id, name: subject.name, code: subject.code },
    subject_group_id: null,
    name: "Algebra",
    sort_order: 1,
    topics_total: 2,
    topics_completed: 1,
    created_at: isoNow(),
    updated_at: isoNow(),
  };
  const topic = (id: number, name: string, completed: string | null): Topic => ({
    id,
    lesson_id: lesson.id,
    lesson_name: lesson.name,
    class_section: lesson.class_section,
    subject: lesson.subject,
    name,
    sort_order: id,
    is_completed: completed !== null,
    completed_on: completed,
    created_at: isoNow(),
    updated_at: isoNow(),
  });
  const topics = [topic(8101, "Linear equations", today()), topic(8102, "Quadratics", null)];
  const entries: LessonPlanEntry[] = [];
  return { lessons: [lesson], topics, entries };
});

function syllabus(csId: number): SyllabusStatus {
  const s = state();
  const lessons = s.lessons.filter((l) => l.class_section.id === csId);
  const bySubject = new Map<number, Lesson[]>();
  for (const l of lessons) bySubject.set(l.subject.id, [...(bySubject.get(l.subject.id) ?? []), l]);
  const pct = (done: number, total: number) => (total ? ((done * 100) / total).toFixed(2) : "0.00");
  return {
    academic_year_id: currentYear().id,
    class_section: { id: csId, label: classSection(csId)?.label ?? "" },
    subjects: [...bySubject.values()].map((group) => {
      const mapped = group.map((l) => {
        const topics = s.topics.filter((t) => t.lesson_id === l.id);
        const done = topics.filter((t) => t.is_completed).length;
        return {
          id: l.id,
          name: l.name,
          topics_total: topics.length,
          topics_completed: done,
          percentage: pct(done, topics.length),
          topics: topics.map((t) => ({
            id: t.id,
            name: t.name,
            is_completed: t.is_completed,
            completed_on: t.completed_on,
          })),
        };
      });
      const total = mapped.reduce((n, l) => n + l.topics_total, 0);
      const done = mapped.reduce((n, l) => n + l.topics_completed, 0);
      return {
        subject: must(group[0]).subject,
        lessons_total: mapped.length,
        topics_total: total,
        topics_completed: done,
        percentage: pct(done, total),
        lessons: mapped,
      };
    }),
  };
}

const subjects = () =>
  referenceData().subjects.map((s) => ({ id: s.id, name: s.name, code: s.code }));

export const lessonPlanHandlers = [
  http.get(
    `${API}/lesson-plan/subject-options`,
    route(null, () => json(subjects())),
  ),
  http.get(
    `${API}/lesson-plan/staff-options`,
    route(null, ({ url }) => paginate(referenceData().staff, url, { searchFields: ["full_name"] })),
  ),
  http.get(
    `${API}/lesson-plan/periods`,
    route(null, () => json([])),
  ),
  http.get(
    `${API}/lesson-plan/lessons`,
    route("lesson:view", ({ url }) =>
      paginate(state().lessons, url, {
        searchFields: ["name"],
        filter: (row, p) =>
          (!p.get("class_section_id") ||
            row.class_section.id === Number(p.get("class_section_id"))) &&
          (!p.get("subject_id") || row.subject.id === Number(p.get("subject_id"))),
      }),
    ),
  ),
  http.post(
    `${API}/lesson-plan/lessons`,
    route("lesson:add", async ({ request }) => {
      const input = await body<{ class_section_id: number; subject_id: number; names: string[] }>(
        request,
      );
      const s = state();
      const taken = input.names.filter((n) =>
        s.lessons.some(
          (l) =>
            l.class_section.id === input.class_section_id &&
            l.subject.id === input.subject_id &&
            l.name.toLowerCase() === n.toLowerCase(),
        ),
      );
      if (taken.length)
        return apiError(409, "name_taken", "A lesson with this name already exists");
      const subject = referenceData().subjects.find((x) => x.id === input.subject_id);
      const created = input.names.map((name, i) => ({
        id: newId(),
        academic_year_id: currentYear().id,
        class_section: {
          id: input.class_section_id,
          label: classSection(input.class_section_id)?.label ?? "",
        },
        subject: { id: input.subject_id, name: subject?.name ?? "", code: subject?.code ?? null },
        subject_group_id: null,
        name,
        sort_order: s.lessons.length + i + 1,
        topics_total: 0,
        topics_completed: 0,
        created_at: isoNow(),
        updated_at: isoNow(),
      }));
      s.lessons.push(...created);
      return json(created, 201);
    }),
  ),
  http.delete(
    `${API}/lesson-plan/lessons/:id`,
    route("lesson:delete", ({ params }) => {
      const s = state();
      const id = idParam(params);
      if (s.topics.some((t) => t.lesson_id === id))
        return apiError(409, "in_use", "Delete the lesson's topics first");
      s.lessons = s.lessons.filter((l) => l.id !== id);
      return noContent();
    }),
  ),
  http.get(
    `${API}/lesson-plan/topics`,
    route("topic:view", ({ url }) =>
      paginate(state().topics, url, {
        searchFields: ["name"],
        filter: (row, p) => !p.get("lesson_id") || row.lesson_id === Number(p.get("lesson_id")),
      }),
    ),
  ),
  http.put(
    `${API}/lesson-plan/topics/:id/status`,
    route("syllabus_status:edit", async ({ request, params }) => {
      const topic = state().topics.find((t) => t.id === idParam(params));
      if (!topic) return notFound("Topic");
      const input = await body<{ completed_on: string | null }>(request);
      Object.assign(topic, {
        completed_on: input.completed_on,
        is_completed: input.completed_on !== null,
      });
      return json(topic);
    }),
  ),
  http.get(
    `${API}/lesson-plan/syllabus-status`,
    route("syllabus_status:view", ({ url }) =>
      json(syllabus(Number(url.searchParams.get("class_section_id")))),
    ),
  ),
  http.get(
    `${API}/lesson-plan/entries`,
    route("lesson_plan:view", ({ url }) => paginate(state().entries, url)),
  ),
  http.get(
    `${API}/lesson-plan/copy/years`,
    route("copy_old_lesson:view", () => {
      const year = currentYear();
      return json([
        { id: year.id, name: year.name, start_date: year.start_date, end_date: year.end_date },
      ]);
    }),
  ),
  http.get(
    `${API}/lesson-plan/reports/syllabus-status`,
    route("syllabus_status_report:view", ({ url }) => {
      const status = syllabus(Number(url.searchParams.get("class_section_id")));
      return json({
        academic_year_id: status.academic_year_id,
        class_section: status.class_section,
        rows: status.subjects.map((s) => ({
          subject_id: s.subject.id,
          subject_name: s.subject.name,
          lessons: s.lessons_total,
          topics: s.topics_total,
          completed: s.topics_completed,
          percentage: s.percentage,
        })),
        detail: status.subjects,
      });
    }),
  ),
  http.get(
    `${API}/lesson-plan/reports/teacher-syllabus-status`,
    route("teacher_syllabus_status_report:view", () =>
      json({ academic_year_id: currentYear().id, rows: [] }),
    ),
  ),
  http.get(
    `${API}/portal/students/:sid/lesson-plan`,
    portalRoute(({ url }) => paginate([], url)),
  ),
  http.get(
    `${API}/portal/students/:sid/syllabus-status`,
    portalRoute(({ csId }) => json(csId ? syllabus(csId) : null)),
  ),
];
