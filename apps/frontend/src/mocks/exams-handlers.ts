/**
 * MSW handlers for the examination admin pages (apps/backend/app/modules/exams): grading
 * scales, divisions, groups, exams, schedule, students, marks, results and print designs.
 * Results use a simplified computation (percentage + band lookup); the backend is the
 * source of truth for the real rules.
 */
import { http } from "msw";

import type {
  Band,
  Division,
  Exam,
  ExamGroup,
  ExamResults,
  ExamStudent,
  ExamSubject,
  GradingScale,
  Link,
  MarkInput,
  MarksGrid,
  PrintTemplate,
  RankReport,
  ResultRow,
} from "@/features/exams/schemas";

import {
  API,
  body,
  classSection,
  crud,
  currentYear,
  daysFromToday,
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
  must,
} from "./module-kit";

const ANY_EXAM = [
  "exam_group:view",
  "exam:view",
  "exam_subject:view",
  "exam_schedule:view",
  "exam_student:view",
  "exam_marks:view",
  "exam_result:view",
  "print_marksheet:view",
  "print_admit_card:view",
  "exam_marks_report:view",
  "rank_report:view",
];

const BANDS: [string, string, string, string][] = [
  ["90.00", "100.00", "A+", "4.00"],
  ["80.00", "89.99", "A", "3.60"],
  ["70.00", "79.99", "B+", "3.20"],
  ["60.00", "69.99", "B", "2.80"],
  ["50.00", "59.99", "C+", "2.40"],
  ["40.00", "49.99", "C", "2.00"],
  ["33.00", "39.99", "D", "1.60"],
  ["0.00", "32.99", "E", "0.00"],
];

interface Mark {
  exam_student_id: number;
  exam_subject_id: number;
  status: "present" | "absent" | "exempt";
  marks: string | null;
  note: string | null;
}

const state = scoped(() => {
  const year = currentYear();
  const ref = referenceData();
  const cs = must(ref.classSections[0]);
  const scales: GradingScale[] = [
    {
      id: 1001,
      name: "Standard (A+ to E)",
      description: "Default scale",
      is_active: true,
      in_use: true,
      bands: BANDS.map(([min_percent, max_percent, grade, grade_point], i) => ({
        id: 1100 + i,
        min_percent,
        max_percent,
        grade,
        grade_point,
        remark: null,
      })),
    },
  ];
  const divisions: Division[] = [
    { id: 1201, name: "First", min_percent: "60.00", max_percent: "100.00" },
    { id: 1202, name: "Second", min_percent: "45.00", max_percent: "59.99" },
    { id: 1203, name: "Third", min_percent: "33.00", max_percent: "44.99" },
  ];
  const groups: ExamGroup[] = [
    {
      id: 1301,
      name: "Term exams",
      exam_type: "marks",
      grading_scale_id: 1001,
      grading_scale_name: "Standard (A+ to E)",
      rank_method: "competition",
      absent_policy: "fail",
      consolidated_pass_percent: null,
      description: null,
      is_active: true,
      exam_count: 1,
    },
  ];
  const exams: Exam[] = [
    {
      id: 1401,
      exam_group_id: 1301,
      exam_group_name: "Term exams",
      exam_type: "marks",
      academic_year_id: year.id,
      name: "Mid-term",
      description: null,
      overall_pass_percent: "33.00",
      use_exam_roll_no: false,
      is_published: false,
      published_at: null,
      ranks_generated_at: null,
      is_active: true,
      subject_count: 3,
      student_count: 0,
    },
  ];
  const subjects: ExamSubject[] = ref.subjects.slice(0, 3).map((s, i) => ({
    id: 1500 + i,
    exam_id: 1401,
    class_section_id: cs.id,
    class_section_label: cs.label,
    subject_id: s.id,
    subject_name: s.name,
    subject_code: s.code,
    exam_date: daysFromToday(7 + i),
    start_time: "09:00:00",
    duration_minutes: 120,
    room: "Hall 1",
    max_marks: "100.00",
    pass_marks: "33.00",
    credit_hours: "1.00",
    sort_order: i,
    marks_entered: 0,
  }));
  const students: ExamStudent[] = pupils()
    .filter((p) => p.class_section_id === cs.id && p.is_active)
    .map((p, i) => ({
      id: 1600 + i,
      exam_id: 1401,
      enrollment_id: p.enrollment_id,
      student_id: p.id,
      admission_no: p.admission_no,
      full_name: p.full_name,
      class_section_id: cs.id,
      class_section_label: cs.label,
      roll_no: p.roll_no,
      exam_roll_no: null,
      teacher_remark: null,
      rank: null,
    }));
  must(exams[0]).student_count = students.length;
  const marks: Mark[] = [];
  students.forEach((st, i) =>
    subjects.forEach((sub, j) =>
      marks.push({
        exam_student_id: st.id,
        exam_subject_id: sub.id,
        status: "present",
        marks: String(45 + ((i * 17 + j * 11) % 55)) + ".00",
        note: null,
      }),
    ),
  );
  const templates: PrintTemplate[] = (["admit_card", "marksheet"] as const).map((kind, i) => ({
    id: 1700 + i,
    kind,
    name: kind === "admit_card" ? "Default admit card" : "Default marksheet",
    heading: null,
    subheading: null,
    footer_text: null,
    signature_left: "Class teacher",
    signature_middle: null,
    signature_right: "Principal",
    show_logo: true,
    show_rank: true,
    show_grade: true,
    show_division: true,
    show_teacher_remark: true,
    is_default: true,
  }));
  const links: Record<number, Link[]> = {};
  return { scales, divisions, groups, exams, subjects, students, marks, templates, links };
});

