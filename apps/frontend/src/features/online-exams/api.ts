import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page, QueryParams } from "@/lib/api-types";

import type {
  AnswerSave,
  AnswerSaved,
  AssignResult,
  Attempt,
  AttemptDetail,
  AttemptPaper,
  AttemptStatus,
  AttemptSubmitted,
  EvaluationInput,
  ExamInput,
  ExamItem,
  ExamItemsAdd,
  ExamItemUpdate,
  ExamListParams,
  ExamResults,
  ExamStudent,
  Lookup,
  OnlineExam,
  OnlineExamFile,
  OnlineExamLookups,
  PortalExam,
  PortalExamDetail,
  PortalExamResult,
  Question,
  QuestionImportReport,
  QuestionInput,
  QuestionListParams,
} from "./schemas";

/* ------------------------------------ Query keys ------------------------------------ */

export const onlineExamKeys = {
  all: ["online-exams"] as const,
  lookups: () => [...onlineExamKeys.all, "lookups"] as const,
  examOptions: () => [...onlineExamKeys.all, "exam-options"] as const,
  questions: () => [...onlineExamKeys.all, "questions"] as const,
  questionList: (p: QuestionListParams) => [...onlineExamKeys.questions(), p] as const,
  exams: () => [...onlineExamKeys.all, "exams"] as const,
  examList: (p: ExamListParams) => [...onlineExamKeys.exams(), "list", p] as const,
  exam: (id: number) => [...onlineExamKeys.exams(), "detail", id] as const,
  items: (id: number) => [...onlineExamKeys.exam(id), "items"] as const,
  students: (id: number, p: object) => [...onlineExamKeys.exam(id), "students", p] as const,
  attempts: (id: number, p: object) => [...onlineExamKeys.exam(id), "attempts", p] as const,
  attempt: (id: number, attemptId: number) =>
    [...onlineExamKeys.exam(id), "attempt", attemptId] as const,
  results: (id: number, cs: number | null) => [...onlineExamKeys.exam(id), "results", cs] as const,
  reports: () => [...onlineExamKeys.all, "reports"] as const,
  report: (name: string, p: object) => [...onlineExamKeys.reports(), name, p] as const,
  portal: (studentId: number) => [...onlineExamKeys.all, "portal", studentId] as const,
  portalList: (studentId: number, p: ListParams) =>
    [...onlineExamKeys.portal(studentId), "list", p] as const,
  portalExam: (studentId: number, examId: number) =>
    [...onlineExamKeys.portal(studentId), "exam", examId] as const,
  paper: (studentId: number, examId: number, attemptId: number) =>
    [...onlineExamKeys.portalExam(studentId, examId), "paper", attemptId] as const,
  portalResult: (studentId: number, examId: number) =>
    [...onlineExamKeys.portalExam(studentId, examId), "result"] as const,
};

/* ------------------------------------ Fetchers ------------------------------------- */

const examPath = (id: number, suffix = "") => `/online-exams/${id}${suffix}`;
const portalPath = (studentId: number, suffix = "") =>
  `/portal/students/${studentId}/online-exams${suffix}`;

export type ReportName = "exam-wise" | "exams" | "attempts" | "ranks";

