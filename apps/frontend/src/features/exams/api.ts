import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page, QueryParams } from "@/lib/api-types";

import type {
  ConsolidatedResults,
  Division,
  DivisionInput,
  Exam,
  ExamGroup,
  ExamGroupInput,
  ExamInput,
  ExamListParams,
  ExamResults,
  ExamStudent,
  ExamSubject,
  ExamSubjectInput,
  GradingScale,
  GradingScaleInput,
  ImportResult,
  Link,
  MarkInput,
  MarksGrid,
  MarksSaveResult,
  Option,
  PrintTemplate,
  PrintTemplateInput,
  RankReport,
  ScheduleRow,
  TemplateKind,
} from "./schemas";

export const examKeys = {
  all: ["exams"] as const,
  lookups: (name: string) => [...examKeys.all, "lookups", name] as const,
  scales: (p: ListParams) => [...examKeys.all, "scales", p] as const,
  divisions: () => [...examKeys.all, "divisions"] as const,
  groups: (p: ListParams) => [...examKeys.all, "groups", p] as const,
  group: (id: number) => [...examKeys.all, "group", id] as const,
  exams: (p: ExamListParams) => [...examKeys.all, "exams", p] as const,
  exam: (id: number) => [...examKeys.all, "exam", id] as const,
  subjects: (id: number, cs?: number | null) =>
    [...examKeys.all, "subjects", id, cs ?? null] as const,
  students: (id: number, cs?: number | null) =>
    [...examKeys.all, "students", id, cs ?? null] as const,
  marks: (examId: number, subjectId: number) =>
    [...examKeys.all, "marks", examId, subjectId] as const,
  results: (examId: number, cs: number) => [...examKeys.all, "results", examId, cs] as const,
  rankReport: (examId: number, cs: number) => [...examKeys.all, "rank-report", examId, cs] as const,
  links: (groupId: number) => [...examKeys.all, "links", groupId] as const,
  consolidated: (groupId: number, cs: number) =>
    [...examKeys.all, "consolidated", groupId, cs] as const,
  schedule: (p: QueryParams) => [...examKeys.all, "schedule", p] as const,
  templates: (kind: TemplateKind) => [...examKeys.all, "templates", kind] as const,
};

const examPath = (id: number, suffix = "") => `/exams/${id}${suffix}`;

