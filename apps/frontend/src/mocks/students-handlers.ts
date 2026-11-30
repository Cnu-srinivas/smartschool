/**
 * MSW handlers for the students, lookups and online-admission admin pages (mock mode and
 * tests). Mirrors apps/backend/app/modules/{students,admissions}. Mutations update the
 * in-memory state so the pages behave plausibly.
 */
import { http } from "msw";

import {
  CONFIGURABLE_FIELDS,
  type Admission,
  type AdmissionListItem,
  type AdmissionSettings,
  type ConfigurableField,
  type FieldMode,
  type PublicForm,
} from "@/features/admissions/schemas";
import type {
  ChildBrief,
  Credential,
  EnrollmentInfo,
  Guardian,
  Lookup,
  Student,
  StudentListItem,
  StudentSettings,
  TimelineItem,
} from "@/features/students/schemas";

import {
  API,
  body,
  classSection,
  crud,
  currentYear,
  fileResponse,
  idParam,
  isoNow,
  json,
  newId,
  noContent,
  notFound,
  paginate,
  pupils,
  referenceData,
  route,
  scoped,
  type MockPupil,
  must,
} from "./module-kit";

const STUDENT_VIEW = ["student:view", "disable_student:view"];

function enrollmentOf(p: MockPupil): EnrollmentInfo {
  const cs = must(classSection(p.class_section_id));
  const year = currentYear();
  return {
    id: p.enrollment_id,
    academic_year_id: year.id,
    academic_year_name: year.name,
    class_section_id: cs.id,
    class_id: cs.class_id,
    section_id: cs.section_id,
    class_section_label: cs.label,
    roll_no: p.roll_no,
    status: "active",
    enrolled_on: year.start_date,
    left_on: null,
  };
}

function childBrief(p: MockPupil): ChildBrief {
  return {
    id: p.id,
    admission_no: p.admission_no,
    full_name: p.full_name,
    is_active: p.is_active,
    class_section_label: classSection(p.class_section_id)?.label ?? null,
  };
}

function guardianOf(p: MockPupil): Guardian {
  return {
    id: p.guardian_id,
    display_name: p.guardian_name,
    father_name: p.guardian_name,
    father_phone: p.guardian_phone,
    father_occupation: null,
    mother_name: null,
    mother_phone: null,
    mother_occupation: null,
    guardian_is: "father",
    guardian_name: p.guardian_name,
    guardian_relation: "Father",
    guardian_phone: p.guardian_phone,
    guardian_email: null,
    guardian_occupation: null,
    guardian_address: null,
    children: pupils()
      .filter((x) => x.guardian_id === p.guardian_id)
      .map(childBrief),
    login: null,
  };
}

function studentOf(p: MockPupil): Student {
  const stamp = isoNow();
  return {
    id: p.id,
    admission_no: p.admission_no,
    admission_date: currentYear().start_date,
    first_name: p.first_name,
    middle_name: null,
    last_name: p.last_name,
    full_name: p.full_name,
    gender: p.gender,
    date_of_birth: p.date_of_birth,
    blood_group: null,
    religion: null,
    caste: null,
    category: null,
    house: null,
    mobile_no: null,
    email: p.email,
    current_address: null,
    permanent_address: null,
    city: null,
    state: null,
    postal_code: null,
    photo_file_id: null,
    photo_url: null,
    national_id_no: null,
    local_id_no: null,
    is_rte: false,
    previous_school: null,
    height_cm: null,
    weight_kg: null,
    measurement_date: null,
    bank_account_no: null,
    bank_name: null,
    bank_ifsc: null,
    note: null,
    is_active: p.is_active,
    disabled_at: p.is_active ? null : stamp,
    disable_reason: null,
    disabled_note: null,
    custom_fields: {},
    enrollment: enrollmentOf(p),
    guardian: guardianOf(p),
    login: null,
    created_at: stamp,
    updated_at: stamp,
  };
}

function listItem(p: MockPupil): StudentListItem {
  return {
    id: p.id,
    admission_no: p.admission_no,
    full_name: p.full_name,
    first_name: p.first_name,
    last_name: p.last_name,
    gender: p.gender,
    date_of_birth: p.date_of_birth,
    mobile_no: null,
    email: p.email,
    photo_url: null,
    is_active: p.is_active,
    disabled_at: p.is_active ? null : isoNow(),
    disable_reason: null,
    category: null,
    house: null,
    guardian_name: p.guardian_name,
    guardian_phone: p.guardian_phone,
    enrollment_id: p.enrollment_id,
    class_section_id: p.class_section_id,
    class_section_label: classSection(p.class_section_id)?.label ?? null,
    roll_no: p.roll_no,
  };
}