const exam = (id: number) => state().exams.find((e) => e.id === id);

function withCounts(e: Exam): Exam {
  const s = state();
  return {
    ...e,
    subject_count: s.subjects.filter((x) => x.exam_id === e.id).length,
    student_count: s.students.filter((x) => x.exam_id === e.id).length,
  };
}

function subjectRow(sub: ExamSubject): ExamSubject {
  return {
    ...sub,
    marks_entered: state().marks.filter((m) => m.exam_subject_id === sub.id).length,
  };
}

function grid(sub: ExamSubject): MarksGrid {
  const s = state();
  const e = exam(sub.exam_id);
  return {
    exam_id: sub.exam_id,
    exam_subject: subjectRow(sub),
    locked: Boolean(e?.is_published),
    rows: s.students
      .filter((st) => st.exam_id === sub.exam_id && st.class_section_id === sub.class_section_id)
      .map((st) => {
        const m = s.marks.find((x) => x.exam_student_id === st.id && x.exam_subject_id === sub.id);
        return {
          exam_student_id: st.id,
          enrollment_id: st.enrollment_id,
          student_id: st.student_id,
          admission_no: st.admission_no,
          full_name: st.full_name,
          roll_no: st.roll_no,
          status: m?.status ?? null,
          marks: m?.marks ?? null,
          note: m?.note ?? null,
        };
      }),
  };
}

function bandFor(pct: number): Band | undefined {
  return must(state().scales[0]).bands.find(
    (b) => pct >= Number(b.min_percent) && pct <= Number(b.max_percent),
  );
}