export const onlineExamsApi = {
  lookups: () => api.get<OnlineExamLookups>("/online-exam-lookups"),
  examOptions: () => api.get<Lookup[]>("/online-exam-lookups/exams"),
  uploadImage: (file: File) => api.upload<OnlineExamFile>("/online-exam-uploads", file),
  questions: (p: QuestionListParams) =>
    api.get<Page<Question>>("/online-exam-questions", { query: { ...p } }),
  createQuestion: (body: QuestionInput) => api.post<Question>("/online-exam-questions", body),
  updateQuestion: (id: number, body: Partial<QuestionInput>) =>
    api.patch<Question>(`/online-exam-questions/${id}`, body),
  deleteQuestion: (id: number) => api.delete(`/online-exam-questions/${id}`),
  importTemplate: () =>
    api.download("/online-exam-questions/import-template", "online-exam-questions.csv"),
  importQuestions: (
    file: File,
    fields: { subject_id: number; class_id: number | null; dry_run: boolean },
  ) =>
    api.upload<QuestionImportReport>("/online-exam-questions/import", file, {
      fields: {
        subject_id: String(fields.subject_id),
        ...(fields.class_id ? { class_id: String(fields.class_id) } : {}),
        dry_run: String(fields.dry_run),
      },
    }),

  exams: (p: ExamListParams) => api.get<Page<OnlineExam>>("/online-exams", { query: { ...p } }),
  exam: (id: number) => api.get<OnlineExam>(examPath(id)),
  createExam: (body: ExamInput) => api.post<OnlineExam>("/online-exams", body),
  updateExam: (id: number, body: Partial<ExamInput>) => api.patch<OnlineExam>(examPath(id), body),
  deleteExam: (id: number) => api.delete(examPath(id)),
  publish: (id: number, publish: boolean) =>
    api.post<OnlineExam>(examPath(id, publish ? "/publish" : "/unpublish")),
  items: (id: number) => api.get<ExamItem[]>(examPath(id, "/items")),
  addItems: (id: number, body: ExamItemsAdd) => api.post<ExamItem[]>(examPath(id, "/items"), body),
  updateItem: (id: number, itemId: number, body: ExamItemUpdate) =>
    api.patch<ExamItem[]>(examPath(id, `/items/${itemId}`), body),
  removeItem: (id: number, itemId: number) => api.delete(examPath(id, `/items/${itemId}`)),
  students: (id: number, p: ListParams & { class_section_id?: number }) =>
    api.get<Page<ExamStudent>>(examPath(id, "/students"), { query: { ...p } }),
  assign: (id: number, body: { class_section_ids: number[]; enrollment_ids?: number[] }) =>
    api.post<AssignResult>(examPath(id, "/students"), body),
  removeStudent: (id: number, examStudentId: number) =>
    api.delete(examPath(id, `/students/${examStudentId}`)),
  attempts: (
    id: number,
    p: ListParams & { status?: AttemptStatus; pending_evaluation?: boolean },
  ) => api.get<Page<Attempt>>(examPath(id, "/attempts"), { query: { ...p } }),
  attempt: (id: number, attemptId: number) =>
    api.get<AttemptDetail>(examPath(id, `/attempts/${attemptId}`)),
  evaluate: (id: number, attemptId: number, itemId: number, body: EvaluationInput) =>
    api.put<AttemptDetail>(examPath(id, `/attempts/${attemptId}/items/${itemId}/evaluation`), body),
  results: (id: number, cs: number | null) =>
    api.get<ExamResults>(examPath(id, "/results"), {
      query: { class_section_id: cs ?? undefined },
    }),
  downloadResults: (id: number) =>
    api.download(examPath(id, "/results"), `online-exam-${id}.csv`, { query: { format: "csv" } }),
  publishResults: (id: number, publish: boolean) =>
    api.post<OnlineExam>(examPath(id, publish ? "/results/publish" : "/results/unpublish")),

  report: <T>(name: ReportName, query: QueryParams) =>
    api.get<T>(`/online-exam-reports/${name}`, { query }),
  downloadReport: (name: ReportName, query: QueryParams) =>
    api.download(`/online-exam-reports/${name}`, `online-exam-${name}.csv`, {
      query: { ...query, format: "csv" },
    }),

  portalList: (studentId: number, p: ListParams) =>
    api.get<Page<PortalExam>>(portalPath(studentId), { query: { ...p } }),
  portalExam: (studentId: number, examId: number) =>
    api.get<PortalExamDetail>(portalPath(studentId, `/${examId}`)),
  start: (studentId: number, examId: number) =>
    api.post<AttemptPaper>(portalPath(studentId, `/${examId}/attempts`)),
  paper: (studentId: number, examId: number, attemptId: number) =>
    api.get<AttemptPaper>(portalPath(studentId, `/${examId}/attempts/${attemptId}`)),
  saveAnswer: (
    studentId: number,
    examId: number,
    attemptId: number,
    itemId: number,
    body: AnswerSave,
  ) =>
    api.put<AnswerSaved>(
      portalPath(studentId, `/${examId}/attempts/${attemptId}/answers/${itemId}`),
      body,
    ),
  uploadAnswerFile: (studentId: number, examId: number, attemptId: number, file: File) =>
    api.upload<OnlineExamFile>(
      portalPath(studentId, `/${examId}/attempts/${attemptId}/attachments`),
      file,
    ),
  submit: (studentId: number, examId: number, attemptId: number) =>
    api.post<AttemptSubmitted>(portalPath(studentId, `/${examId}/attempts/${attemptId}/submit`)),
  portalResult: (studentId: number, examId: number) =>
    api.get<PortalExamResult>(portalPath(studentId, `/${examId}/result`)),
};