const state = scoped(() => ({
  lookups: {
    "student-categories": [
      { id: 1, name: "General", description: null, is_active: true, student_count: 18 },
      { id: 2, name: "Scholarship", description: null, is_active: true, student_count: 6 },
    ] as Lookup[],
    "student-houses": [
      { id: 11, name: "Red House", description: null, is_active: true, student_count: 12 },
      { id: 12, name: "Blue House", description: null, is_active: true, student_count: 12 },
    ] as Lookup[],
    "disable-reasons": [
      { id: 21, name: "Transferred", description: null, is_active: true, student_count: 1 },
    ] as Lookup[],
  },
  settings: {
    auto_admission_no: true,
    admission_no_prefix: "ADM",
    admission_no_digits: 4,
    admission_no_next: 1025,
    next_admission_no_preview: "ADM1025",
  } as StudentSettings,
  timeline: [] as TimelineItem[],
}));

function credentialFor(p: MockPupil, kind: "student" | "parent", created: boolean): Credential {
  return {
    kind,
    user_id: 7000 + p.id + (kind === "parent" ? 500 : 0),
    username:
      kind === "student" ? p.admission_no.toLowerCase() : `p${p.admission_no.toLowerCase()}`,
    password: created ? "Mock-Pass-1234" : null,
    created,
    emailed_to: null,
  };
}

const pupil = (id: number) => pupils().find((p) => p.id === id);

const studentHandlers = [
  http.get(
    `${API}/students`,
    route(STUDENT_VIEW, ({ url }) => {
      const status = url.searchParams.get("status") ?? "active";
      const cs = Number(url.searchParams.get("class_section_id") ?? 0);
      const classId = Number(url.searchParams.get("class_id") ?? 0);
      return paginate(pupils().map(listItem), url, {
        searchFields: ["full_name", "admission_no", "guardian_name", "guardian_phone"],
        filter: (row) =>
          (status === "all" || (status === "active") === row.is_active) &&
          (!cs || row.class_section_id === cs) &&
          (!classId || classSection(row.class_section_id)?.class_id === classId),
      });
    }),
  ),
  http.get(
    `${API}/students/settings`,
    route(["student:view", "student:add", "general_setting:view"], () => json(state().settings)),
  ),
  http.put(
    `${API}/students/settings`,
    route("general_setting:edit", async ({ request }) => {
      state().settings = {
        ...state().settings,
        ...(await body<Partial<StudentSettings>>(request)),
      };
      return json(state().settings);
    }),
  ),
  http.get(
    `${API}/students/import/template`,
    route("student_import:view", () =>
      fileResponse(
        "csv",
        "student-import-template.csv",
        "admission_no,first_name,last_name,gender,date_of_birth,guardian_name,guardian_phone\n",
      ),
    ),
  ),
  http.post(
    `${API}/students`,
    route("student:add", async ({ request }) => {
      const input = await body<Record<string, unknown>>(request);
      const cs = must(referenceData().classSections[0]);
      const id = newId();
      const p: MockPupil = {
        id,
        enrollment_id: newId(),
        admission_no: String(input.admission_no || state().settings.next_admission_no_preview),
        first_name: String(input.first_name ?? "New"),
        last_name: String(input.last_name ?? "Student"),
        full_name: `${String(input.first_name ?? "New")} ${String(input.last_name ?? "")}`.trim(),
        gender: input.gender === "male" ? "male" : "female",
        date_of_birth: String(input.date_of_birth ?? "2016-01-01"),
        class_section_id: Number(input.class_section_id ?? cs.id),
        roll_no: String(input.roll_no ?? ""),
        guardian_id: newId(),
        guardian_name: "Guardian",
        guardian_phone: "+15550000",
        email: typeof input.email === "string" ? input.email : null,
        is_active: true,
      };
      pupils().push(p);
      const credentials = [
        ...(input.create_student_login ? [credentialFor(p, "student", true)] : []),
        ...(input.create_parent_login ? [credentialFor(p, "parent", true)] : []),
      ];
      return json({ student: studentOf(p), credentials }, 201);
    }),
  ),
  http.post(
    `${API}/students/bulk/:action`,
    route(["student:delete", "disable_student:edit"], async ({ request }) => {
      const { student_ids = [] } = await body<{ student_ids?: number[] }>(request);
      return json({ affected: student_ids.length, skipped: [] });
    }),
  ),
  http.get(
    `${API}/students/:id`,
    route(STUDENT_VIEW, ({ params }) => {
      const p = pupil(idParam(params));
      return p ? json(studentOf(p)) : notFound("Student");
    }),
  ),
  http.patch(
    `${API}/students/:id`,
    route("student:edit", async ({ request, params }) => {
      const p = pupil(idParam(params));
      if (!p) return notFound("Student");
      Object.assign(p, await body(request));
      return json(studentOf(p));
    }),
  ),
  http.delete(
    `${API}/students/:id`,
    route("student:delete", ({ params }) => {
      const list = pupils();
      const index = list.findIndex((p) => p.id === idParam(params));
      if (index < 0) return notFound("Student");
      list.splice(index, 1);
      return noContent();
    }),
  ),
  http.get(
    `${API}/students/:id/siblings`,
    route("student:view", ({ params }) => {
      const p = pupil(idParam(params));
      if (!p) return notFound("Student");
      return json(
        pupils()
          .filter((x) => x.guardian_id === p.guardian_id && x.id !== p.id)
          .map(childBrief),
      );
    }),
  ),
  http.get(
    `${API}/students/:id/enrollments`,
    route("student:view", ({ params }) => {
      const p = pupil(idParam(params));
      return p ? json([enrollmentOf(p)]) : notFound("Student");
    }),
  ),
  http.get(
    `${API}/students/:id/documents`,
    route("student:view", () => json([])),
  ),
  http.get(
    `${API}/students/:id/timeline`,
    route(["student_timeline:view", "student:view"], ({ params }) =>
      json(state().timeline.filter((t) => t.student_id === idParam(params))),
    ),
  ),
  http.post(
    `${API}/students/:id/logins`,
    route("student:edit", async ({ request, params }) => {
      const p = pupil(idParam(params));
      if (!p) return notFound("Student");
      const input = await body<{ student?: boolean; parent?: boolean }>(request);
      return json({
        credentials: [
          ...(input.student !== false ? [credentialFor(p, "student", true)] : []),
          ...(input.parent !== false ? [credentialFor(p, "parent", true)] : []),
        ],
      });
    }),
  ),
  http.post(
    `${API}/students/:id/logins/reset-password`,
    route("student:edit", async ({ request, params }) => {
      const p = pupil(idParam(params));
      if (!p) return notFound("Student");
      const { target = "student" } = await body<{ target?: "student" | "parent" }>(request);
      return json({ ...credentialFor(p, target, false), password: "Mock-Reset-5678" });
    }),
  ),
  http.post(
    `${API}/students/:id/:action`,
    route(["student:edit", "disable_student:edit"], ({ params }) => {
      const p = pupil(idParam(params));
      if (!p) return notFound("Student");
      if (params.action === "disable") p.is_active = false;
      if (params.action === "enable") p.is_active = true;
      return json(studentOf(p));
    }),
  ),
  http.get(
    `${API}/guardians`,
    route("student:view", ({ url }) => {
      const seen = new Set<number>();
      const rows = pupils()
        .filter((p) => !seen.has(p.guardian_id) && seen.add(p.guardian_id))
        .map(guardianOf);
      return paginate(rows, url, { searchFields: ["display_name", "guardian_phone"] });
    }),
  ),
  http.post(
    `${API}/enrollments/promote/preview`,
    route("promote_student:view", () =>
      json({
        from_academic_year_id: currentYear().id,
        to_academic_year_id: currentYear().id,
        from_class_section: "",
        to_class_section: "",
        candidates: [],
      }),
    ),
  ),
  http.post(
    `${API}/enrollments/promote`,
    route("promote_student:edit", () => json({ applied: 0, unchanged: 0, outcomes: [] })),
  ),
];

