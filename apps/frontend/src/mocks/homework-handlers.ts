/**
 * MSW handlers for the homework module (apps/backend/app/modules/homework): homework CRUD,
 * roster + evaluations, daily assignments, the evaluation report and the portal endpoints.
 */
import { http, HttpResponse, delay } from "msw";

import type {
  DailyAssignment,
  Homework,
  HomeworkEvaluation,
  HomeworkEvaluationSave,
  HomeworkRosterRow,
  HomeworkSubmission,
  PortalHomework,
} from "@/features/homework/schemas";
import { env } from "@/lib/env";

import { db, tokens, type MockAccount } from "./db";
import {
  API,
  apiError,
  body,
  classSection,
  currentYear,
  daysFromToday,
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
  today,
} from "./module-kit";

const LATENCY_MS = env.NEXT_PUBLIC_API_MOCKING === "enabled" ? 150 : 0;

/* ------------------------------------ state ------------------------------------ */

const state = scoped(() => {
  const ref = referenceData();
  const cs = must(ref.classSections[0]);
  const subject = must(ref.subjects[0]);
  const homework: Homework[] = [
    {
      id: 7001,
      academic_year_id: currentYear().id,
      class_section: { id: cs.id, label: cs.label },
      subject: { id: subject.id, name: subject.name, code: subject.code },
      subject_group_id: null,
      staff: ref.staff[0] ? { id: ref.staff[0].id, name: ref.staff[0].full_name } : null,
      title: "Fractions worksheet",
      description: "<p>Solve the exercises on <b>page 4</b>.</p>",
      assign_date: today(),
      due_date: daysFromToday(3),
      max_marks: "10.00",
      allow_resubmission: true,
      allow_late_submission: false,
      is_closed: false,
      attachments: [],
      stats: { students: 0, submitted: 0, late: 0, pending: 0, evaluated: 0 },
      created_at: isoNow(),
      updated_at: isoNow(),
    },
  ];
  const submissions = new Map<string, HomeworkSubmission>();
  const evaluations = new Map<string, HomeworkEvaluation>();
  const daily: DailyAssignment[] = [];
  return { homework, submissions, evaluations, daily };
});

const key = (homeworkId: number, studentId: number) => `${homeworkId}:${studentId}`;

function roster(hw: Homework) {
  return pupils().filter((p) => p.class_section_id === hw.class_section.id);
}

function withStats(hw: Homework): Homework {
  const s = state();
  const students = roster(hw);
  let submitted = 0;
  let late = 0;
  let evaluated = 0;
  let handled = 0;
  for (const p of students) {
    const sub = s.submissions.get(key(hw.id, p.id));
    const ev = s.evaluations.get(key(hw.id, p.id));
    if (sub) submitted += 1;
    if (sub?.is_late) late += 1;
    if (ev) evaluated += 1;
    if (sub || ev) handled += 1;
  }
  return {
    ...hw,
    is_closed: hw.due_date < today(),
    stats: {
      students: students.length,
      submitted,
      late,
      evaluated,
      pending: students.length - handled,
    },
  };
}

function rosterRows(hw: Homework): HomeworkRosterRow[] {
  const s = state();
  return roster(hw).map((p) => {
    const submission = s.submissions.get(key(hw.id, p.id)) ?? null;
    const evaluation = s.evaluations.get(key(hw.id, p.id)) ?? null;
    return {
      student: {
        id: p.id,
        full_name: p.full_name,
        admission_no: p.admission_no,
        roll_no: p.roll_no,
      },
      enrollment_id: p.enrollment_id,
      state: evaluation
        ? "evaluated"
        : submission
          ? submission.is_late
            ? "late"
            : "submitted"
          : "pending",
      submission,
      evaluation,
    };
  });
}

function fromBody(input: Record<string, unknown>, base?: Homework): Homework {
  const ref = referenceData();
  const csId = Number(input.class_section_id ?? base?.class_section.id);
  const subjectId = Number(input.subject_id ?? base?.subject.id);
  const cs = classSection(csId);
  const subject = ref.subjects.find((s) => s.id === subjectId);
  const staff = ref.staff.find((s) => s.id === Number(input.staff_id));
  return {
    ...(base ?? {
      id: newId(),
      academic_year_id: currentYear().id,
      attachments: [],
      stats: { students: 0, submitted: 0, late: 0, pending: 0, evaluated: 0 },
      created_at: isoNow(),
      subject_group_id: null,
      is_closed: false,
    }),
    class_section: { id: csId, label: cs?.label ?? `#${csId}` },
    subject: { id: subjectId, name: subject?.name ?? `#${subjectId}`, code: subject?.code ?? null },
    staff: staff ? { id: staff.id, name: staff.full_name } : (base?.staff ?? null),
    title: String(input.title ?? base?.title ?? ""),
    description: String(input.description ?? base?.description ?? ""),
    assign_date: String(input.assign_date ?? base?.assign_date ?? today()),
    due_date: String(input.due_date ?? base?.due_date ?? today()),
    max_marks: (input.max_marks as string | null | undefined) ?? base?.max_marks ?? null,
    allow_resubmission: Boolean(input.allow_resubmission ?? base?.allow_resubmission ?? true),
    allow_late_submission: Boolean(
      input.allow_late_submission ?? base?.allow_late_submission ?? false,
    ),
    updated_at: isoNow(),
  } as Homework;
}

