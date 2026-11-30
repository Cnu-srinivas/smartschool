/**
 * MSW handlers for online examinations (apps/backend/app/modules/online_exams): question bank,
 * exams, questions-in-exam, students, attempts/evaluation, results, reports and the portal
 * exam-taking flow. Scoring follows the backend rules (no negative marks for unanswered
 * questions; all-or-nothing multiple choice). State is per mock db instance.
 */
import { http, delay } from "msw";

import type {
  AnswerSave,
  Attempt,
  AttemptPaper,
  ExamItem,
  ExamStudent,
  OnlineExam,
  PortalExam,
  Question,
  QuestionInput,
  ResultRow,
  ReviewItem,
} from "@/features/online-exams/schemas";
import { env } from "@/lib/env";

import { db, tokens, type MockAccount } from "./db";
import {
  API,
  apiError,
  body,
  fileResponse,
  idParam,
  isoNow,
  json,
  newId,
  noContent,
  notFound,
  paginate,
  route,
  scoped,
} from "./module-kit";

const LATENCY_MS = env.NEXT_PUBLIC_API_MOCKING === "enabled" ? 150 : 0;
const hours = (n: number) => new Date(Date.now() + n * 3_600_000).toISOString();

interface MockAttempt extends Attempt {
  answers: Record<number, AnswerSave>;
}

interface State {
  subjects: { id: number; name: string }[];
  classes: { id: number; name: string }[];
  questions: Question[];
  exams: OnlineExam[];
  items: Record<number, ExamItem[]>;
  students: Record<number, ExamStudent[]>;
  attempts: MockAttempt[];
}

function q(
  id: number,
  type: Question["question_type"],
  html: string,
  options: [string, boolean][],
): Question {
  return {
    id,
    subject_id: 1,
    subject_name: "Mathematics",
    class_id: 5,
    class_name: "Class 5",
    question_type: type,
    level: "medium",
    question_html: html,
    image_file_id: null,
    image_url: null,
    explanation_html: null,
    word_limit: type === "descriptive" ? 100 : null,
    options: options.map(([text, is_correct], i) => ({
      id: id * 10 + i,
      text,
      is_correct,
      sort_order: i,
    })),
    true_false_answer: type === "true_false" ? (options[0]?.[1] ?? null) : null,
    exam_count: 1,
    is_locked: false,
    created_at: isoNow(),
    updated_at: isoNow(),
  };
}

const state = scoped<State>(() => {
  const questions = [
    q(1, "single_choice", "<p>What is 7 &times; 8?</p>", [
      ["54", false],
      ["56", true],
      ["64", false],
    ]),
    q(2, "multiple_choice", "<p>Which numbers are prime?</p>", [
      ["2", true],
      ["9", false],
      ["11", true],
    ]),
    q(3, "true_false", "<p>A square has four equal sides.</p>", [
      ["True", true],
      ["False", false],
    ]),
    q(4, "descriptive", "<p>Explain how you would round 3.46 to one decimal place.</p>", []),
  ];
  const exam: OnlineExam = {
    id: 1,
    academic_year_id: 1,
    title: "Maths weekly quiz",
    instructions_html: "<p>Answer every question. You have 30 minutes.</p>",
    starts_at: hours(-1),
    ends_at: hours(24),
    duration_minutes: 30,
    attempts_allowed: 2,
    passing_percent: "40.00",
    negative_marking: true,
    shuffle_questions: false,
    shuffle_options: false,
    is_published: true,
    results_published: false,
    results_published_at: null,
    status: "open",
    question_count: 4,
    total_marks: "8.00",
    student_count: 3,
    attempt_count: 0,
    created_at: isoNow(),
    updated_at: isoNow(),
  };
  const items: ExamItem[] = questions.map((question, i) => ({
    id: 100 + i,
    question_id: question.id,
    marks: "2.00",
    negative_marks: question.question_type === "descriptive" ? "0.00" : "0.50",
    sort_order: i,
    question: {
      id: question.id,
      question_type: question.question_type,
      level: question.level,
      question_html: question.question_html,
      subject_name: question.subject_name,
    },
  }));
  const student = (id: number, sid: number, name: string): ExamStudent => ({
    id,
    enrollment_id: 5000 + sid,
    student_id: sid,
    student_name: name,
    admission_no: `ADM${sid}`,
    class_section_id: 1,
    class_section_label: "Class 5 - A",
    roll_no: String(sid - 100),
    attempts_used: 0,
    status: "not_attempted",
    best_score: null,
    best_percentage: null,
  });
  return {
    subjects: [
      { id: 1, name: "Mathematics" },
      { id: 2, name: "Science" },
    ],
    classes: [{ id: 5, name: "Class 5" }],
    questions,
    exams: [exam],
    items: { 1: items },
    students: {
      1: [
        student(1, 101, "Aisha Khan"),
        student(2, 102, "Layla Haddad"),
        student(3, 103, "Karim Haddad"),
      ],
    },
    attempts: [],
  };
});