/* -------------------------------------- Hooks -------------------------------------- */

export function useOnlineExamLookups() {
  return useQuery({
    queryKey: onlineExamKeys.lookups(),
    queryFn: onlineExamsApi.lookups,
    staleTime: 5 * 60_000,
  });
}

export function useOnlineExamOptions() {
  return useQuery({ queryKey: onlineExamKeys.examOptions(), queryFn: onlineExamsApi.examOptions });
}

export function useQuestions(params: QuestionListParams, enabled = true) {
  return useQuery({
    queryKey: onlineExamKeys.questionList(params),
    queryFn: () => onlineExamsApi.questions(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useQuestionMutations() {
  const qc = useQueryClient();
  const invalidate = () => qc.invalidateQueries({ queryKey: onlineExamKeys.questions() });
  return {
    save: useMutation({
      mutationFn: ({ id, body }: { id: number | null; body: QuestionInput }) =>
        id === null ? onlineExamsApi.createQuestion(body) : onlineExamsApi.updateQuestion(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: onlineExamsApi.deleteQuestion, onSuccess: invalidate }),
    importCsv: useMutation({
      mutationFn: (vars: {
        file: File;
        subject_id: number;
        class_id: number | null;
        dry_run: boolean;
      }) => onlineExamsApi.importQuestions(vars.file, vars),
      onSuccess: (report) => {
        if (report.committed) void invalidate();
      },
      meta: { silentError: true },
    }),
  };
}

export function useOnlineExams(params: ExamListParams) {
  return useQuery({
    queryKey: onlineExamKeys.examList(params),
    queryFn: () => onlineExamsApi.exams(params),
    placeholderData: keepPreviousData,
  });
}

export function useOnlineExam(id: number) {
  return useQuery({ queryKey: onlineExamKeys.exam(id), queryFn: () => onlineExamsApi.exam(id) });
}

/** Mutations on one exam; every success refreshes that exam (counters, status) and lists. */
export function useExamMutations(examId: number | null = null) {
  const qc = useQueryClient();
  const refresh = (id?: number) => {
    void qc.invalidateQueries({ queryKey: onlineExamKeys.exams() });
    const target = id ?? examId;
    if (target !== null) void qc.invalidateQueries({ queryKey: onlineExamKeys.exam(target) });
  };
  return {
    save: useMutation({
      mutationFn: ({ id, body }: { id: number | null; body: ExamInput }) =>
        id === null ? onlineExamsApi.createExam(body) : onlineExamsApi.updateExam(id, body),
      onSuccess: (exam) => refresh(exam.id),
    }),
    remove: useMutation({ mutationFn: onlineExamsApi.deleteExam, onSuccess: () => refresh() }),
    publish: useMutation({
      mutationFn: ({ id, publish }: { id: number; publish: boolean }) =>
        onlineExamsApi.publish(id, publish),
      onSuccess: (exam) => refresh(exam.id),
    }),
    publishResults: useMutation({
      mutationFn: ({ id, publish }: { id: number; publish: boolean }) =>
        onlineExamsApi.publishResults(id, publish),
      onSuccess: (exam) => refresh(exam.id),
    }),
    addItems: useMutation({
      mutationFn: ({ id, body }: { id: number; body: ExamItemsAdd }) =>
        onlineExamsApi.addItems(id, body),
      onSuccess: () => {
        refresh();
        void qc.invalidateQueries({ queryKey: onlineExamKeys.questions() });
      },
    }),
    updateItem: useMutation({
      mutationFn: ({ id, itemId, body }: { id: number; itemId: number; body: ExamItemUpdate }) =>
        onlineExamsApi.updateItem(id, itemId, body),
      onSuccess: () => refresh(),
    }),
    removeItem: useMutation({
      mutationFn: ({ id, itemId }: { id: number; itemId: number }) =>
        onlineExamsApi.removeItem(id, itemId),
      onSuccess: () => refresh(),
    }),
    assign: useMutation({
      mutationFn: ({ id, classSectionIds }: { id: number; classSectionIds: number[] }) =>
        onlineExamsApi.assign(id, { class_section_ids: classSectionIds }),
      onSuccess: () => refresh(),
    }),
    removeStudent: useMutation({
      mutationFn: ({ id, examStudentId }: { id: number; examStudentId: number }) =>
        onlineExamsApi.removeStudent(id, examStudentId),
      onSuccess: () => refresh(),
    }),
    evaluate: useMutation({
      mutationFn: (v: { id: number; attemptId: number; itemId: number; body: EvaluationInput }) =>
        onlineExamsApi.evaluate(v.id, v.attemptId, v.itemId, v.body),
      onSuccess: (detail) => {
        qc.setQueryData(onlineExamKeys.attempt(detail.exam_id, detail.id), detail);
        refresh(detail.exam_id);
      },
    }),
  };
}

export function useExamItems(id: number) {
  return useQuery({ queryKey: onlineExamKeys.items(id), queryFn: () => onlineExamsApi.items(id) });
}

export function useExamStudents(id: number, params: ListParams & { class_section_id?: number }) {
  return useQuery({
    queryKey: onlineExamKeys.students(id, params),
    queryFn: () => onlineExamsApi.students(id, params),
    placeholderData: keepPreviousData,
  });
}

export function useExamAttempts(
  id: number,
  params: ListParams & { status?: AttemptStatus; pending_evaluation?: boolean },
) {
  return useQuery({
    queryKey: onlineExamKeys.attempts(id, params),
    queryFn: () => onlineExamsApi.attempts(id, params),
    placeholderData: keepPreviousData,
  });
}

export function useAttemptDetail(id: number, attemptId: number | null) {
  return useQuery({
    queryKey: onlineExamKeys.attempt(id, attemptId ?? 0),
    queryFn: () => onlineExamsApi.attempt(id, attemptId ?? 0),
    enabled: attemptId !== null,
  });
}

export function useExamResults(id: number, cs: number | null, enabled = true) {
  return useQuery({
    queryKey: onlineExamKeys.results(id, cs),
    queryFn: () => onlineExamsApi.results(id, cs),
    enabled,
  });
}

export function useOnlineExamReport<T>(name: ReportName, query: QueryParams, enabled = true) {
  return useQuery({
    queryKey: onlineExamKeys.report(name, query),
    queryFn: () => onlineExamsApi.report<T>(name, query),
    enabled,
  });
}

/* ------------------------------------- Portal -------------------------------------- */

export function usePortalOnlineExams(studentId: number, params: ListParams) {
  return useQuery({
    queryKey: onlineExamKeys.portalList(studentId, params),
    queryFn: () => onlineExamsApi.portalList(studentId, params),
    placeholderData: keepPreviousData,
  });
}

export function usePortalOnlineExam(studentId: number, examId: number) {
  return useQuery({
    queryKey: onlineExamKeys.portalExam(studentId, examId),
    queryFn: () => onlineExamsApi.portalExam(studentId, examId),
  });
}

export function useAttemptPaper(studentId: number, examId: number, attemptId: number) {
  return useQuery({
    queryKey: onlineExamKeys.paper(studentId, examId, attemptId),
    queryFn: () => onlineExamsApi.paper(studentId, examId, attemptId),
    // The paper is a working copy; never refetch it under the student's hands.
    staleTime: Infinity,
    refetchOnWindowFocus: false,
  });
}

export function usePortalOnlineResult(studentId: number, examId: number) {
  return useQuery({
    queryKey: onlineExamKeys.portalResult(studentId, examId),
    queryFn: () => onlineExamsApi.portalResult(studentId, examId),
  });
}

export function useAttemptMutations(studentId: number, examId: number) {
  const qc = useQueryClient();
  const refresh = () => qc.invalidateQueries({ queryKey: onlineExamKeys.portal(studentId) });
  return {
    start: useMutation({
      mutationFn: () => onlineExamsApi.start(studentId, examId),
      onSuccess: (paper) => {
        qc.setQueryData(onlineExamKeys.paper(studentId, examId, paper.attempt_id), paper);
        void refresh();
      },
    }),
    save: useMutation({
      mutationFn: (v: { attemptId: number; itemId: number; body: AnswerSave }) =>
        onlineExamsApi.saveAnswer(studentId, examId, v.attemptId, v.itemId, v.body),
      meta: { silentError: true },
    }),
    upload: useMutation({
      mutationFn: (v: { attemptId: number; file: File }) =>
        onlineExamsApi.uploadAnswerFile(studentId, examId, v.attemptId, v.file),
    }),
    submit: useMutation({
      mutationFn: (attemptId: number) => onlineExamsApi.submit(studentId, examId, attemptId),
      onSuccess: () => void refresh(),
    }),
  };
}
