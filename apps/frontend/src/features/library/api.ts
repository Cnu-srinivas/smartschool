import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  Book,
  BookCopy,
  BookDetail,
  BookImportReport,
  BookListParams,
  CatalogBook,
  CopyLookup,
  Fine,
  FineListParams,
  InventoryReportRow,
  LibraryReportParams,
  Loan,
  LoanListParams,
  LoanReportKind,
  LoanReportRow,
  Member,
  MemberDetail,
  MemberListParams,
  MemberType,
  Policy,
  PortalFine,
  PortalLoan,
  PortalSummary,
  StaffCandidate,
  StudentCandidate,
} from "./schemas";

/* ------------------------------------ Keys ------------------------------------ */

export const libraryKeys = {
  all: ["library"] as const,
  books: () => [...libraryKeys.all, "books"] as const,
  bookList: (params: BookListParams) => [...libraryKeys.books(), "list", params] as const,
  book: (id: number) => [...libraryKeys.books(), "detail", id] as const,
  subjects: () => [...libraryKeys.books(), "subjects"] as const,
  members: () => [...libraryKeys.all, "members"] as const,
  memberList: (scope: string, params: MemberListParams) =>
    [...libraryKeys.members(), scope, params] as const,
  member: (id: number) => [...libraryKeys.members(), "detail", id] as const,
  candidates: (kind: MemberType, params: object) =>
    [...libraryKeys.members(), "candidates", kind, params] as const,
  policies: () => [...libraryKeys.all, "policies"] as const,
  loans: () => [...libraryKeys.all, "loans"] as const,
  loanList: (params: LoanListParams) => [...libraryKeys.loans(), params] as const,
  fines: () => [...libraryKeys.all, "fines"] as const,
  fineList: (params: FineListParams) => [...libraryKeys.fines(), params] as const,
  reports: (kind: string, params: object) => [...libraryKeys.all, "reports", kind, params] as const,
  portal: (studentId: number | null) => [...libraryKeys.all, "portal", studentId] as const,
};

/* ---------------------------------- Fetchers ---------------------------------- */

export const libraryApi = {
  books: (params: BookListParams) =>
    api.get<Page<Book>>("/library/books", { query: { ...params } }),
  book: (id: number) => api.get<BookDetail>(`/library/books/${id}`),
  subjects: () => api.get<string[]>("/library/books/subjects"),
  createBook: (body: Record<string, unknown>) => api.post<BookDetail>("/library/books", body),
  updateBook: (id: number, body: Record<string, unknown>) =>
    api.patch<BookDetail>(`/library/books/${id}`, body),
  deleteBook: (id: number) => api.delete(`/library/books/${id}`),
  addCopies: (bookId: number, body: Record<string, unknown>) =>
    api.post<BookCopy[]>(`/library/books/${bookId}/copies`, body),
  updateCopy: (id: number, body: Record<string, unknown>) =>
    api.patch<BookCopy>(`/library/copies/${id}`, body),
  deleteCopy: (id: number) => api.delete(`/library/copies/${id}`),
  lookupCopy: (code: string) => api.get<CopyLookup>("/library/copies/lookup", { query: { code } }),
  importBooks: (file: File, dryRun: boolean) =>
    api.upload<BookImportReport>("/library/books/import", file, {
      fields: { dry_run: String(dryRun) },
    }),
  importTemplate: () => api.download("/library/books/import/template", "library-book-import.csv"),

  policies: () => api.get<Policy[]>("/library/policies"),
  updatePolicy: (type: MemberType, body: Record<string, unknown>) =>
    api.put<Policy>(`/library/policies/${type}`, body),

  members: (params: MemberListParams) =>
    api.get<Page<Member>>("/library/members", { query: { ...params } }),
  studentMembers: (params: MemberListParams) =>
    api.get<Page<Member>>("/library/members/students", { query: { ...params } }),
  staffMembers: (params: MemberListParams) =>
    api.get<Page<Member>>("/library/members/staff", { query: { ...params } }),
  member: (id: number) => api.get<MemberDetail>(`/library/members/${id}`),
  studentCandidates: (params: ListParams & { class_section_id?: number }) =>
    api.get<Page<StudentCandidate>>("/library/members/student-candidates", {
      query: { ...params },
    }),
  staffCandidates: (params: ListParams) =>
    api.get<Page<StaffCandidate>>("/library/members/staff-candidates", { query: { ...params } }),
  addStudentMember: (body: { student_id: number; card_no: string | null }) =>
    api.post<Member>("/library/members/students", body),
  addStaffMember: (body: { staff_id: number; card_no: string | null }) =>
    api.post<Member>("/library/members/staff", body),
  updateMember: (id: number, body: Record<string, unknown>) =>
    api.patch<Member>(`/library/members/${id}`, body),
  surrenderMember: (id: number) => api.delete(`/library/members/${id}`),

  loans: (params: LoanListParams) =>
    api.get<Page<Loan>>("/library/loans", { query: { ...params } }),
  issue: (body: Record<string, unknown>) => api.post<Loan>("/library/loans", body),
  returnLoan: (id: number, body: Record<string, unknown>) =>
    api.post<Loan>(`/library/loans/${id}/return`, body),
  renewLoan: (id: number, body: Record<string, unknown> = {}) =>
    api.post<Loan>(`/library/loans/${id}/renew`, body),
  lostLoan: (id: number, body: Record<string, unknown>) =>
    api.post<Loan>(`/library/loans/${id}/lost`, body),

  fines: (params: FineListParams) =>
    api.get<Page<Fine>>("/library/fines", { query: { ...params } }),
  payFine: (id: number, body: Record<string, unknown> = {}) =>
    api.post<Fine>(`/library/fines/${id}/pay`, body),
  waiveFine: (id: number, reason: string) =>
    api.post<Fine>(`/library/fines/${id}/waive`, { reason }),

  loanReport: (kind: LoanReportKind, params: LibraryReportParams) =>
    api.get<Page<LoanReportRow>>(`/library/reports/${kind}`, { query: { ...params } }),
  loanReportCsv: (kind: LoanReportKind, params: LibraryReportParams) =>
    api.download(`/library/reports/${kind}`, `library-${kind}-report.csv`, {
      query: { ...params, page: undefined, size: undefined, format: "csv" },
    }),
  inventoryReport: (params: LibraryReportParams) =>
    api.get<Page<InventoryReportRow>>("/library/reports/inventory", { query: { ...params } }),
  inventoryReportCsv: (params: LibraryReportParams) =>
    api.download("/library/reports/inventory", "library-inventory-report.csv", {
      query: { ...params, page: undefined, size: undefined, format: "csv" },
    }),

  portalSummary: (studentId: number) =>
    api.get<PortalSummary>(`/portal/library/students/${studentId}/summary`),
  portalLoans: (studentId: number, params: ListParams & { scope: "current" | "all" }) =>
    api.get<Page<PortalLoan>>(`/portal/library/students/${studentId}/loans`, {
      query: { ...params },
    }),
  portalFines: (studentId: number, params: ListParams) =>
    api.get<Page<PortalFine>>(`/portal/library/students/${studentId}/fines`, {
      query: { ...params },
    }),
  catalog: (params: ListParams & { subject?: string; available_only?: boolean }) =>
    api.get<Page<CatalogBook>>("/portal/library/catalog", { query: { ...params } }),
};