const STAFF_ANY = ["online_exam:view", "question_bank:view", "online_exam_question:view"];

function refreshExam(exam: OnlineExam) {
  const s = state();
  const items = s.items[exam.id] ?? [];
  exam.question_count = items.length;
  exam.total_marks = items.reduce((sum, i) => sum + Number(i.marks), 0).toFixed(2);
  exam.student_count = (s.students[exam.id] ?? []).length;
  exam.attempt_count = s.attempts.filter((a) => a.exam_id === exam.id).length;
  const now = Date.now();
  exam.status = exam.results_published
    ? "results_published"
    : !exam.is_published
      ? "draft"
      : now < Date.parse(exam.starts_at)
        ? "scheduled"
        : now < Date.parse(exam.ends_at)
          ? "open"
          : "closed";
  return exam;
}

/** Server rules: correct = full marks, wrong = −negative (if on), unanswered = 0. */
function scoreAttempt(exam: OnlineExam, attempt: MockAttempt) {
  const items = state().items[exam.id] ?? [];
  let score = 0;
  let pending = false;
  for (const item of items) {
    const question = state().questions.find((x) => x.id === item.question_id);
    const answer = attempt.answers[item.id];
    if (!question || !answer) continue;
    if (question.question_type === "descriptive") {
      if (answer.answer_text || answer.attachment_file_id) pending = true;
      continue;
    }
    if (answer.selected_option_ids.length === 0) continue;
    const correct = question.options
      .filter((o) => o.is_correct)
      .map((o) => o.id)
      .sort();
    const chosen = [...answer.selected_option_ids].sort();
    const ok = correct.length === chosen.length && correct.every((v, i) => v === chosen[i]);
    score += ok ? Number(item.marks) : exam.negative_marking ? -Number(item.negative_marks) : 0;
  }
  const max = items.reduce((sum, i) => sum + Number(i.marks), 0);
  const final = Math.max(0, score);
  attempt.score = final.toFixed(2);
  attempt.max_score = max.toFixed(2);
  attempt.percentage = max ? ((final * 100) / max).toFixed(2) : "0.00";
  attempt.pending_evaluation = pending;
}

function resultRows(exam: OnlineExam): ResultRow[] {
  const rows = (state().students[exam.id] ?? []).map((st): ResultRow => {
    const mine = state().attempts.filter((a) => a.exam_student_id === st.id);
    const done = mine.filter((a) => a.status === "submitted" && !a.pending_evaluation);
    const best = done.sort((a, b) => Number(b.score) - Number(a.score))[0];
    const status =
      mine.length === 0
        ? "not_attempted"
        : mine.some((a) => a.status === "in_progress")
          ? "in_progress"
          : mine.some((a) => a.pending_evaluation)
            ? "pending_evaluation"
            : Number(best?.percentage ?? 0) >= Number(exam.passing_percent)
              ? "pass"
              : "fail";
    return {
      exam_student_id: st.id,
      student_id: st.student_id,
      student_name: st.student_name,
      admission_no: st.admission_no,
      class_section_id: st.class_section_id,
      class_section_label: st.class_section_label,
      roll_no: st.roll_no,
      attempts_used: mine.length,
      attempt_id: best?.id ?? null,
      status,
      score: status === "pass" || status === "fail" ? (best?.score ?? null) : null,
      max_score: exam.total_marks,
      percentage: status === "pass" || status === "fail" ? (best?.percentage ?? null) : null,
      rank: null,
    };
  });
  const ranked = rows
    .filter((r) => r.score !== null)
    .sort((a, b) => Number(b.score) - Number(a.score));
  ranked.forEach((row, index) => {
    const prev = ranked[index - 1];
    row.rank = prev && prev.score === row.score ? prev.rank : index + 1;
  });
  return rows.sort((a, b) => (a.rank ?? 999) - (b.rank ?? 999));
}