const lookupHandlers = (
  ["student-categories", "student-houses", "disable-reasons"] as const
).flatMap((kind) => {
  const key = {
    "student-categories": "student_category",
    "student-houses": "student_house",
    "disable-reasons": "disable_reason",
  }[kind];
  return crud<Lookup>(`/${kind}`, () => state().lookups[kind], {
    perm: {
      view: [`${key}:view`, "student:view", "student:add", "student:edit", "disable_student:view"],
      add: `${key}:add`,
      edit: `${key}:edit`,
      delete: `${key}:delete`,
    },
    searchFields: ["name"],
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      description: (input.description as string | null) ?? null,
      is_active: input.is_active !== false,
      student_count: 0,
    }),
  });
});

/* ------------------------------------ admissions ----------------------------------- */

const allFields = (mode: FieldMode) =>
  Object.fromEntries(CONFIGURABLE_FIELDS.map((f) => [f, mode])) as Record<
    ConfigurableField,
    FieldMode
  >;

const admissions = scoped(() => {
  const year = currentYear();
  const cs = must(referenceData().classSections[0]);
  const settings: AdmissionSettings = {
    is_open: true,
    academic_year_id: year.id,
    instructions: "Fill in the form and upload a birth certificate.",
    terms: null,
    fields: allFields("optional"),
    class_section_ids: [],
    max_documents: 5,
  };
  const make = (i: number, status: Admission["status"]): Admission => ({
    id: 800 + i,
    reference_no: `REF${String(4000 + i)}XYZ`,
    status,
    academic_year: { id: year.id, name: year.name },
    class_section: { id: cs.id, name: cs.label },
    first_name: must(["Hana", "Ravi", "Lina"][i % 3]),
    middle_name: null,
    last_name: "Applicant",
    full_name: `${must(["Hana", "Ravi", "Lina"][i % 3])} Applicant`,
    gender: i % 2 ? "male" : "female",
    date_of_birth: "2017-05-0" + String(i + 1),
    blood_group: null,
    religion: null,
    caste: null,
    category: null,
    mobile_no: null,
    email: `applicant${i}@mail.test`,
    current_address: null,
    permanent_address: null,
    city: null,
    state: null,
    postal_code: null,
    national_id_no: null,
    previous_school: null,
    note: null,
    father_name: "Parent Applicant",
    father_phone: "+15550100",
    father_occupation: null,
    mother_name: null,
    mother_phone: null,
    mother_occupation: null,
    guardian_is: "father",
    guardian_name: "Parent Applicant",
    guardian_relation: "Father",
    guardian_phone: "+15550100",
    guardian_email: null,
    guardian_occupation: null,
    guardian_address: null,
    photo_url: null,
    documents: [],
    submitted_at: isoNow(),
    submitted_ip: "127.0.0.1",
    reviewed_at: status === "submitted" ? null : isoNow(),
    reviewed_by: status === "submitted" ? null : "admin",
    rejection_reason: status === "rejected" ? "Class is full" : null,
    student_id: null,
  });
  return {
    settings,
    rows: [make(0, "submitted"), make(1, "submitted"), make(2, "rejected")],
  };
});

