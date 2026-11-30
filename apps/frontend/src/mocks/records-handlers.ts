/**
 * MSW handlers for custom fields, System Fields, student profile update, multi-class
 * students, student information reports and teacher ratings
 * (apps/backend/app/modules/custom_fields, multi_class, student_reports, teacher_ratings).
 * Small but shaped like the backend responses; portal routes check ownership (404).
 */
import { http } from "msw";

import type {
  CustomFieldDefinition,
  PortalProfileUpdateInfo,
  ProfileRequest,
  ProfileUpdateSettings,
  SystemField,
} from "@/features/custom-fields/schemas";
import type { MultiClassStudent } from "@/features/multi-class/schemas";
import type {
  GenderRatioReport,
  StudentReportRow,
  TeacherRatioReport,
} from "@/features/student-reports/schemas";
import type {
  TeacherRating,
  TeacherRatingSummary,
  TeacherRatingTeacher,
} from "@/features/teacher-ratings/schemas";

import { db, tokens, type MockAccount } from "./db";
import {
  API,
  apiError,
  body,
  classSection,
  fileResponse,
  idParam,
  isoNow,
  json,
  must,
  newId,
  noContent,
  notFound,
  paginate,
  pupils,
  referenceData,
  route,
  scoped,
} from "./module-kit";

const STUDENT_SYSTEM_FIELDS: [string, string, boolean][] = [
  ["middle_name", "basic", true],
  ["last_name", "basic", true],
  ["religion", "basic", true],
  ["caste", "basic", true],
  ["photo", "basic", false],
  ["mobile_no", "contact", true],
  ["bank_details", "other", true],
];
const STAFF_SYSTEM_FIELDS: [string, string, boolean][] = [
  ["last_name", "basic", true],
  ["phone", "contact", true],
  ["epf_no", "payroll", true],
  ["social_links", "other", false],
];

const state = scoped(() => {
  const now = isoNow();
  const definitions: CustomFieldDefinition[] = [
    {
      id: 9001, entity: "student", key: "bus_route", label: "Bus route", field_type: "select",
      options: ["North", "South"], is_required: false, validation: {}, help_text: null,
      visible_on_table: true, visible_on_portal: true, sort_order: 0, is_active: true,
      created_at: now, updated_at: now, usage_count: 1,
    },
    {
      id: 9002, entity: "staff", key: "locker", label: "Locker number", field_type: "number",
      options: [], is_required: false, validation: { min_value: 1 }, help_text: null,
      visible_on_table: false, visible_on_portal: false, sort_order: 0, is_active: true,
      created_at: now, updated_at: now, usage_count: 0,
    },
  ]; // prettier-ignore
  const system: Record<string, SystemField[]> = {
    student: STUDENT_SYSTEM_FIELDS.map(([key, group, can_require]) => ({
      entity: "student", key, group, is_enabled: true, is_required: false, can_require,
    })),
    staff: STAFF_SYSTEM_FIELDS.map(([key, group, can_require]) => ({
      entity: "staff", key, group, is_enabled: true, is_required: false, can_require,
    })),
  }; // prettier-ignore
  const settings: Omit<ProfileUpdateSettings, "available_fields"> = {
    student_enabled: true,
    parent_enabled: true,
    requires_approval: true,
    student_fields: ["mobile_no", "current_address"],
    parent_fields: ["mobile_no", "guardian_phone", "custom:bus_route"],
    updated_at: now,
  };
  const requests: ProfileRequest[] = [];
  const multiClass = new Map<number, { id: number; class_section_id: number }[]>();
  const ratings: (TeacherRating & { rater_user_id: number })[] = [];
  return { definitions, system, settings, requests, multiClass, ratings };
});

/* ------------------------------- helpers ------------------------------- */

function ownsStudent(account: MockAccount, studentId: number): boolean {
  if (account.user_type === "student") return account.student_id === studentId;
  if (account.user_type === "parent")
    return account.children.some((c) => c.student_id === studentId);
  return false;
}