function summary(rows: ResultRow[]) {
  const final = rows.filter((r) => r.percentage !== null);
  return {
    assigned: rows.length,
    attempted: rows.filter((r) => r.attempts_used > 0).length,
    passed: rows.filter((r) => r.status === "pass").length,
    failed: rows.filter((r) => r.status === "fail").length,
    pending_evaluation: rows.filter((r) => r.status === "pending_evaluation").length,
    in_progress: rows.filter((r) => r.status === "in_progress").length,
    average_percentage: final.length
      ? (final.reduce((s, r) => s + Number(r.percentage), 0) / final.length).toFixed(2)
      : null,
    highest_score: final.length ? String(Math.max(...final.map((r) => Number(r.score)))) : null,
  };
}

function review(exam: OnlineExam, attempt: MockAttempt): ReviewItem[] {
  return (state().items[exam.id] ?? []).map((item, index) => {
    const question = state().questions.find((x) => x.id === item.question_id);
    const answer = attempt.answers[item.id];
    const selected = answer?.selected_option_ids ?? [];
    return {
      item_id: item.id,
      answer_id: answer ? item.id : null,
      position: index + 1,
      question_type: question?.question_type ?? "single_choice",
      question_html: question?.question_html ?? "",
      image_url: null,
      explanation_html: question?.explanation_html ?? null,
      marks: item.marks,
      negative_marks: item.negative_marks,
      word_limit: question?.word_limit ?? null,
      options: (question?.options ?? []).map((o) => ({
        id: o.id,
        text: o.text,
        is_correct: o.is_correct,
        selected: selected.includes(o.id),
      })),
      answered: Boolean(answer && (selected.length > 0 || answer.answer_text)),
      answer_text: answer?.answer_text ?? null,
      attachment: null,
      marks_awarded: null,
      is_correct: null,
      remark: null,
      evaluated_at: null,
      needs_evaluation: question?.question_type === "descriptive" && Boolean(answer?.answer_text),
    };
  });
}

/* ---------------------------------------- portal ---------------------------------------- */

function portalUser(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

function owned(user: MockAccount, sid: number): boolean {
  if (user.user_type === "student") return user.student_id === sid;
  if (user.user_type === "parent") return user.children.some((c) => c.student_id === sid);
  return false;
}

type PortalCtx = {
  request: Request;
  sid: number;
  examId: number;
  user: MockAccount;
  params: Record<string, string>;
};

function portal(fn: (ctx: PortalCtx) => Response | Promise<Response>, { take = false } = {}) {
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
    const flat = Object.fromEntries(Object.entries(params).map(([k, v]) => [k, String(v)]));
    const sid = Number(flat.sid);
    if (!owned(user, sid)) return apiError(404, "not_found", "Student not found");
    if (take && user.user_type !== "student")
      return apiError(403, "students_only", "Only the student can take an online exam");
    return fn({ request, sid, examId: Number(flat.examId ?? 0), user, params: flat });
  };
}

function assignment(sid: number, examId: number) {
  const exam = state().exams.find((e) => e.id === examId && e.is_published);
  const es = (state().students[examId] ?? []).find((s) => s.student_id === sid);
  return exam && es ? { exam: refreshExam(exam), es } : null;
}

function portalExam(exam: OnlineExam, es: ExamStudent): PortalExam {
  const mine = state().attempts.filter((a) => a.exam_student_id === es.id);
  const active = mine.find((a) => a.status === "in_progress");
  const now = Date.now();
  const open =
    now >= Date.parse(exam.starts_at) && now < Date.parse(exam.ends_at) && !exam.results_published;
  const row = resultRows(exam).find((r) => r.exam_student_id === es.id);
  return {
    id: exam.id,
    title: exam.title,
    starts_at: exam.starts_at,
    ends_at: exam.ends_at,
    duration_minutes: exam.duration_minutes,
    attempts_allowed: exam.attempts_allowed,
    attempts_used: mine.length,
    question_count: exam.question_count,
    total_marks: exam.total_marks,
    passing_percent: exam.passing_percent,
    negative_marking: exam.negative_marking,
    state: active
      ? "in_progress"
      : now < Date.parse(exam.starts_at)
        ? "upcoming"
        : open && mine.length < exam.attempts_allowed
          ? "open"
          : mine.length
            ? "completed"
            : "missed",
    can_start: !active && open && mine.length < exam.attempts_allowed,
    active_attempt_id: active?.id ?? null,
    results_published: exam.results_published,
    result:
      exam.results_published && row
        ? {
            score: row.score,
            max_score: row.max_score,
            percentage: row.percentage,
            passed: row.status === "pass" ? true : row.status === "fail" ? false : null,
            rank: row.rank,
            status: row.status,
          }
        : null,
  };
}