function results(examId: number, csId: number): ExamResults | null {
  const s = state();
  const e = exam(examId);
  if (!e) return null;
  const papers = s.subjects.filter((x) => x.exam_id === examId && x.class_section_id === csId);
  const rows: ResultRow[] = s.students
    .filter((st) => st.exam_id === examId && st.class_section_id === csId)
    .map((st) => {
      let obtained = 0;
      let max = 0;
      let failed = false;
      let missing = false;
      const subjects = papers.map((p) => {
        const m = s.marks.find((x) => x.exam_student_id === st.id && x.exam_subject_id === p.id);
        const value = m?.status === "present" ? Number(m.marks ?? 0) : 0;
        const counted = m?.status !== "exempt";
        if (!m) missing = true;
        if (counted) {
          obtained += value;
          max += Number(p.max_marks);
        }
        const passed = m ? value >= Number(p.pass_marks) : null;
        if (passed === false) failed = true;
        const pct = (value / Number(p.max_marks)) * 100;
        const band = m ? bandFor(Math.round(pct * 100) / 100) : undefined;
        return {
          exam_subject_id: p.id,
          subject_id: p.subject_id,
          name: p.subject_name ?? "",
          status: m?.status ?? ("missing" as const),
          marks: m?.marks ?? null,
          max_marks: p.max_marks,
          pass_marks: p.pass_marks,
          credit_hours: p.credit_hours,
          counted,
          percentage: m ? pct.toFixed(2) : null,
          grade: band?.grade ?? null,
          grade_point: band?.grade_point ?? null,
          passed,
        };
      });
      const pct = max ? (obtained / max) * 100 : null;
      const band = pct === null ? undefined : bandFor(Math.round(pct * 100) / 100);
      return {
        exam_student_id: st.id,
        enrollment_id: st.enrollment_id,
        student_id: st.student_id,
        admission_no: st.admission_no,
        full_name: st.full_name,
        roll_no: st.roll_no,
        subjects,
        total_obtained: obtained.toFixed(2),
        total_max: max.toFixed(2),
        percentage: pct === null ? null : pct.toFixed(2),
        grade: band?.grade ?? null,
        grade_point: band?.grade_point ?? null,
        gpa: null,
        division:
          pct === null
            ? null
            : (s.divisions.find((d) => pct >= Number(d.min_percent) && pct <= Number(d.max_percent))
                ?.name ?? null),
        status: missing ? "incomplete" : failed ? "fail" : "pass",
        rank: null,
        stored_rank: st.rank,
        teacher_remark: st.teacher_remark,
      };
    });
  const ranked = rows
    .filter((r) => r.status === "pass")
    .sort((a, b) => Number(b.percentage) - Number(a.percentage));
  ranked.forEach((r, i) => (r.rank = i + 1));
  return {
    exam: withCounts(e),
    class_section_id: csId,
    class_section_label: classSection(csId)?.label ?? "",
    exam_type: e.exam_type ?? "marks",
    rank_method: "competition",
    subjects: papers.map((p) => ({
      exam_subject_id: p.id,
      subject_id: p.subject_id,
      name: p.subject_name ?? "",
      max_marks: p.max_marks,
      pass_marks: p.pass_marks,
      credit_hours: p.credit_hours,
    })),
    rows,
    passed: rows.filter((r) => r.status === "pass").length,
    failed: rows.filter((r) => r.status === "fail").length,
    incomplete: rows.filter((r) => r.status === "incomplete").length,
  };
}

const csQuery = (url: URL) =>
  Number(url.searchParams.get("class_section_id") ?? must(referenceData().classSections[0]).id);

