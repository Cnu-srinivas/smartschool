/**
 * MSW handlers for the academics admin pages: classes, sections, class-sections, subjects,
 * subject groups, class teachers and timetables (apps/backend/app/modules/academics).
 */
import { http } from "msw";

import type {
  ClassTeacher,
  SchoolClass,
  Section,
  SubjectGroup,
  Timetable,
  TimetableEntry,
  TimetableEntryInput,
} from "@/features/academics/schemas";

import {
  API,
  body,
  crud,
  currentYear,
  idParam,
  json,
  labelRef,
  newId,
  paginate,
  referenceData,
  route,
  scoped,
  must,
} from "./module-kit";

const state = scoped(() => {
  const ref = referenceData();
  const year = currentYear();
  const sections: Section[] = [
    { id: 1, name: "A", is_active: true },
    { id: 2, name: "B", is_active: true },
  ];
  const classes: SchoolClass[] = [];
  for (const cs of ref.classSections) {
    let cls = classes.find((c) => c.id === cs.class_id);
    if (!cls) {
      cls = {
        id: cs.class_id,
        name: cs.class_name,
        sort_order: cs.class_id,
        is_active: true,
        sections: [],
      };
      classes.push(cls);
    }
    cls.sections.push({
      class_section_id: cs.id,
      section_id: cs.section_id,
      name: cs.section_name,
      is_active: cs.is_active,
    });
  }
  const groups: SubjectGroup[] = [
    {
      id: 601,
      name: "Primary core",
      description: null,
      academic_year_id: year.id,
      subjects: ref.subjects.slice(0, 3),
      class_sections: ref.classSections.slice(0, 4).map((cs) => labelRef(cs.id)),
    },
  ];
  const teachers: ClassTeacher[] = ref.staff.slice(0, 3).map((staff, i) => ({
    id: 700 + i,
    academic_year_id: year.id,
    class_section: labelRef(must(ref.classSections[i]).id),
    staff,
  }));
  const entries: TimetableEntry[] = [];
  const first = must(ref.classSections[0]);
  ["08:00:00", "09:00:00", "10:00:00"].forEach((start, i) => {
    for (let day = 0; day < 5; day++) {
      entries.push({
        id: 900 + day * 10 + i,
        academic_year_id: year.id,
        class_section: labelRef(first.id),
        day_of_week: day,
        start_time: start,
        end_time: `${String(8 + i).padStart(2, "0")}:45:00`,
        subject: must(ref.subjects[(day + i) % ref.subjects.length]),
        staff: ref.staff[(day + i) % ref.staff.length] ?? null,
        room: `R${101 + i}`,
      });
    }
  });
  return { sections, classes, groups, teachers, entries };
});

function timetable(
  filter: (e: TimetableEntry) => boolean,
  csId: number | null,
  staffId: number | null,
): Timetable {
  const ref = referenceData();
  return {
    academic_year_id: currentYear().id,
    class_section: csId ? labelRef(csId) : null,
    staff: staffId ? (ref.staff.find((s) => s.id === staffId) ?? null) : null,
    entries: state().entries.filter(filter),
  };
}