function paper(exam: OnlineExam, attempt: MockAttempt): AttemptPaper {
  const remaining = Math.max(0, Math.round((Date.parse(attempt.deadline_at) - Date.now()) / 1000));
  return {
    attempt_id: attempt.id,
    exam_id: exam.id,
    exam_title: exam.title,
    attempt_no: attempt.attempt_no,
    status: attempt.status,
    started_at: attempt.started_at,
    deadline_at: attempt.deadline_at,
    server_now: isoNow(),
    remaining_seconds: attempt.status === "in_progress" ? remaining : 0,
    negative_marking: exam.negative_marking,
    questions: (state().items[exam.id] ?? []).map((item, index) => {
      const question = state().questions.find((x) => x.id === item.question_id);
      const answer = attempt.answers[item.id];
      return {
        item_id: item.id,
        position: index + 1,
        question_type: question?.question_type ?? "single_choice",
        question_html: question?.question_html ?? "",
        image_url: null,
        marks: item.marks,
        negative_marks: exam.negative_marking ? item.negative_marks : "0.00",
        word_limit: question?.word_limit ?? null,
        options: (question?.options ?? []).map((o) => ({ id: o.id, text: o.text })),
        answer: answer
          ? {
              selected_option_ids: answer.selected_option_ids,
              answer_text: answer.answer_text,
              attachment: null,
              saved_at: isoNow(),
            }
          : null,
      };
    }),
  };
}

const P = `${API}/portal/students/:sid/online-exams`;