/* ----------------------------------- Hooks ----------------------------------- */

export function useBooks(params: BookListParams) {
  return useQuery({
    queryKey: libraryKeys.bookList(params),
    queryFn: () => libraryApi.books(params),
    placeholderData: keepPreviousData,
  });
}

export function useBook(id: number) {
  return useQuery({ queryKey: libraryKeys.book(id), queryFn: () => libraryApi.book(id) });
}

export function useSubjects(enabled = true) {
  return useQuery({
    queryKey: libraryKeys.subjects(),
    queryFn: libraryApi.subjects,
    staleTime: 60_000,
    enabled,
  });
}

export function usePolicies(enabled = true) {
  return useQuery({ queryKey: libraryKeys.policies(), queryFn: libraryApi.policies, enabled });
}

export function useMembers(scope: "all" | MemberType, params: MemberListParams) {
  return useQuery({
    queryKey: libraryKeys.memberList(scope, params),
    queryFn: () =>
      scope === "student"
        ? libraryApi.studentMembers(params)
        : scope === "staff"
          ? libraryApi.staffMembers(params)
          : libraryApi.members(params),
    placeholderData: keepPreviousData,
  });
}

export function useMember(id: number) {
  return useQuery({ queryKey: libraryKeys.member(id), queryFn: () => libraryApi.member(id) });
}

export function useStudentCandidates(params: ListParams & { class_section_id?: number }) {
  return useQuery({
    queryKey: libraryKeys.candidates("student", params),
    queryFn: () => libraryApi.studentCandidates(params),
    placeholderData: keepPreviousData,
  });
}

export function useStaffCandidates(params: ListParams) {
  return useQuery({
    queryKey: libraryKeys.candidates("staff", params),
    queryFn: () => libraryApi.staffCandidates(params),
    placeholderData: keepPreviousData,
  });
}

export function useLoans(params: LoanListParams, enabled = true) {
  return useQuery({
    queryKey: libraryKeys.loanList(params),
    queryFn: () => libraryApi.loans(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useFines(params: FineListParams, enabled = true) {
  return useQuery({
    queryKey: libraryKeys.fineList(params),
    queryFn: () => libraryApi.fines(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useLoanReport(kind: LoanReportKind, params: LibraryReportParams) {
  return useQuery({
    queryKey: libraryKeys.reports(kind, params),
    queryFn: () => libraryApi.loanReport(kind, params),
    placeholderData: keepPreviousData,
  });
}

export function useInventoryReport(params: LibraryReportParams) {
  return useQuery({
    queryKey: libraryKeys.reports("inventory", params),
    queryFn: () => libraryApi.inventoryReport(params),
    placeholderData: keepPreviousData,
  });
}

/** Any library mutation: refreshes every library query (books, members, loans, fines...). */
export function useLibraryMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: libraryKeys.all }),
  });
}

/* ---------------------------------- Portal ---------------------------------- */

export function usePortalLibrarySummary(studentId: number) {
  return useQuery({
    queryKey: [...libraryKeys.portal(studentId), "summary"],
    queryFn: () => libraryApi.portalSummary(studentId),
  });
}

export function usePortalLoans(studentId: number, scope: "current" | "all", page: number) {
  return useQuery({
    queryKey: [...libraryKeys.portal(studentId), "loans", scope, page],
    queryFn: () => libraryApi.portalLoans(studentId, { scope, page, size: 10 }),
    placeholderData: keepPreviousData,
  });
}

export function usePortalFines(studentId: number, page: number) {
  return useQuery({
    queryKey: [...libraryKeys.portal(studentId), "fines", page],
    queryFn: () => libraryApi.portalFines(studentId, { page, size: 10 }),
    placeholderData: keepPreviousData,
  });
}

export function useCatalog(params: ListParams & { available_only?: boolean }) {
  return useQuery({
    queryKey: [...libraryKeys.portal(null), "catalog", params],
    queryFn: () => libraryApi.catalog(params),
    placeholderData: keepPreviousData,
  });
}