export const examsApi = {
  classSections: () => api.get<Option[]>("/exam-lookups/class-sections"),
  subjectOptions: () => api.get<Option[]>("/exam-lookups/subjects"),
  scales: (p: ListParams) => api.get<Page<GradingScale>>("/grading-scales", { query: { ...p } }),
  createScale: (body: GradingScaleInput) => api.post<GradingScale>("/grading-scales", body),
  updateScale: (id: number, body: Partial<GradingScaleInput>) =>
    api.patch<GradingScale>(`/grading-scales/${id}`, body),
  deleteScale: (id: number) => api.delete(`/grading-scales/${id}`),
  divisions: () => api.get<Division[]>("/mark-divisions"),
  createDivision: (body: DivisionInput) => api.post<Division>("/mark-divisions", body),
  updateDivision: (id: number, body: DivisionInput) =>
    api.patch<Division>(`/mark-divisions/${id}`, body),
  deleteDivision: (id: number) => api.delete(`/mark-divisions/${id}`),
  groups: (p: ListParams) => api.get<Page<ExamGroup>>("/exam-groups", { query: { ...p } }),
  group: (id: number) => api.get<ExamGroup>(`/exam-groups/${id}`),
  createGroup: (body: ExamGroupInput) => api.post<ExamGroup>("/exam-groups", body),
  updateGroup: (id: number, body: Partial<ExamGroupInput>) =>
    api.patch<ExamGroup>(`/exam-groups/${id}`, body),
  deleteGroup: (id: number) => api.delete(`/exam-groups/${id}`),
  links: (groupId: number) => api.get<Link[]>(`/exam-groups/${groupId}/links`),
  saveLinks: (groupId: number, links: { exam_id: number; weightage: string }[]) =>
    api.put<Link[]>(`/exam-groups/${groupId}/links`, { links }),
  consolidated: (groupId: number, cs: number) =>
    api.get<ConsolidatedResults>(`/exam-groups/${groupId}/consolidated-results`, {
      query: { class_section_id: cs },
    }),
  exams: (p: ExamListParams) => api.get<Page<Exam>>("/exams", { query: { ...p } }),
  exam: (id: number) => api.get<Exam>(examPath(id)),
  createExam: (body: ExamInput) => api.post<Exam>("/exams", body),
  updateExam: (id: number, body: Partial<ExamInput>) => api.patch<Exam>(examPath(id), body),
  deleteExam: (id: number) => api.delete(examPath(id)),
  publish: (id: number, publish: boolean) =>
    api.post<Exam>(examPath(id, publish ? "/publish" : "/unpublish")),
  subjects: (id: number, cs?: number | null) =>
    api.get<ExamSubject[]>(examPath(id, "/subjects"), {
      query: { class_section_id: cs ?? undefined },
    }),
  createSubject: (id: number, body: ExamSubjectInput) =>
    api.post<ExamSubject>(examPath(id, "/subjects"), body),
  updateSubject: (id: number, sid: number, body: Partial<ExamSubjectInput>) =>
    api.patch<ExamSubject>(examPath(id, `/subjects/${sid}`), body),
  deleteSubject: (id: number, sid: number) => api.delete(examPath(id, `/subjects/${sid}`)),
  schedule: (p: QueryParams) => api.get<ScheduleRow[]>("/exam-schedule", { query: p }),
  students: (id: number, cs?: number | null) =>
    api.get<ExamStudent[]>(examPath(id, "/students"), {
      query: { class_section_id: cs ?? undefined },
    }),
  assignStudents: (id: number, cs: number) =>
    api.post<{ added: number; total: number }>(examPath(id, "/students"), { class_section_id: cs }),
  updateStudent: (
    id: number,
    esid: number,
    body: { exam_roll_no?: string | null; teacher_remark?: string | null },
  ) => api.patch<ExamStudent>(examPath(id, `/students/${esid}`), body),
  removeStudent: (id: number, esid: number) => api.delete(examPath(id, `/students/${esid}`)),
  marks: (id: number, sid: number) => api.get<MarksGrid>(examPath(id, `/subjects/${sid}/marks`)),
  saveMarks: (id: number, sid: number, entries: MarkInput[]) =>
    api.put<MarksSaveResult>(examPath(id, `/subjects/${sid}/marks`), { entries }),
  importMarks: (id: number, sid: number, file: File, dryRun: boolean) =>
    api.upload<ImportResult>(examPath(id, `/subjects/${sid}/marks/import`), file, {
      query: { dry_run: dryRun },
    }),
  results: (id: number, cs: number) =>
    api.get<ExamResults>(examPath(id, "/results"), { query: { class_section_id: cs } }),
  marksReport: (id: number, cs: number) =>
    api.get<ExamResults>(examPath(id, "/marks-report"), { query: { class_section_id: cs } }),
  generateRanks: (id: number, cs: number) =>
    api.post<RankReport>(examPath(id, "/ranks"), { class_section_id: cs }),
  rankReport: (id: number, cs: number) =>
    api.get<RankReport>(examPath(id, "/rank-report"), { query: { class_section_id: cs } }),
  templates: (kind: TemplateKind) =>
    api.get<PrintTemplate[]>("/exam-print-templates", { query: { kind } }),
  createTemplate: (body: PrintTemplateInput) =>
    api.post<PrintTemplate>("/exam-print-templates", body),
  updateTemplate: (id: number, body: Partial<PrintTemplateInput>) =>
    api.patch<PrintTemplate>(`/exam-print-templates/${id}`, body),
  deleteTemplate: (id: number) => api.delete(`/exam-print-templates/${id}`),
};

/** Server CSV (`?format=csv`) saved as a file (name from the server when it sends one). */
export async function downloadExamCsv(path: string, query: QueryParams, fileName: string) {
  const fallback = fileName.endsWith(".csv") ? fileName : `${fileName}.csv`;
  await api.download(path, fallback, { query: { ...query, format: "csv" } });
}