function availableFields() {
  const builtIn = [
    ["first_name", "student", "basic"], ["mobile_no", "student", "contact"],
    ["current_address", "student", "contact"], ["father_phone", "guardian", "family"],
    ["guardian_phone", "guardian", "family"],
  ] as const; // prettier-ignore
  return [
    ...builtIn.map(([key, target, group]) => ({
      key,
      target,
      group,
      label: null,
      available: true,
    })),
    ...state()
      .definitions.filter((d) => d.entity === "student" && d.is_active)
      .map((d) => ({
        key: `custom:${d.key}`,
        target: "custom" as const,
        group: "custom",
        label: d.label,
        available: true,
      })),
  ];
}

function multiClassRow(pupilId: number): MultiClassStudent | null {
  const pupil = pupils().find((p) => p.id === pupilId);
  if (!pupil) return null;
  const extras = state().multiClass.get(pupil.id) ?? [];
  return {
    student_id: pupil.id,
    admission_no: pupil.admission_no,
    full_name: pupil.full_name,
    is_active: pupil.is_active,
    primary: {
      enrollment_id: pupil.enrollment_id,
      class_section_id: pupil.class_section_id,
      class_section_label: classSection(pupil.class_section_id)?.label ?? "",
      roll_no: pupil.roll_no,
      status: "active",
    },
    extra: extras.map((x) => ({
      id: x.id,
      class_section_id: x.class_section_id,
      class_section_label: classSection(x.class_section_id)?.label ?? "",
      note: null,
      created_at: isoNow(),
    })),
  };
}

function teachersOf(studentId: number, account: MockAccount): TeacherRatingTeacher[] {
  return referenceData()
    .staff.slice(0, 2)
    .map((s, i) => {
      const mine = state().ratings.find(
        (r) => r.staff_id === s.id && r.rater_user_id === account.id && r.student_id === studentId,
      );
      return {
        staff_id: s.id,
        full_name: s.full_name,
        designation: null,
        is_class_teacher: i === 0,
        subjects: i === 0 ? [] : ["Mathematics"],
        my_rating: mine
          ? {
              id: mine.id,
              rating: mine.rating,
              comment: mine.comment,
              status: mine.status,
              created_at: mine.created_at,
            }
          : null,
      };
    });
}

/* ------------------------------- handlers ------------------------------- */

const reportRows = (): StudentReportRow[] =>
  pupils().map((p) => ({
    student_id: p.id, admission_no: p.admission_no, full_name: p.full_name, admission_date: null,
    class_section_id: p.class_section_id,
    class_section_label: classSection(p.class_section_id)?.label ?? null, roll_no: p.roll_no,
    gender: p.gender, date_of_birth: p.date_of_birth, category: null, house: null, mobile_no: null,
    email: p.email, guardian_name: p.guardian_name, guardian_phone: p.guardian_phone,
    is_rte: false, is_active: p.is_active, custom_fields: {},
  })); // prettier-ignore