export const academicsHandlers = [
  ...crud<Section>("/sections", () => state().sections, {
    perm: {
      view: "section:view",
      add: "section:add",
      edit: "section:edit",
      delete: "section:delete",
    },
    searchFields: ["name"],
    sortable: ["name", "id"],
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      is_active: input.is_active !== false,
    }),
  }),
  ...crud<SchoolClass>("/classes", () => state().classes, {
    perm: { view: "class:view", add: "class:add", edit: "class:edit", delete: "class:delete" },
    searchFields: ["name"],
    sortable: ["name", "sort_order", "id"],
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      sort_order: Number(input.sort_order ?? 0),
      is_active: input.is_active !== false,
      sections: [],
    }),
    update: (row, input) => {
      const { section_ids: _ids, ...rest } = input;
      return { ...row, ...(rest as Partial<SchoolClass>) };
    },
  }),
  // Lookup for pickers in every module (any staff user).
  http.get(
    `${API}/class-sections`,
    route(null, ({ url }) =>
      paginate(referenceData().classSections, url, {
        searchFields: ["label"],
        filter: (row, q) => !q.get("class_id") || row.class_id === Number(q.get("class_id")),
      }),
    ),
  ),
  ...crud("/subjects", () => referenceData().subjects, {
    perm: {
      view: ["subject:view", "subject_group:view", "class_timetable:view"],
      add: "subject:add",
      edit: "subject:edit",
      delete: "subject:delete",
    },
    searchFields: ["name", "code"],
    sortable: ["name", "code", "id"],
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      code: (input.code as string) || null,
      type: input.type === "practical" ? "practical" : "theory",
      is_active: input.is_active !== false,
    }),
  }),
  ...crud<SubjectGroup>("/subject-groups", () => state().groups, {
    perm: {
      view: "subject_group:view",
      add: "subject_group:add",
      edit: "subject_group:edit",
      delete: "subject_group:delete",
    },
    searchFields: ["name"],
    sortable: ["name", "id"],
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      description: (input.description as string) || null,
      academic_year_id: currentYear().id,
      subjects: referenceData().subjects.filter((s) =>
        ((input.subject_ids as number[]) ?? []).includes(s.id),
      ),
      class_sections: ((input.class_section_ids as number[]) ?? []).map(labelRef),
    }),
  }),
  http.get(
    `${API}/class-teachers`,
    route("class_teacher:view", ({ url }) =>
      paginate(state().teachers, url, {
        filter: (row, q) =>
          (!q.get("class_section_id") ||
            row.class_section.id === Number(q.get("class_section_id"))) &&
          (!q.get("staff_id") || row.staff.id === Number(q.get("staff_id"))),
      }),
    ),
  ),
  http.post(
    `${API}/class-teachers`,
    route("class_teacher:add", async ({ request }) => {
      const input = await body<{ class_section_id: number; staff_id: number }>(request);
      const staff =
        referenceData().staff.find((s) => s.id === input.staff_id) ??
        must(referenceData().staff[0]);
      const row: ClassTeacher = {
        id: newId(),
        academic_year_id: currentYear().id,
        class_section: labelRef(input.class_section_id),
        staff,
      };
      state().teachers.push(row);
      return json(row, 201);
    }),
  ),
  http.delete(
    `${API}/class-teachers/:id`,
    route("class_teacher:delete", ({ params }) => {
      const s = state();
      s.teachers = s.teachers.filter((t) => t.id !== idParam(params));
      return new Response(null, { status: 204 });
    }),
  ),
  http.get(
    `${API}/academics/staff-options`,
    route(null, ({ url }) =>
      paginate(referenceData().staff, url, { searchFields: ["full_name", "employee_id"] }),
    ),
  ),
  http.get(
    `${API}/timetables/class/:id/subjects`,
    route("class_timetable:view", () => json(referenceData().subjects)),
  ),
  http.get(
    `${API}/timetables/class/:id`,
    route("class_timetable:view", ({ params }) => {
      const id = idParam(params);
      return json(timetable((e) => e.class_section.id === id, id, null));
    }),
  ),
  http.put(
    `${API}/timetables/class/:id`,
    route("class_timetable:edit", async ({ request, params }) => {
      const id = idParam(params);
      const { entries = [] } = await body<{ entries?: TimetableEntryInput[] }>(request);
      const ref = referenceData();
      const s = state();
      s.entries = [
        ...s.entries.filter((e) => e.class_section.id !== id),
        ...entries.map((e) => ({
          id: e.id ?? newId(),
          academic_year_id: currentYear().id,
          class_section: labelRef(id),
          day_of_week: e.day_of_week,
          start_time: e.start_time,
          end_time: e.end_time,
          subject: ref.subjects.find((x) => x.id === e.subject_id) ?? must(ref.subjects[0]),
          staff: ref.staff.find((x) => x.id === e.staff_id) ?? null,
          room: e.room,
        })),
      ];
      return json(timetable((e) => e.class_section.id === id, id, null));
    }),
  ),
  http.get(
    `${API}/timetables/teacher/:id`,
    route("teacher_timetable:view", ({ params, account }) => {
      const id = params.id === "me" ? account.staff_id : idParam(params);
      if (!id)
        return json({ error: { code: "not_found", message: "Not linked", details: null } }, 404);
      return json(timetable((e) => e.staff?.id === id, null, id));
    }),
  ),
];