const portalHandlers = [
  http.get(
    P,
    portal(({ request, sid }) => {
      const rows = state()
        .exams.filter((e) => e.is_published)
        .map((e) => assignment(sid, e.id))
        .filter((x): x is NonNullable<typeof x> => x !== null)
        .map(({ exam, es }) => portalExam(exam, es));
      return paginate(rows, new URL(request.url));
    }),
  ),
  http.get(
    `${P}/:examId`,
    portal(({ sid, examId }) => {
      const found = assignment(sid, examId);
      if (!found) return notFound("Online exam");
      return json({
        ...portalExam(found.exam, found.es),
        instructions_html: found.exam.instructions_html,
        attempts: state()
          .attempts.filter((a) => a.exam_student_id === found.es.id)
          .map((a) => ({
            id: a.id,
            attempt_no: a.attempt_no,
            status: a.status,
            started_at: a.started_at,
            deadline_at: a.deadline_at,
            submitted_at: a.submitted_at,
            auto_submitted: a.auto_submitted,
          })),
      });
    }),
  ),
  http.post(
    `${P}/:examId/attempts`,
    portal(
      ({ sid, examId }) => {
        const found = assignment(sid, examId);
        if (!found) return notFound("Online exam");
        const mine = state().attempts.filter((a) => a.exam_student_id === found.es.id);
        const active = mine.find((a) => a.status === "in_progress");
        if (active) return json(paper(found.exam, active));
        if (mine.length >= found.exam.attempts_allowed)
          return apiError(409, "no_attempts_left", "You have used all your attempts");
        const started = Date.now();
        const deadline = Math.min(
          started + found.exam.duration_minutes * 60_000,
          Date.parse(found.exam.ends_at),
        );
        const attempt: MockAttempt = {
          id: newId(),
          exam_id: examId,
          exam_title: found.exam.title,
          attempt_no: mine.length + 1,
          exam_student_id: found.es.id,
          student_id: sid,
          student_name: found.es.student_name,
          admission_no: found.es.admission_no,
          class_section_label: found.es.class_section_label,
          status: "in_progress",
          started_at: new Date(started).toISOString(),
          deadline_at: new Date(deadline).toISOString(),
          submitted_at: null,
          auto_submitted: false,
          score: null,
          max_score: null,
          percentage: null,
          pending_evaluation: false,
          answers: {},
        };
        state().attempts.push(attempt);
        return json(paper(found.exam, attempt), 201);
      },
      { take: true },
    ),
  ),
  http.get(
    `${P}/:examId/attempts/:attemptId`,
    portal(
      ({ sid, examId, params }) => {
        const found = assignment(sid, examId);
        const attempt = state().attempts.find(
          (a) => a.id === Number(params.attemptId) && a.student_id === sid,
        );
        if (!found || !attempt) return notFound("Attempt");
        return json(paper(found.exam, attempt));
      },
      { take: true },
    ),
  ),
  http.put(
    `${P}/:examId/attempts/:attemptId/answers/:itemId`,
    portal(
      async ({ request, sid, params }) => {
        const attempt = state().attempts.find(
          (a) => a.id === Number(params.attemptId) && a.student_id === sid,
        );
        if (!attempt) return notFound("Attempt");
        if (attempt.status !== "in_progress")
          return apiError(409, "attempt_submitted", "This attempt has been submitted");
        const input = await body<AnswerSave>(request);
        attempt.answers[Number(params.itemId)] = input;
        return json({
          item_id: Number(params.itemId),
          answer: { ...input, attachment: null, saved_at: isoNow() },
          remaining_seconds: Math.max(
            0,
            Math.round((Date.parse(attempt.deadline_at) - Date.now()) / 1000),
          ),
        });
      },
      { take: true },
    ),
  ),
  http.post(
    `${P}/:examId/attempts/:attemptId/attachments`,
    portal(
      () =>
        json(
          {
            file_id: newId(),
            original_name: "answer.pdf",
            content_type: "application/pdf",
            size_bytes: 1024,
            url: null,
          },
          201,
        ),
      { take: true },
    ),
  ),
  http.post(
    `${P}/:examId/attempts/:attemptId/submit`,
    portal(
      ({ sid, examId, params }) => {
        const found = assignment(sid, examId);
        const attempt = state().attempts.find(
          (a) => a.id === Number(params.attemptId) && a.student_id === sid,
        );
        if (!found || !attempt) return notFound("Attempt");
        if (attempt.status === "in_progress") {
          attempt.status = "submitted";
          attempt.submitted_at = isoNow();
          scoreAttempt(found.exam, attempt);
        }
        return json({
          attempt_id: attempt.id,
          status: attempt.status,
          submitted_at: attempt.submitted_at,
          auto_submitted: attempt.auto_submitted,
          answered_count: Object.values(attempt.answers).filter(
            (a) => a.selected_option_ids.length || a.answer_text,
          ).length,
          question_count: found.exam.question_count,
        });
      },
      { take: true },
    ),
  ),
  http.get(
    `${P}/:examId/result`,
    portal(({ sid, examId }) => {
      const found = assignment(sid, examId);
      if (!found) return notFound("Online exam");
      if (!found.exam.results_published)
        return apiError(409, "results_not_published", "Results are not published yet");
      const brief = portalExam(found.exam, found.es).result;
      const row = resultRows(found.exam).find((r) => r.exam_student_id === found.es.id);
      const attempt = state().attempts.find((a) => a.id === row?.attempt_id);
      return json({
        exam_id: found.exam.id,
        title: found.exam.title,
        passing_percent: found.exam.passing_percent,
        attempt_id: attempt?.id ?? null,
        result: brief,
        items: attempt ? review(found.exam, attempt) : [],
      });
    }),
  ),
];

/* ---------------------------------------- staff ---------------------------------------- */

function examById(id: number) {
  const exam = state().exams.find((e) => e.id === id);
  return exam ? refreshExam(exam) : null;
}