/** PDF download (marksheets, admit cards): binary response saved with the server filename. */
export async function downloadPdf(path: string, query: QueryParams): Promise<void> {
  const fallback = path.split("/").pop() ?? "document.pdf";
  await api.download(path, fallback, { query });
}

// --- Hooks ---------------------------------------------------------------------------------

function useInvalidateExams() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: examKeys.all });
}

export function useExamClassSections() {
  return useQuery({
    queryKey: examKeys.lookups("cs"),
    queryFn: examsApi.classSections,
    staleTime: 300_000,
  });
}

export function useExamSubjectOptions() {
  return useQuery({
    queryKey: examKeys.lookups("subjects"),
    queryFn: examsApi.subjectOptions,
    staleTime: 300_000,
  });
}

export function useGradingScales(p: ListParams = { page: 1, size: 100 }) {
  return useQuery({
    queryKey: examKeys.scales(p),
    queryFn: () => examsApi.scales(p),
    placeholderData: keepPreviousData,
  });
}

export function useScaleMutations() {
  const invalidate = useInvalidateExams();
  return {
    save: useMutation({
      mutationFn: ({ id, body }: { id: number | null; body: GradingScaleInput }) =>
        id === null ? examsApi.createScale(body) : examsApi.updateScale(id, body),
      onSuccess: invalidate,
      meta: { silentError: true },
    }),
    remove: useMutation({ mutationFn: examsApi.deleteScale, onSuccess: invalidate }),
  };
}

export function useDivisions() {
  return useQuery({ queryKey: examKeys.divisions(), queryFn: examsApi.divisions });
}