export const recordsHandlers = [
  /* custom fields */
  http.get(
    `${API}/custom-fields/active`,
    route(null, ({ url }) =>
      json(
        state().definitions.filter(
          (d) => d.entity === url.searchParams.get("entity") && d.is_active,
        ),
      ),
    ),
  ),
  http.get(
    `${API}/custom-fields`,
    route("custom_field:view", ({ url }) =>
      paginate(state().definitions, url, {
        searchFields: ["label", "key"],
        sortable: ["sort_order", "label", "key", "entity"],
        filter: (d, p) => !p.get("entity") || d.entity === p.get("entity"),
      }),
    ),
  ),
  http.post(
    `${API}/custom-fields`,
    route("custom_field:add", async ({ request }) => {
      const input = await body<Partial<CustomFieldDefinition>>(request);
      const key =
        input.key ??
        String(input.label ?? "field")
          .toLowerCase()
          .replace(/[^a-z0-9]+/g, "_");
      if (state().definitions.some((d) => d.entity === input.entity && d.key === key)) {
        return apiError(409, "key_taken", `A field with key '${key}' already exists`);
      }
      const row = {
        id: newId(), entity: "student", label: "", field_type: "text", options: [],
        is_required: false, validation: {}, help_text: null, visible_on_table: false,
        visible_on_portal: false, sort_order: 0, is_active: true, ...input, key,
        created_at: isoNow(), updated_at: isoNow(), usage_count: 0,
      } as CustomFieldDefinition; // prettier-ignore
      state().definitions.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${API}/custom-fields/:id`,
    route("custom_field:edit", async ({ request, params }) => {
      const row = state().definitions.find((d) => d.id === idParam(params));
      if (!row) return notFound("Custom field");
      Object.assign(row, await body(request), { updated_at: isoNow() });
      return json(row);
    }),
  ),
  http.delete(
    `${API}/custom-fields/:id`,
    route("custom_field:delete", ({ params }) => {
      const list = state().definitions;
      const index = list.findIndex((d) => d.id === idParam(params));
      if (index < 0) return notFound("Custom field");
      if ((list[index]?.usage_count ?? 0) > 0) {
        return apiError(
          409,
          "in_use",
          "Records store a value for this field; deactivate it instead",
        );
      }
      list.splice(index, 1);
      return noContent();
    }),
  ),
  /* system fields */
  http.get(
    `${API}/system-fields/:entity`,
    route(null, ({ params }) => {
      const entity = String(params.entity);
      return json({ entity, fields: state().system[entity] ?? [] });
    }),
  ),
  http.put(
    `${API}/system-fields/:entity`,
    route("system_field:edit", async ({ request, params }) => {
      const entity = String(params.entity);
      const input = await body<{
        fields: { key: string; is_enabled: boolean; is_required: boolean }[];
      }>(request);
      for (const change of input.fields ?? []) {
        const field = state().system[entity]?.find((f) => f.key === change.key);
        if (field)
          Object.assign(field, { is_enabled: change.is_enabled, is_required: change.is_required });
      }
      return json({ entity, fields: state().system[entity] ?? [] });
    }),
  ),
  /* student profile update */
  http.get(
    `${API}/student-profile-update/settings`,
    route("student_profile_update:view", () =>
      json({ ...state().settings, available_fields: availableFields() }),
    ),
  ),
  http.put(
    `${API}/student-profile-update/settings`,
    route("student_profile_update:edit", async ({ request }) => {
      Object.assign(state().settings, await body(request), { updated_at: isoNow() });
      return json({ ...state().settings, available_fields: availableFields() });
    }),
  ),
  http.get(
    `${API}/student-profile-update/requests`,
    route("student_profile_update:view", ({ url }) =>
      paginate(state().requests, url, {
        sortable: ["created_at", "status"],
        filter: (r, p) => !p.get("status") || r.status === p.get("status"),
      }),
    ),
  ),
  http.post(
    `${API}/student-profile-update/requests/:id/:action`,
    route("student_profile_update:edit", async ({ request, params }) => {
      const row = state().requests.find((r) => r.id === idParam(params));
      if (!row) return notFound("Request");
      if (row.status !== "pending") return apiError(409, "not_pending", "Already reviewed");
      const input = await body<{ note?: string | null }>(request);
      Object.assign(row, {
        status: params.action === "approve" ? "approved" : "rejected",
        reviewed_by: "admin",
        reviewed_at: isoNow(),
        review_note: input.note ?? null,
      });
      return json(row);
    }),
  ),
  /* multi-class */
  http.get(
    `${API}/multi-class-students`,
    route("multi_class_student:view", ({ url }) => {
      const only = url.searchParams.get("only_multi_class") !== "false";
      const cs = Number(url.searchParams.get("class_section_id") ?? 0);
      const rows = pupils()
        .map((p) => must(multiClassRow(p.id)))
        .filter((r) => !only || r.extra.length > 0)
        .filter(
          (r) =>
            !cs ||
            r.primary?.class_section_id === cs ||
            r.extra.some((x) => x.class_section_id === cs),
        );
      return paginate(rows, url, { searchFields: ["full_name", "admission_no"] });
    }),
  ),
  http.get(
    `${API}/multi-class-students/:id`,
    route("multi_class_student:view", ({ params }) => {
      const row = multiClassRow(idParam(params));
      return row ? json(row) : notFound("Student");
    }),
  ),
  http.put(
    `${API}/multi-class-students/:id`,
    route("multi_class_student:edit", async ({ request, params }) => {
      const row = multiClassRow(idParam(params));
      if (!row) return notFound("Student");
      const input = await body<{ class_section_ids: number[] }>(request);
      if (input.class_section_ids.includes(row.primary?.class_section_id ?? -1)) {
        return apiError(
          422,
          "primary_class_section",
          "This is the student's primary class section",
        );
      }
      const before = state().multiClass.get(row.student_id) ?? [];
      const next = input.class_section_ids.map(
        (id) =>
          before.find((x) => x.class_section_id === id) ?? { id: newId(), class_section_id: id },
      );
      state().multiClass.set(row.student_id, next);
      const added = next.filter((x) => !before.includes(x)).length;
      const removed = before.filter((x) => !next.includes(x)).length;
      return json({ ...must(multiClassRow(row.student_id)), added, removed });
    }),
  ),
  http.post(
    `${API}/multi-class-enrollments`,
    route("multi_class_student:add", async ({ request }) => {
      const input = await body<{ student_id: number; class_section_id: number }>(request);
      const row = multiClassRow(input.student_id);
      if (!row) return apiError(404, "not_found", "Student not found");
      if (row.primary?.class_section_id === input.class_section_id) {
        return apiError(
          422,
          "primary_class_section",
          "This is the student's primary class section",
        );
      }
      const list = state().multiClass.get(row.student_id) ?? [];
      if (list.some((x) => x.class_section_id === input.class_section_id)) {
        return apiError(409, "already_assigned", "The student already attends this class section");
      }
      const entry = { id: newId(), class_section_id: input.class_section_id };
      state().multiClass.set(row.student_id, [...list, entry]);
      return json(
        {
          ...entry, student_id: row.student_id, academic_year_id: 1, note: null,
          class_section_label: classSection(entry.class_section_id)?.label ?? "", created_at: isoNow(),
        },
        201,
      ); // prettier-ignore
    }),
  ),
  http.delete(
    `${API}/multi-class-enrollments/:id`,
    route("multi_class_student:delete", ({ params }) => {
      for (const [studentId, list] of state().multiClass) {
        if (list.some((x) => x.id === idParam(params))) {
          state().multiClass.set(
            studentId,
            list.filter((x) => x.id !== idParam(params)),
          );
          return noContent();
        }
      }
      return notFound("Multi-class enrollment");
    }),
  ),
  /* student information reports */
  http.get(
    `${API}/reports/students/:report`,
    route(null, ({ url, params }) => {
      if (url.searchParams.get("format") === "csv") {
        return fileResponse("csv", `${String(params.report)}.csv`);
      }
      switch (String(params.report)) {
        case "students":
        case "admissions": {
          const page = paginate(reportRows(), url, { searchFields: ["full_name", "admission_no"] });
          return page;
        }
        case "gender-ratio": {
          const rows = referenceData()
            .classSections.slice(0, 4)
            .map((cs) => {
              const inCs = pupils().filter((p) => p.class_section_id === cs.id && p.is_active);
              const male = inCs.filter((p) => p.gender === "male").length;
              const female = inCs.length - male;
              return {
              class_section_id: cs.id, class_section_label: cs.label, male, female, other: 0,
              unspecified: 0, total: inCs.length,
              boys_to_girls: male ? `1:${(female / male).toFixed(2)}` : null,
            }; // prettier-ignore
            });
          const total = rows.reduce((n, r) => n + r.total, 0);
          const report: GenderRatioReport = {
            academic_year_id: 1,
            rows,
            totals: {
              class_section_id: 0, class_section_label: "Total",
              male: rows.reduce((n, r) => n + r.male, 0), female: rows.reduce((n, r) => n + r.female, 0),
              other: 0, unspecified: 0, total, boys_to_girls: null,
            },
          }; // prettier-ignore
          return json(report);
        }
        case "teacher-ratio": {
          const report: TeacherRatioReport = {
            academic_year_id: 1,
            rows: [],
            totals: {
              class_section_id: 0, class_section_label: "Total", students: 0, teachers: 0,
              students_per_teacher: null, ratio: null,
            },
          }; // prettier-ignore
          return json(report);
        }
        default:
          return json({
            items: [],
            total: 0,
            page: 1,
            size: 20,
            pages: 0,
            fields: [],
            custom_columns: [],
            status_counts: {},
          });
      }
    }),
  ),
  /* teacher ratings (staff) */
  http.get(
    `${API}/teacher-ratings/summary`,
    route("teacher_rating:view", ({ url }) => {
      const byStaff = new Map<number, TeacherRatingSummary>();
      for (const r of state().ratings) {
        const row = byStaff.get(r.staff_id) ?? {
          staff_id: r.staff_id, staff_name: r.staff_name, employee_id: `EMP${r.staff_id}`,
          approved_count: 0, average: null, pending_count: 0, hidden_count: 0,
          distribution: { "1": 0, "2": 0, "3": 0, "4": 0, "5": 0 },
        }; // prettier-ignore
        if (r.status === "approved") {
          const sum = Number(row.average ?? 0) * row.approved_count + r.rating;
          row.approved_count += 1;
          row.average = (sum / row.approved_count).toFixed(2);
          row.distribution[String(r.rating)] = (row.distribution[String(r.rating)] ?? 0) + 1;
        } else if (r.status === "pending") row.pending_count += 1;
        else row.hidden_count += 1;
        byStaff.set(r.staff_id, row);
      }
      return paginate([...byStaff.values()], url);
    }),
  ),
  http.get(
    `${API}/teacher-ratings`,
    route("teacher_rating:view", ({ url }) =>
      paginate(state().ratings, url, {
        sortable: ["created_at", "rating", "status"],
        filter: (r, p) => !p.get("status") || r.status === p.get("status"),
      }),
    ),
  ),
  http.post(
    `${API}/teacher-ratings/:id/:action`,
    route("teacher_rating:edit", ({ params }) => {
      const row = state().ratings.find((r) => r.id === idParam(params));
      if (!row) return notFound("Rating");
      Object.assign(row, {
        status: params.action === "approve" ? "approved" : "hidden",
        moderated_by: "admin",
        moderated_at: isoNow(),
      });
      return json(row);
    }),
  ),
  http.delete(
    `${API}/teacher-ratings/:id`,
    route("teacher_rating:delete", ({ params }) => {
      const index = state().ratings.findIndex((r) => r.id === idParam(params));
      if (index < 0) return notFound("Rating");
      state().ratings.splice(index, 1);
      return noContent();
    }),
  ),
  /* portal */
  http.get(
    `${API}/portal/students/:sid/teachers`,
    portalRoute(({ account, studentId }) =>
      json({ academic_year_id: 1, teachers: teachersOf(studentId, account) }),
    ),
  ),
  http.post(
    `${API}/portal/students/:sid/teacher-ratings`,
    portalRoute(async ({ account, studentId, request }) => {
      const input = await body<{ staff_id: number; rating: number; comment: string | null }>(
        request,
      );
      const teacher = teachersOf(studentId, account).find((t) => t.staff_id === input.staff_id);
      if (!teacher)
        return apiError(
          422,
          "not_your_teacher",
          "You can only rate teachers who teach this student",
        );
      if (teacher.my_rating)
        return apiError(409, "already_rated", "You have already rated this teacher this year");
      const row = {
      id: newId(), staff_id: teacher.staff_id, staff_name: teacher.full_name, academic_year_id: 1,
      rater_type: account.user_type === "parent" ? "parent" : "student", rater_name: account.full_name,
      student_id: studentId, student_name: "", rating: input.rating, comment: input.comment,
      status: "pending", moderated_by: null, moderated_at: null, created_at: isoNow(),
      rater_user_id: account.id,
    } as TeacherRating & { rater_user_id: number }; // prettier-ignore
      state().ratings.push(row);
      return json(
        {
          id: row.id,
          rating: row.rating,
          comment: row.comment,
          status: row.status,
          created_at: row.created_at,
        },
        201,
      );
    }),
  ),
  http.get(
    `${API}/portal/students/:sid/profile-update`,
    portalRoute(({ account, studentId }) => {
      const settings = state().settings;
      const keys =
        account.user_type === "parent" ? settings.parent_fields : settings.student_fields;
      const enabled =
        account.user_type === "parent" ? settings.parent_enabled : settings.student_enabled;
      const pending =
        state().requests.find((r) => r.student_id === studentId && r.status === "pending") ?? null;
      const info: PortalProfileUpdateInfo = {
      can_edit: enabled && keys.length > 0,
      requires_approval: settings.requires_approval,
      fields: enabled
        ? keys.map((key) => {
            const def = state().definitions.find((d) => `custom:${d.key}` === key);
            return {
              key, target: def ? "custom" : key.startsWith("guardian") || key.startsWith("father") ? "guardian" : "student",
              group: def ? "custom" : "contact", label: def?.label ?? null, field_type: def?.field_type ?? null,
              options: def?.options ?? [], is_required: false, value: null,
            };
          })
        : [],
      pending_request: pending,
      last_request: pending,
      custom_fields: [],
    }; // prettier-ignore
      return json(info);
    }),
  ),
  http.patch(
    `${API}/portal/students/:sid/profile`,
    portalRoute(async ({ account, studentId, request }) => {
      const input = await body<{ fields: Record<string, unknown> }>(request);
      const settings = state().settings;
      if (!settings.requires_approval) return json({ status: "applied", request: null });
      if (state().requests.some((r) => r.student_id === studentId && r.status === "pending")) {
        return apiError(
          409,
          "pending_request_exists",
          "A profile change is already waiting for approval",
        );
      }
      const row: ProfileRequest = {
      id: newId(), student_id: studentId, student_name: `Student ${studentId}`, admission_no: `ADM${studentId}`,
      class_section_label: null, requested_by_user_id: account.id, requested_by: account.username,
      requester_type: account.user_type === "parent" ? "parent" : "student", status: "pending",
      changes: Object.fromEntries(Object.entries(input.fields ?? {}).map(([k, v]) => [k, { from: null, to: v }])),
      reviewed_by: null, reviewed_at: null, review_note: null, created_at: isoNow(),
    }; // prettier-ignore
      state().requests.push(row);
      return json({ status: "pending", request: row });
    }),
  ),
  http.post(
    `${API}/portal/students/:sid/profile-update/requests/:rid/cancel`,
    portalRoute(({ studentId, request }) => {
      const rid = Number(new URL(request.url).pathname.split("/").at(-2));
      const row = state().requests.find((r) => r.id === rid && r.student_id === studentId);
      if (!row) return notFound("Request");
      row.status = "cancelled";
      return json(row);
    }),
  ),
];

/** Portal route: signed-in student/parent who owns `:sid` (otherwise 403 / 404). */
function portalRoute(
  fn: (args: {
    account: MockAccount;
    studentId: number;
    request: Request;
  }) => Response | Promise<Response>,
) {
  return ({
    request,
    params,
  }: {
    request: Request;
    params: Record<string, string | readonly string[] | undefined>;
  }) => {
    const header = request.headers.get("authorization") ?? "";
    const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
    const account = db.accounts.find((a) => a.id === id && a.is_active);
    if (!account) return apiError(401, "unauthorized", "Authentication required");
    if (account.user_type === "staff") {
      return apiError(403, "permission_denied", "Student or parent account required");
    }
    const studentId = Number(params.sid);
    if (!ownsStudent(account, studentId)) return apiError(404, "not_found", "Student not found");
    return fn({ account, studentId, request });
  };
}