/* --------------------------------- portal guard --------------------------------- */

function portalUser(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

/** Portal account owning `:sid`; returns the pupil's class-section id. */
export function portalRoute(
  handler: (ctx: {
    request: Request;
    url: URL;
    sid: number;
    csId: number | null;
    params: Record<string, string>;
  }) => Response | Promise<Response>,
) {
  return async ({
    request,
    params,
  }: {
    request: Request;
    params: Record<string, string | readonly string[] | undefined>;
  }) => {
    await delay(LATENCY_MS);
    const user = portalUser(request);
    if (!user) return apiError(401, "unauthorized", "Authentication required");
    if (user.user_type === "staff") return apiError(403, "permission_denied", "Portal only");
    const flat = Object.fromEntries(
      Object.entries(params).map(([k, v]) => [k, String(Array.isArray(v) ? v[0] : v)]),
    );
    const sid = Number(flat.sid);
    const owned =
      user.user_type === "student" ? [user.student_id] : user.children.map((c) => c.student_id);
    if (!owned.includes(sid)) return apiError(404, "not_found", "Student not found");
    const pupil = pupils().find((p) => p.id === sid);
    return handler({
      request,
      url: new URL(request.url),
      sid,
      csId: pupil?.class_section_id ?? null,
      params: flat,
    });
  };
}

function portalRead(hw: Homework, sid: number): PortalHomework {
  const s = state();
  const submission = s.submissions.get(key(hw.id, sid)) ?? null;
  const evaluation = s.evaluations.get(key(hw.id, sid)) ?? null;
  const closed = hw.due_date < today();
  return {
    id: hw.id,
    subject: hw.subject,
    staff_name: hw.staff?.name ?? null,
    title: hw.title,
    description: hw.description,
    assign_date: hw.assign_date,
    due_date: hw.due_date,
    max_marks: hw.max_marks,
    allow_resubmission: hw.allow_resubmission,
    allow_late_submission: hw.allow_late_submission,
    is_closed: closed,
    can_submit:
      !evaluation &&
      (closed ? !submission && hw.allow_late_submission : !submission || hw.allow_resubmission),
    state: evaluation
      ? "evaluated"
      : submission
        ? submission.is_late
          ? "late"
          : "submitted"
        : "pending",
    attachments: hw.attachments,
    submission,
    evaluation,
  };
}

const subjectsPayload = () =>
  referenceData().subjects.map((s) => ({ id: s.id, name: s.name, code: s.code }));

/* ----------------------------------- handlers ----------------------------------- */

export const homeworkHandlers = [
  http.get(
    `${API}/homework/subject-options`,
    route(
      [
        "homework:view",
        "homework:add",
        "homework:edit",
        "daily_assignment:view",
        "homework_evaluation_report:view",
      ],
      () => json(subjectsPayload()),
    ),
  ),
  http.get(
    `${API}/homework/staff-options`,
    route(["homework:view", "homework:add", "homework:edit"], ({ url }) =>
      paginate(referenceData().staff, url, { searchFields: ["full_name"] }),
    ),
  ),
  http.post(
    `${API}/homework/attachments`,
    route(["homework:add", "homework:edit"], () =>
      json(
        {
          file_id: newId(),
          original_name: "attachment.pdf",
          content_type: "application/pdf",
          size_bytes: 1024,
        },
        201,
      ),
    ),
  ),
  http.get(
    `${API}/homework/reports/evaluation`,
    route("homework_evaluation_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "homework-evaluation-report.csv");
      const rows = state()
        .homework.map(withStats)
        .map((h) => ({
          homework_id: h.id,
          title: h.title,
          class_section: h.class_section.label,
          subject: h.subject.name,
          staff_name: h.staff?.name ?? null,
          assign_date: h.assign_date,
          due_date: h.due_date,
          students: h.stats.students,
          submitted: h.stats.submitted,
          late: h.stats.late,
          pending: h.stats.pending,
          evaluated: h.stats.evaluated,
          submission_rate: h.stats.students
            ? ((h.stats.submitted * 100) / h.stats.students).toFixed(2)
            : "0.00",
          evaluation_rate: h.stats.students
            ? ((h.stats.evaluated * 100) / h.stats.students).toFixed(2)
            : "0.00",
        }));
      const students = rows.reduce((n, r) => n + r.students, 0);
      const submitted = rows.reduce((n, r) => n + r.submitted, 0);
      return json({
        rows,
        totals: {
          homework: rows.length,
          students,
          submitted,
          late: rows.reduce((n, r) => n + r.late, 0),
          pending: rows.reduce((n, r) => n + r.pending, 0),
          evaluated: rows.reduce((n, r) => n + r.evaluated, 0),
          submission_rate: students ? ((submitted * 100) / students).toFixed(2) : "0.00",
        },
      });
    }),
  ),
  http.get(
    `${API}/homework`,
    route("homework:view", ({ url }) =>
      paginate(state().homework.map(withStats), url, {
        searchFields: ["title"],
        filter: (row, p) =>
          (!p.get("class_section_id") ||
            row.class_section.id === Number(p.get("class_section_id"))) &&
          (!p.get("subject_id") || row.subject.id === Number(p.get("subject_id"))) &&
          (!p.get("state") || (p.get("state") === "closed") === row.is_closed),
      }),
    ),
  ),
  http.post(
    `${API}/homework`,
    route("homework:add", async ({ request }) => {
      const input = await body(request);
      if (String(input.due_date ?? "") < String(input.assign_date ?? ""))
        return apiError(
          422,
          "validation_error",
          "The due date must be on or after the assign date",
          {
            due_date: "The due date must be on or after the assign date",
          },
        );
      const hw = fromBody(input);
      state().homework.unshift(hw);
      return json(withStats(hw), 201);
    }),
  ),
  http.get(
    `${API}/homework/:id`,
    route(["homework:view", "homework_evaluation:view"], ({ params }) => {
      const hw = state().homework.find((h) => h.id === idParam(params));
      return hw ? json(withStats(hw)) : notFound("Homework");
    }),
  ),
  http.patch(
    `${API}/homework/:id`,
    route("homework:edit", async ({ request, params }) => {
      const s = state();
      const index = s.homework.findIndex((h) => h.id === idParam(params));
      if (index < 0) return notFound("Homework");
      s.homework[index] = fromBody(await body(request), must(s.homework[index]));
      return json(withStats(must(s.homework[index])));
    }),
  ),
  http.delete(
    `${API}/homework/:id`,
    route("homework:delete", ({ params }) => {
      const s = state();
      const id = idParam(params);
      if ([...s.submissions.keys()].some((k) => k.startsWith(`${id}:`)))
        return apiError(
          409,
          "in_use",
          "This homework has submissions or evaluations and cannot be deleted",
        );
      s.homework = s.homework.filter((h) => h.id !== id);
      return noContent();
    }),
  ),
  http.get(
    `${API}/homework/:id/submissions`,
    route(["homework:view", "homework_evaluation:view"], ({ params, url }) => {
      const hw = state().homework.find((h) => h.id === idParam(params));
      if (!hw) return notFound("Homework");
      return paginate(rosterRows(hw), url, {
        filter: (row, p) => !p.get("state") || row.state === p.get("state"),
      });
    }),
  ),
  http.put(
    `${API}/homework/:id/evaluations`,
    route("homework_evaluation:add", async ({ request, params }) => {
      const hw = state().homework.find((h) => h.id === idParam(params));
      if (!hw) return notFound("Homework");
      const input = await body<HomeworkEvaluationSave>(request);
      let created = 0;
      let updated = 0;
      for (const item of input.items) {
        const k = key(hw.id, item.student_id);
        if (state().evaluations.has(k)) updated += 1;
        else created += 1;
        state().evaluations.set(k, {
          id: newId(),
          status: item.status,
          marks: item.marks,
          grade: item.grade,
          remarks: item.remarks,
          evaluated_on: input.evaluated_on,
        });
      }
      return json({ homework_id: hw.id, created, updated });
    }),
  ),
  http.get(
    `${API}/daily-assignments`,
    route("daily_assignment:view", ({ url }) =>
      paginate(state().daily, url, {
        searchFields: ["title"],
        filter: (row, p) =>
          (!p.get("class_section_id") ||
            row.class_section.id === Number(p.get("class_section_id"))) &&
          (!p.get("status") || row.status === p.get("status")),
      }),
    ),
  ),
  http.put(
    `${API}/daily-assignments/:id/evaluation`,
    route("daily_assignment:edit", async ({ request, params }) => {
      const row = state().daily.find((d) => d.id === idParam(params));
      if (!row) return notFound("Daily assignment");
      const input = await body<{ remark: string }>(request);
      Object.assign(row, {
        remark: input.remark,
        status: "evaluated",
        evaluated_at: isoNow(),
        evaluated_by_name: "Admin",
      });
      return json(row);
    }),
  ),

  /* ------------------------------------ portal ------------------------------------ */

  http.get(
    `${API}/portal/students/:sid/homework`,
    portalRoute(({ sid, csId, url }) => {
      const rows = state()
        .homework.filter((h) => h.class_section.id === csId && h.assign_date <= today())
        .map((h) => portalRead(h, sid))
        .filter(
          (h) =>
            !url.searchParams.get("state") ||
            (url.searchParams.get("state") === "closed") === h.is_closed,
        );
      return paginate(rows, url);
    }),
  ),
  http.get(
    `${API}/portal/students/:sid/homework/:hid`,
    portalRoute(({ sid, csId, params }) => {
      const hw = state().homework.find(
        (h) => h.id === Number(params.hid) && h.class_section.id === csId,
      );
      return hw ? json(portalRead(hw, sid)) : notFound("Homework");
    }),
  ),
  http.put(
    `${API}/portal/students/:sid/homework/:hid/submission`,
    portalRoute(async ({ request, sid, csId, params }) => {
      const hw = state().homework.find(
        (h) => h.id === Number(params.hid) && h.class_section.id === csId,
      );
      if (!hw) return notFound("Homework");
      const current = portalRead(hw, sid);
      if (!current.can_submit)
        return apiError(409, "submission_closed", "The submission date has passed");
      const input = await body<{ message: string; file_ids: number[] }>(request);
      const previous = state().submissions.get(key(hw.id, sid));
      state().submissions.set(key(hw.id, sid), {
        id: previous?.id ?? newId(),
        message: input.message,
        submitted_at: isoNow(),
        is_late: hw.due_date < today(),
        revision: (previous?.revision ?? 0) + 1,
        files: (input.file_ids ?? []).map((id) => ({
          file_id: id,
          original_name: `file-${id}.pdf`,
          content_type: "application/pdf",
          size_bytes: 2048,
        })),
      });
      return json(portalRead(hw, sid));
    }),
  ),
  http.get(
    `${API}/portal/students/:sid/homework-subjects`,
    portalRoute(() => json(subjectsPayload())),
  ),
  http.get(
    `${API}/portal/students/:sid/daily-assignments`,
    portalRoute(({ sid, url }) =>
      paginate(
        state().daily.filter((d) => d.student.id === sid),
        url,
      ),
    ),
  ),
  http.post(
    `${API}/portal/students/:sid/daily-assignments`,
    portalRoute(async ({ request, sid, csId }) => {
      const input = await body<{
        subject_id: number;
        title: string;
        description: string | null;
        assignment_date: string | null;
      }>(request);
      const pupil = pupils().find((p) => p.id === sid);
      const subject = referenceData().subjects.find((s) => s.id === input.subject_id);
      const row: DailyAssignment = {
        id: newId(),
        academic_year_id: currentYear().id,
        class_section: { id: csId ?? 0, label: classSection(csId)?.label ?? "" },
        student: {
          id: sid,
          full_name: pupil?.full_name ?? `#${sid}`,
          admission_no: pupil?.admission_no ?? "",
          roll_no: pupil?.roll_no ?? null,
        },
        subject: { id: input.subject_id, name: subject?.name ?? "", code: subject?.code ?? null },
        title: input.title,
        description: input.description,
        assignment_date: input.assignment_date ?? today(),
        attachment: null,
        status: "submitted",
        remark: null,
        evaluated_by_name: null,
        evaluated_at: null,
        created_at: isoNow(),
        updated_at: isoNow(),
      };
      state().daily.unshift(row);
      return json(row, 201);
    }),
  ),
  http.delete(
    `${API}/portal/students/:sid/daily-assignments/:did`,
    portalRoute(({ sid, params }) => {
      const s = state();
      const row = s.daily.find((d) => d.id === Number(params.did) && d.student.id === sid);
      if (!row) return notFound("Daily assignment");
      if (row.status === "evaluated")
        return apiError(
          409,
          "daily_assignment_evaluated",
          "This daily assignment has been evaluated",
        );
      s.daily = s.daily.filter((d) => d !== row);
      return noContent();
    }),
  ),
  http.get(
    `${API}/homework/:id/attachments/:fid`,
    route("homework:view", () => fileResponse("pdf", "attachment.pdf")),
  ),
  http.get(
    `${API}/portal/students/:sid/homework/:hid/attachments/:fid`,
    portalRoute(
      () => new HttpResponse("%PDF-1.4\n", { headers: { "Content-Type": "application/pdf" } }),
    ),
  ),
];