export function useDivisionMutations() {
  const invalidate = useInvalidateExams();
  return {
    save: useMutation({
      mutationFn: ({ id, body }: { id: number | null; body: DivisionInput }) =>
        id === null ? examsApi.createDivision(body) : examsApi.updateDivision(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: examsApi.deleteDivision, onSuccess: invalidate }),
  };
}

export function useExamGroups(p: ListParams) {
  return useQuery({
    queryKey: examKeys.groups(p),
    queryFn: () => examsApi.groups(p),
    placeholderData: keepPreviousData,
  });
}

export function useExamGroup(id: number) {
  return useQuery({ queryKey: examKeys.group(id), queryFn: () => examsApi.group(id) });
}

export function useGroupMutations() {
  const invalidate = useInvalidateExams();
  return {
    save: useMutation({
      mutationFn: ({ id, body }: { id: number | null; body: ExamGroupInput }) =>
        id === null ? examsApi.createGroup(body) : examsApi.updateGroup(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: examsApi.deleteGroup, onSuccess: invalidate }),
  };
}

export function useExams(p: ExamListParams, enabled = true) {
  return useQuery({
    queryKey: examKeys.exams(p),
    queryFn: () => examsApi.exams(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useExam(id: number) {
  return useQuery({ queryKey: examKeys.exam(id), queryFn: () => examsApi.exam(id) });
}

export function useExamMutations() {
  const invalidate = useInvalidateExams();
  return {
    save: useMutation({
      mutationFn: ({ id, body }: { id: number | null; body: ExamInput }) =>
        id === null ? examsApi.createExam(body) : examsApi.updateExam(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: examsApi.deleteExam, onSuccess: invalidate }),
    publish: useMutation({
      mutationFn: ({ id, publish }: { id: number; publish: boolean }) =>
        examsApi.publish(id, publish),
      onSuccess: invalidate,
    }),
  };
}

export function useLinks(groupId: number) {
  return useQuery({ queryKey: examKeys.links(groupId), queryFn: () => examsApi.links(groupId) });
}

export function useSaveLinks(groupId: number) {
  const invalidate = useInvalidateExams();
  return useMutation({
    mutationFn: (links: { exam_id: number; weightage: string }[]) =>
      examsApi.saveLinks(groupId, links),
    onSuccess: invalidate,
  });
}

export function useConsolidated(groupId: number, cs: number | null) {
  return useQuery({
    queryKey: examKeys.consolidated(groupId, cs ?? 0),
    queryFn: () => examsApi.consolidated(groupId, cs ?? 0),
    enabled: cs !== null,
    retry: false,
  });
}

export function useExamSubjects(examId: number, cs?: number | null) {
  return useQuery({
    queryKey: examKeys.subjects(examId, cs),
    queryFn: () => examsApi.subjects(examId, cs),
  });
}

export function useSubjectMutations(examId: number) {
  const invalidate = useInvalidateExams();
  return {
    create: useMutation({
      mutationFn: (body: ExamSubjectInput) => examsApi.createSubject(examId, body),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: number; body: Partial<ExamSubjectInput> }) =>
        examsApi.updateSubject(examId, id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: number) => examsApi.deleteSubject(examId, id),
      onSuccess: invalidate,
    }),
  };
}

export function useExamSchedule(p: QueryParams, enabled = true) {
  return useQuery({ queryKey: examKeys.schedule(p), queryFn: () => examsApi.schedule(p), enabled });
}

export function useExamStudents(examId: number, cs?: number | null) {
  return useQuery({
    queryKey: examKeys.students(examId, cs),
    queryFn: () => examsApi.students(examId, cs),
    enabled: examId > 0,
  });
}

export function useStudentMutations(examId: number) {
  const invalidate = useInvalidateExams();
  return {
    assign: useMutation({
      mutationFn: (cs: number) => examsApi.assignStudents(examId, cs),
      onSuccess: invalidate,
    }),
    update: useMutation({
      mutationFn: ({
        id,
        body,
      }: {
        id: number;
        body: { exam_roll_no?: string | null; teacher_remark?: string | null };
      }) => examsApi.updateStudent(examId, id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({
      mutationFn: (id: number) => examsApi.removeStudent(examId, id),
      onSuccess: invalidate,
    }),
  };
}

export function useMarksGrid(examId: number, subjectId: number | null) {
  return useQuery({
    queryKey: examKeys.marks(examId, subjectId ?? 0),
    queryFn: () => examsApi.marks(examId, subjectId ?? 0),
    enabled: subjectId !== null,
  });
}

export function useSaveMarks(examId: number, subjectId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (entries: MarkInput[]) => examsApi.saveMarks(examId, subjectId, entries),
    onSuccess: (result) => {
      qc.setQueryData(examKeys.marks(examId, subjectId), result.grid);
      void qc.invalidateQueries({ queryKey: [...examKeys.all, "results"] });
    },
    meta: { silentError: true },
  });
}

export function useImportMarks(examId: number, subjectId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, dryRun }: { file: File; dryRun: boolean }) =>
      examsApi.importMarks(examId, subjectId, file, dryRun),
    onSuccess: (result) => {
      if (!result.dry_run) void qc.invalidateQueries({ queryKey: examKeys.all });
    },
  });
}

export function useExamResults(examId: number | null, cs: number | null, report = false) {
  return useQuery({
    queryKey: [...examKeys.results(examId ?? 0, cs ?? 0), report],
    queryFn: () => (report ? examsApi.marksReport : examsApi.results)(examId ?? 0, cs ?? 0),
    enabled: examId !== null && cs !== null,
  });
}

export function useRankReport(examId: number | null, cs: number | null) {
  return useQuery({
    queryKey: examKeys.rankReport(examId ?? 0, cs ?? 0),
    queryFn: () => examsApi.rankReport(examId ?? 0, cs ?? 0),
    enabled: examId !== null && cs !== null,
  });
}

export function useGenerateRanks() {
  const invalidate = useInvalidateExams();
  return useMutation({
    mutationFn: ({ examId, cs }: { examId: number; cs: number }) =>
      examsApi.generateRanks(examId, cs),
    onSuccess: invalidate,
  });
}

export function useTemplates(kind: TemplateKind) {
  return useQuery({ queryKey: examKeys.templates(kind), queryFn: () => examsApi.templates(kind) });
}

export function useTemplateMutations() {
  const invalidate = useInvalidateExams();
  return {
    save: useMutation({
      mutationFn: ({ id, body }: { id: number | null; body: PrintTemplateInput }) =>
        id === null ? examsApi.createTemplate(body) : examsApi.updateTemplate(id, body),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: examsApi.deleteTemplate, onSuccess: invalidate }),
  };
}