function toQuestion(input: QuestionInput, id: number, previous?: Question): Question {
  const subject = state().subjects.find((s) => s.id === input.subject_id);
  const options =
    input.question_type === "true_false"
      ? [
          { text: "True", is_correct: input.true_false_answer ?? true },
          { text: "False", is_correct: !(input.true_false_answer ?? true) },
        ]
      : input.options;
  return {
    id,
    subject_id: input.subject_id,
    subject_name: subject?.name ?? null,
    class_id: input.class_id,
    class_name: state().classes.find((c) => c.id === input.class_id)?.name ?? null,
    question_type: input.question_type,
    level: input.level,
    question_html: input.question_html.replace(/<script[\s\S]*?<\/script>/gi, ""),
    image_file_id: input.image_file_id,
    image_url: null,
    explanation_html: input.explanation_html,
    word_limit: input.word_limit,
    options: options.map((o, i) => ({
      id: id * 10 + i,
      text: o.text,
      is_correct: o.is_correct,
      sort_order: i,
    })),
    true_false_answer:
      input.question_type === "true_false" ? (input.true_false_answer ?? true) : null,
    exam_count: previous?.exam_count ?? 0,
    is_locked: previous?.is_locked ?? false,
    created_at: previous?.created_at ?? isoNow(),
    updated_at: isoNow(),
  };
}