function admissionItem(a: Admission): AdmissionListItem {
  return {
    id: a.id,
    reference_no: a.reference_no,
    status: a.status,
    full_name: a.full_name,
    gender: a.gender,
    date_of_birth: a.date_of_birth,
    class_section_id: a.class_section.id,
    class_section_label: a.class_section.name,
    guardian_name: a.guardian_name,
    guardian_phone: a.guardian_phone,
    email: a.email,
    submitted_at: a.submitted_at,
    student_id: a.student_id,
  };
}

const admissionHandlers = [
  http.get(
    `${API}/admissions/settings`,
    route("online_admission:view", () => json(admissions().settings)),
  ),
  http.put(
    `${API}/admissions/settings`,
    route("online_admission:edit", async ({ request }) => {
      const s = admissions();
      s.settings = { ...s.settings, ...(await body<Partial<AdmissionSettings>>(request)) };
      return json(s.settings);
    }),
  ),
  http.get(
    `${API}/admissions`,
    route("online_admission:view", ({ url }) =>
      paginate(admissions().rows.map(admissionItem), url, {
        searchFields: ["full_name", "reference_no"],
        filter: (row, q) => !q.get("status") || row.status === q.get("status"),
      }),
    ),
  ),
  http.get(
    `${API}/admissions/:id`,
    route("online_admission:view", ({ params }) => {
      const row = admissions().rows.find((a) => a.id === idParam(params));
      return row ? json(row) : notFound("Application");
    }),
  ),
  http.post(
    `${API}/admissions/:id/:action`,
    route("online_admission:edit", async ({ request, params }) => {
      const row = admissions().rows.find((a) => a.id === idParam(params));
      if (!row) return notFound("Application");
      if (params.action === "reject") {
        const { reason = null } = await body<{ reason?: string }>(request);
        Object.assign(row, { status: "rejected", rejection_reason: reason, reviewed_at: isoNow() });
        return json(row);
      }
      const studentId = newId();
      Object.assign(row, { status: "approved", student_id: studentId, reviewed_at: isoNow() });
      return json({ admission: row, student_id: studentId, credentials: [] });
    }),
  ),
  http.delete(
    `${API}/admissions/:id`,
    route("online_admission:delete", ({ params }) => {
      const s = admissions();
      s.rows = s.rows.filter((a) => a.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(`${API}/public/admissions/form`, () => {
    const s = admissions().settings;
    const year = currentYear();
    const form: PublicForm = {
      is_open: s.is_open,
      academic_year: { id: year.id, name: year.name },
      instructions: s.instructions,
      terms: s.terms,
      fields: s.fields,
      class_sections: referenceData().classSections.map((cs) => ({ id: cs.id, name: cs.label })),
      categories: state().lookups["student-categories"].map((c) => ({ id: c.id, name: c.name })),
      max_documents: s.max_documents,
    };
    return json(form);
  }),
];

export const studentsHandlers = [...studentHandlers, ...lookupHandlers, ...admissionHandlers];