export const examsHandlers = [
  http.get(
    `${API}/exam-lookups/class-sections`,
    route(ANY_EXAM, () =>
      json(referenceData().classSections.map(({ id, label }) => ({ id, label }))),
    ),
  ),
  http.get(
    `${API}/exam-lookups/subjects`,
    route(ANY_EXAM, () =>
      json(referenceData().subjects.map(({ id, name }) => ({ id, label: name }))),
    ),
  ),
  ...crud<GradingScale>("/grading-scales", () => state().scales, {
    perm: {
      view: ["marks_grade:view", "exam_group:view"],
      add: "marks_grade:add",
      edit: "marks_grade:edit",
      delete: "marks_grade:delete",
    },
    searchFields: ["name"],
    sortable: ["name", "id"],
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      description: (input.description as string) ?? null,
      is_active: input.is_active !== false,
      bands: (input.bands as Band[]) ?? [],
      in_use: false,
    }),
  }),
  http.get(
    `${API}/mark-divisions`,
    route("marks_division:view", () => json(state().divisions)),
  ),
  ...crud<Division>("/mark-divisions", () => state().divisions, {
    perm: {
      view: "marks_division:view",
      add: "marks_division:add",
      edit: "marks_division:edit",
      delete: "marks_division:delete",
    },
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      min_percent: String(input.min_percent ?? "0.00"),
      max_percent: String(input.max_percent ?? "100.00"),
    }),
  }).slice(2),
  ...crud<ExamGroup>("/exam-groups", () => state().groups, {
    perm: {
      view: ["exam_group:view", ...ANY_EXAM],
      add: "exam_group:add",
      edit: "exam_group:edit",
      delete: "exam_group:delete",
    },
    searchFields: ["name"],
    sortable: ["name", "id"],
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      exam_type: (input.exam_type as ExamGroup["exam_type"]) ?? "marks",
      grading_scale_id: (input.grading_scale_id as number | null) ?? null,
      grading_scale_name: state().scales.find((s) => s.id === input.grading_scale_id)?.name ?? null,
      rank_method: (input.rank_method as ExamGroup["rank_method"]) ?? "competition",
      absent_policy: (input.absent_policy as ExamGroup["absent_policy"]) ?? "fail",
      consolidated_pass_percent: (input.consolidated_pass_percent as string | null) ?? null,
      description: (input.description as string | null) ?? null,
      is_active: input.is_active !== false,
      exam_count: 0,
    }),
  }),
  http.get(
    `${API}/exam-groups/:id/links`,
    route("link_exam:view", ({ params }) => json(state().links[idParam(params)] ?? [])),
  ),
  http.put(
    `${API}/exam-groups/:id/links`,
    route("link_exam:edit", async ({ request, params }) => {
      const { links = [] } = await body<{ links?: { exam_id: number; weightage: string }[] }>(
        request,
      );
      const rows = links.map((l) => ({ ...l, exam_name: exam(l.exam_id)?.name ?? "" }));
      state().links[idParam(params)] = rows;
      return json(rows);
    }),
  ),
  http.get(
    `${API}/exam-groups/:id/consolidated-results`,
    route("exam_result:view", ({ params, url }) => {
      const cs = csQuery(url);
      return json({
        exam_group_id: idParam(params),
        class_section_id: cs,
        class_section_label: classSection(cs)?.label ?? "",
        exam_type: "marks",
        links: state().links[idParam(params)] ?? [],
        rows: [],
      });
    }),
  ),
  http.get(
    `${API}/exams`,
    route(ANY_EXAM, ({ url }) =>
      paginate(state().exams.map(withCounts), url, {
        searchFields: ["name"],
        filter: (row, q) =>
          (!q.get("exam_group_id") || row.exam_group_id === Number(q.get("exam_group_id"))) &&
          (!q.get("is_published") || String(row.is_published) === q.get("is_published")),
      }),
    ),
  ),
  http.post(
    `${API}/exams`,
    route("exam:add", async ({ request }) => {
      const input = await body<Record<string, unknown>>(request);
      const group = state().groups.find((g) => g.id === input.exam_group_id);
      const row: Exam = {
        id: newId(),
        exam_group_id: Number(input.exam_group_id ?? 0),
        exam_group_name: group?.name ?? null,
        exam_type: group?.exam_type ?? "marks",
        academic_year_id: currentYear().id,
        name: String(input.name ?? ""),
        description: (input.description as string | null) ?? null,
        overall_pass_percent: (input.overall_pass_percent as string | null) ?? null,
        use_exam_roll_no: Boolean(input.use_exam_roll_no),
        is_published: false,
        published_at: null,
        ranks_generated_at: null,
        is_active: input.is_active !== false,
        subject_count: 0,
        student_count: 0,
      };
      state().exams.push(row);
      return json(row, 201);
    }),
  ),
  http.get(
    `${API}/exams/:id`,
    route(ANY_EXAM, ({ params }) => {
      const e = exam(idParam(params));
      return e ? json(withCounts(e)) : notFound("Exam");
    }),
  ),
  http.patch(
    `${API}/exams/:id`,
    route("exam:edit", async ({ request, params }) => {
      const e = exam(idParam(params));
      if (!e) return notFound("Exam");
      Object.assign(e, await body(request));
      return json(withCounts(e));
    }),
  ),
  http.delete(
    `${API}/exams/:id`,
    route("exam:delete", ({ params }) => {
      const s = state();
      s.exams = s.exams.filter((e) => e.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${API}/exams/:id/subjects`,
    route("exam_subject:view", ({ params, url }) => {
      const cs = Number(url.searchParams.get("class_section_id") ?? 0);
      return json(
        state()
          .subjects.filter(
            (s) => s.exam_id === idParam(params) && (!cs || s.class_section_id === cs),
          )
          .map(subjectRow),
      );
    }),
  ),
  http.post(
    `${API}/exams/:id/subjects`,
    route("exam_subject:edit", async ({ request, params }) => {
      const input = await body<Record<string, unknown>>(request);
      const subject = referenceData().subjects.find((s) => s.id === input.subject_id);
      const csId = Number(input.class_section_id ?? 0);
      const row: ExamSubject = {
        id: newId(),
        exam_id: idParam(params),
        class_section_id: csId,
        class_section_label: classSection(csId)?.label ?? null,
        subject_id: Number(input.subject_id ?? 0),
        subject_name: subject?.name ?? null,
        subject_code: subject?.code ?? null,
        exam_date: (input.exam_date as string | null) ?? null,
        start_time: (input.start_time as string | null) ?? null,
        duration_minutes: (input.duration_minutes as number | null) ?? null,
        room: (input.room as string | null) ?? null,
        max_marks: String(input.max_marks ?? "100.00"),
        pass_marks: String(input.pass_marks ?? "33.00"),
        credit_hours: String(input.credit_hours ?? "1.00"),
        sort_order: Number(input.sort_order ?? 0),
        marks_entered: 0,
      };
      state().subjects.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${API}/exams/:id/subjects/:sid`,
    route("exam_subject:edit", async ({ request, params }) => {
      const row = state().subjects.find((s) => s.id === idParam(params, "sid"));
      if (!row) return notFound("Exam subject");
      Object.assign(row, await body(request));
      return json(subjectRow(row));
    }),
  ),
  http.delete(
    `${API}/exams/:id/subjects/:sid`,
    route("exam_subject:edit", ({ params }) => {
      const s = state();
      s.subjects = s.subjects.filter((x) => x.id !== idParam(params, "sid"));
      return noContent();
    }),
  ),
  http.get(
    `${API}/exams/:id/subjects/:sid/marks/template`,
    route("marks_import:view", () =>
      fileResponse("csv", "marks-template.csv", "admission_no,full_name,status,marks,note\n"),
    ),
  ),
  http.get(
    `${API}/exams/:id/subjects/:sid/marks`,
    route("exam_marks:view", ({ params }) => {
      const sub = state().subjects.find((s) => s.id === idParam(params, "sid"));
      return sub ? json(grid(sub)) : notFound("Exam subject");
    }),
  ),
  http.put(
    `${API}/exams/:id/subjects/:sid/marks`,
    route("exam_marks:edit", async ({ request, params }) => {
      const sub = state().subjects.find((s) => s.id === idParam(params, "sid"));
      if (!sub) return notFound("Exam subject");
      const { entries = [] } = await body<{ entries?: MarkInput[] }>(request);
      const s = state();
      for (const entry of entries) {
        s.marks = s.marks.filter(
          (m) => !(m.exam_student_id === entry.exam_student_id && m.exam_subject_id === sub.id),
        );
        s.marks.push({ ...entry, exam_subject_id: sub.id });
      }
      return json({ saved: entries.length, grid: grid(sub) });
    }),
  ),
  http.get(
    `${API}/exam-schedule`,
    route("exam_schedule:view", ({ url }) => {
      const cs = csQuery(url);
      const examId = Number(url.searchParams.get("exam_id") ?? 0);
      return json(
        state()
          .subjects.filter((s) => s.class_section_id === cs && (!examId || s.exam_id === examId))
          .map((s) => {
            const e = exam(s.exam_id);
            return {
              ...subjectRow(s),
              exam_name: e?.name ?? "",
              exam_group_name: e?.exam_group_name ?? "",
            };
          }),
      );
    }),
  ),
  http.get(
    `${API}/exams/:id/students`,
    route("exam_student:view", ({ params, url }) => {
      const cs = Number(url.searchParams.get("class_section_id") ?? 0);
      return json(
        state().students.filter(
          (s) => s.exam_id === idParam(params) && (!cs || s.class_section_id === cs),
        ),
      );
    }),
  ),
  http.post(
    `${API}/exams/:id/students`,
    route("exam_student:edit", async ({ request, params }) => {
      const { class_section_id } = await body<{ class_section_id: number }>(request);
      const s = state();
      const examId = idParam(params);
      let added = 0;
      for (const p of pupils().filter(
        (x) => x.class_section_id === class_section_id && x.is_active,
      )) {
        if (s.students.some((st) => st.exam_id === examId && st.enrollment_id === p.enrollment_id))
          continue;
        s.students.push({
          id: newId(),
          exam_id: examId,
          enrollment_id: p.enrollment_id,
          student_id: p.id,
          admission_no: p.admission_no,
          full_name: p.full_name,
          class_section_id,
          class_section_label: classSection(class_section_id)?.label ?? "",
          roll_no: p.roll_no,
          exam_roll_no: null,
          teacher_remark: null,
          rank: null,
        });
        added += 1;
      }
      return json({ added, total: s.students.filter((st) => st.exam_id === examId).length });
    }),
  ),
  http.patch(
    `${API}/exams/:id/students/:esid`,
    route("exam_student:edit", async ({ request, params }) => {
      const row = state().students.find((s) => s.id === idParam(params, "esid"));
      if (!row) return notFound("Exam student");
      Object.assign(row, await body(request));
      return json(row);
    }),
  ),
  http.delete(
    `${API}/exams/:id/students/:esid`,
    route("exam_student:edit", ({ params }) => {
      const s = state();
      s.students = s.students.filter((x) => x.id !== idParam(params, "esid"));
      return noContent();
    }),
  ),
  http.get(
    `${API}/exams/:id/:report`,
    route(["exam_result:view", "exam_marks_report:view", "rank_report:view"], ({ params, url }) => {
      const cs = csQuery(url);
      const report = String(params.report);
      if (report.endsWith(".pdf")) return fileResponse("pdf", report);
      const r = results(idParam(params), cs);
      if (!r) return notFound("Exam");
      if (url.searchParams.get("format") === "csv") return fileResponse("csv", `${report}.csv`);
      if (report === "rank-report") {
        const rank: RankReport = {
          exam_id: r.exam.id,
          class_section_id: cs,
          ranks_generated_at: r.exam.ranks_generated_at,
          rows: r.rows.map((row) => ({
            exam_student_id: row.exam_student_id,
            admission_no: row.admission_no,
            full_name: row.full_name,
            roll_no: row.roll_no,
            rank: row.rank,
            percentage: row.percentage,
            gpa: row.gpa,
            status: row.status,
          })),
        };
        return json(rank);
      }
      return json(r);
    }),
  ),
  http.post(
    `${API}/exams/:id/ranks`,
    route("generate_rank:edit", async ({ request, params }) => {
      const { class_section_id } = await body<{ class_section_id: number }>(request);
      const r = results(idParam(params), class_section_id);
      if (!r) return notFound("Exam");
      const e = must(exam(idParam(params)));
      e.ranks_generated_at = isoNow();
      for (const row of r.rows) {
        const st = state().students.find((s) => s.id === row.exam_student_id);
        if (st) st.rank = row.rank;
      }
      return json({
        exam_id: e.id,
        class_section_id,
        ranks_generated_at: e.ranks_generated_at,
        rows: r.rows.map((row) => ({
          exam_student_id: row.exam_student_id,
          admission_no: row.admission_no,
          full_name: row.full_name,
          roll_no: row.roll_no,
          rank: row.rank,
          percentage: row.percentage,
          gpa: row.gpa,
          status: row.status,
        })),
      });
    }),
  ),
  http.get(
    `${API}/exam-print-templates`,
    route(
      [
        "design_admit_card:view",
        "design_marksheet:view",
        "print_admit_card:view",
        "print_marksheet:view",
      ],
      ({ url }) =>
        json(
          state().templates.filter(
            (t) => !url.searchParams.get("kind") || t.kind === url.searchParams.get("kind"),
          ),
        ),
    ),
  ),
  ...crud<PrintTemplate>("/exam-print-templates", () => state().templates, {
    perm: {
      view: ["design_admit_card:view", "design_marksheet:view"],
      add: ["design_marksheet:add", "design_admit_card:add"],
      edit: ["design_marksheet:edit", "design_admit_card:edit"],
      delete: ["design_marksheet:delete", "design_admit_card:delete"],
    },
  }).slice(2),
  http.post(
    `${API}/exams/:id/:action`,
    route("exam_publish:edit", ({ params }) => {
      const e = exam(idParam(params));
      if (!e) return notFound("Exam");
      if (params.action === "publish")
        Object.assign(e, { is_published: true, published_at: isoNow() });
      else if (params.action === "unpublish") e.is_published = false;
      return json(withCounts(e));
    }),
  ),
];