const staffHandlers = [
  http.get(
    `${API}/online-exam-lookups`,
    route(STAFF_ANY, () => json({ subjects: state().subjects, classes: state().classes })),
  ),
  http.get(
    `${API}/online-exam-lookups/exams`,
    route(null, () => json(state().exams.map((e) => ({ id: e.id, name: e.title })))),
  ),
  http.post(
    `${API}/online-exam-uploads`,
    route(["question_bank:add", "question_bank:edit"], () =>
      json(
        {
          file_id: newId(),
          original_name: "image.png",
          content_type: "image/png",
          size_bytes: 100,
          url: null,
        },
        201,
      ),
    ),
  ),
  http.get(
    `${API}/online-exam-questions/import-template`,
    route("question_import:view", () =>
      fileResponse(
        "csv",
        "online-exam-questions.csv",
        "question_type,level,question,option_a,option_b,correct\n",
      ),
    ),
  ),
  http.post(
    `${API}/online-exam-questions/import`,
    route("question_import:add", () =>
      json({
        total_rows: 0,
        valid_rows: 0,
        errors: [],
        created: 0,
        committed: false,
        dry_run: true,
      }),
    ),
  ),
  http.get(
    `${API}/online-exam-questions`,
    route(
      ["question_bank:view", "online_exam_question:view", "online_exam_question:edit"],
      ({ url }) =>
        paginate(state().questions, url, {
          searchFields: ["question_html"],
          filter: (row, p) =>
            (!p.get("subject_id") || row.subject_id === Number(p.get("subject_id"))) &&
            (!p.get("question_type") || row.question_type === p.get("question_type")) &&
            (!p.get("level") || row.level === p.get("level")) &&
            (!p.get("exclude_exam_id") ||
              !(state().items[Number(p.get("exclude_exam_id"))] ?? []).some(
                (i) => i.question_id === row.id,
              )),
        }),
    ),
  ),
  http.post(
    `${API}/online-exam-questions`,
    route("question_bank:add", async ({ request }) => {
      const input = await body<QuestionInput>(request);
      if (!input.question_html?.trim())
        return apiError(422, "validation_error", "Question text is required");
      const question = toQuestion(input, newId());
      state().questions.unshift(question);
      return json(question, 201);
    }),
  ),
  http.patch(
    `${API}/online-exam-questions/:id`,
    route("question_bank:edit", async ({ request, params }) => {
      const list = state().questions;
      const index = list.findIndex((x) => x.id === idParam(params));
      const current = list[index];
      if (!current) return notFound("Question");
      const input = await body<QuestionInput>(request);
      const next = toQuestion({ ...current, ...input } as QuestionInput, current.id, current);
      list[index] = next;
      return json(next);
    }),
  ),
  http.delete(
    `${API}/online-exam-questions/:id`,
    route("question_bank:delete", ({ params }) => {
      const id = idParam(params);
      if (Object.values(state().items).some((items) => items.some((i) => i.question_id === id)))
        return apiError(409, "in_use", "This question is used in an online exam");
      state().questions = state().questions.filter((x) => x.id !== id);
      return noContent();
    }),
  ),

  http.get(
    `${API}/online-exams`,
    route("online_exam:view", ({ url }) =>
      paginate(state().exams.map(refreshExam), url, {
        searchFields: ["title"],
        filter: (row, p) => !p.get("status") || row.status === p.get("status"),
      }),
    ),
  ),
  http.post(
    `${API}/online-exams`,
    route("online_exam:add", async ({ request }) => {
      const input = await body<Partial<OnlineExam>>(request);
      const exam = refreshExam({
        ...(state().exams[0] as OnlineExam),
        ...input,
        id: newId(),
        is_published: false,
        results_published: false,
        results_published_at: null,
        created_at: isoNow(),
        updated_at: isoNow(),
      } as OnlineExam);
      state().exams.unshift(exam);
      state().items[exam.id] = [];
      state().students[exam.id] = [];
      return json(exam, 201);
    }),
  ),
  http.get(
    `${API}/online-exams/:id`,
    route(null, ({ params }) => {
      const exam = examById(idParam(params));
      return exam ? json(exam) : notFound("Online exam");
    }),
  ),
  http.patch(
    `${API}/online-exams/:id`,
    route("online_exam:edit", async ({ request, params }) => {
      const exam = examById(idParam(params));
      if (!exam) return notFound("Online exam");
      Object.assign(exam, await body(request));
      return json(refreshExam(exam));
    }),
  ),
  http.delete(
    `${API}/online-exams/:id`,
    route("online_exam:delete", ({ params }) => {
      const id = idParam(params);
      if (state().attempts.some((a) => a.exam_id === id))
        return apiError(409, "exam_has_attempts", "Students have attempted this exam");
      state().exams = state().exams.filter((e) => e.id !== id);
      return noContent();
    }),
  ),
  ...(["publish", "unpublish"] as const).map((action) =>
    http.post(
      `${API}/online-exams/:id/${action}`,
      route("online_exam:edit", ({ params }) => {
        const exam = examById(idParam(params));
        if (!exam) return notFound("Online exam");
        exam.is_published = action === "publish";
        return json(refreshExam(exam));
      }),
    ),
  ),
  http.get(
    `${API}/online-exams/:id/items`,
    route(["online_exam_question:view", "online_exam_question:edit"], ({ params }) =>
      json(state().items[idParam(params)] ?? []),
    ),
  ),
  http.post(
    `${API}/online-exams/:id/items`,
    route("online_exam_question:edit", async ({ request, params }) => {
      const id = idParam(params);
      const input = await body<{ question_ids: number[]; marks: string; negative_marks: string }>(
        request,
      );
      const items = (state().items[id] ??= []);
      for (const qid of input.question_ids) {
        const question = state().questions.find((x) => x.id === qid);
        if (!question || items.some((i) => i.question_id === qid)) continue;
        items.push({
          id: newId(),
          question_id: qid,
          marks: Number(input.marks).toFixed(2),
          negative_marks: Number(input.negative_marks).toFixed(2),
          sort_order: items.length,
          question: {
            id: question.id,
            question_type: question.question_type,
            level: question.level,
            question_html: question.question_html,
            subject_name: question.subject_name,
          },
        });
      }
      return json(items);
    }),
  ),
  http.patch(
    `${API}/online-exams/:id/items/:itemId`,
    route("online_exam_question:edit", async ({ request, params }) => {
      const items = state().items[idParam(params)] ?? [];
      const item = items.find((i) => i.id === idParam(params, "itemId"));
      if (!item) return notFound("Exam question");
      Object.assign(item, await body(request));
      return json(items);
    }),
  ),
  http.delete(
    `${API}/online-exams/:id/items/:itemId`,
    route("online_exam_question:edit", ({ params }) => {
      const id = idParam(params);
      state().items[id] = (state().items[id] ?? []).filter(
        (i) => i.id !== idParam(params, "itemId"),
      );
      return noContent();
    }),
  ),
  http.get(
    `${API}/online-exams/:id/students`,
    route("online_exam_student:view", ({ params, url }) => {
      const exam = examById(idParam(params));
      if (!exam) return notFound("Online exam");
      const rows = (state().students[exam.id] ?? []).map((st) => {
        const row = resultRows(exam).find((r) => r.exam_student_id === st.id);
        return {
          ...st,
          attempts_used: row?.attempts_used ?? 0,
          status: row?.status ?? "not_attempted",
          best_percentage: row?.percentage ?? null,
        };
      });
      return paginate(rows, url, { searchFields: ["student_name", "admission_no"] });
    }),
  ),
  http.post(
    `${API}/online-exams/:id/students`,
    route("online_exam_student:edit", () => json({ added: 0, already_assigned: 3 })),
  ),
  http.delete(
    `${API}/online-exams/:id/students/:esid`,
    route("online_exam_student:edit", ({ params }) => {
      const id = idParam(params);
      state().students[id] = (state().students[id] ?? []).filter(
        (s) => s.id !== idParam(params, "esid"),
      );
      return noContent();
    }),
  ),
  http.get(
    `${API}/online-exams/:id/attempts`,
    route(["online_exam:view", "online_exam_student:view"], ({ params, url }) =>
      paginate(
        state()
          .attempts.filter((a) => a.exam_id === idParam(params))
          .map(({ answers: _a, ...rest }) => rest),
        url,
        { filter: (row, p) => p.get("pending_evaluation") !== "true" || row.pending_evaluation },
      ),
    ),
  ),
  http.get(
    `${API}/online-exams/:id/attempts/:attemptId`,
    route(["online_exam:view", "online_exam_student:view"], ({ params }) => {
      const exam = examById(idParam(params));
      const attempt = state().attempts.find((a) => a.id === idParam(params, "attemptId"));
      if (!exam || !attempt) return notFound("Attempt");
      const { answers: _a, ...rest } = attempt;
      return json({ ...rest, items: review(exam, attempt) });
    }),
  ),
  http.put(
    `${API}/online-exams/:id/attempts/:attemptId/items/:itemId/evaluation`,
    route("online_exam:edit", async ({ request, params }) => {
      const exam = examById(idParam(params));
      const attempt = state().attempts.find((a) => a.id === idParam(params, "attemptId"));
      if (!exam || !attempt) return notFound("Attempt");
      const input = await body<{ marks: string }>(request);
      attempt.pending_evaluation = false;
      attempt.score = (Number(attempt.score ?? 0) + Number(input.marks)).toFixed(2);
      const { answers: _a, ...rest } = attempt;
      return json({
        ...rest,
        items: review(exam, attempt).map((i) => ({ ...i, needs_evaluation: false })),
      });
    }),
  ),
  http.get(
    `${API}/online-exams/:id/results`,
    route("online_exam:view", ({ params, url }) => {
      const exam = examById(idParam(params));
      if (!exam) return notFound("Online exam");
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", `online-exam-${exam.id}.csv`);
      const rows = resultRows(exam);
      return json({ exam, summary: summary(rows), rows });
    }),
  ),
  ...(["publish", "unpublish"] as const).map((action) =>
    http.post(
      `${API}/online-exams/:id/results/${action}`,
      route("online_exam:edit", ({ params }) => {
        const exam = examById(idParam(params));
        if (!exam) return notFound("Online exam");
        if (action === "publish" && Date.now() < Date.parse(exam.ends_at))
          return apiError(
            409,
            "exam_not_finished",
            "Results can be published only after the exam window has closed",
          );
        exam.results_published = action === "publish";
        exam.results_published_at = action === "publish" ? isoNow() : null;
        return json(refreshExam(exam));
      }),
    ),
  ),
  ...(["exam-wise", "ranks", "exams", "attempts"] as const).map((name) =>
    http.get(
      `${API}/online-exam-reports/${name}`,
      route(null, ({ url }) => {
        if (url.searchParams.get("format") === "csv")
          return fileResponse("csv", `online-exam-${name}.csv`);
        if (name === "exams")
          return json({
            rows: state()
              .exams.map(refreshExam)
              .map((e) => ({
                exam_id: e.id,
                title: e.title,
                starts_at: e.starts_at,
                ends_at: e.ends_at,
                status: e.status,
                question_count: e.question_count,
                total_marks: e.total_marks,
                ...summary(resultRows(e)),
              })),
          });
        if (name === "attempts")
          return json({
            rows: state().attempts.map(({ answers: _a, ...rest }) => rest),
            truncated: false,
          });
        const exam = examById(Number(url.searchParams.get("exam_id")));
        if (!exam) return notFound("Online exam");
        const rows = resultRows(exam).filter((r) => name === "exam-wise" || r.rank !== null);
        return json({ exam, summary: summary(rows), rows });
      }),
    ),
  ),
];

export const onlineExamsHandlers = [...portalHandlers, ...staffHandlers];
