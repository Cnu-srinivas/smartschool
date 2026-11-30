import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, openFile } from "@/lib/api-client";
import { useMe } from "@/lib/auth/auth-provider";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  Allocation,
  AttendanceEntryInput,
  AttendanceGrid,
  AttendanceReport,
  AttendanceType,
  AttendanceCategory,
  BulkResult,
  DisabledStaffItem,
  HrSettings,
  LeaveBalances,
  LeaveRequest,
  LeaveRequestListParams,
  LeaveType,
  Master,
  PaymentMethod,
  PayrollGenerateResult,
  PayrollPreview,
  PayrollReport,
  Payslip,
  PayslipDetail,
  PayslipListParams,
  SalaryStructure,
  SignedUrl,
  Staff,
  StaffDocument,
  StaffImportReport,
  StaffListItem,
  StaffListParams,
  StaffReportRow,
  TimelineEntry,
  WorkingDays,
  CalcType,
  ComponentKind,
} from "./schemas";

/* ------------------------------------ Keys ------------------------------------ */

export const hrKeys = {
  all: ["hr"] as const,
  settings: () => [...hrKeys.all, "settings"] as const,
  masters: (kind: MasterKind) => [...hrKeys.all, kind] as const,
  mastersList: (kind: MasterKind, params: ListParams) => [...hrKeys.masters(kind), params] as const,
  staff: () => [...hrKeys.all, "staff"] as const,
  staffList: (params: StaffListParams) => [...hrKeys.staff(), "list", params] as const,
  disabledList: (params: ListParams) => [...hrKeys.staff(), "disabled", params] as const,
  staffDetail: (id: number) => [...hrKeys.staff(), "detail", id] as const,
  documents: (id: number) => [...hrKeys.staff(), "documents", id] as const,
  timeline: (id: number) => [...hrKeys.staff(), "timeline", id] as const,
  structure: (id: number) => [...hrKeys.staff(), "structure", id] as const,
  attendanceTypes: () => [...hrKeys.all, "attendance-types"] as const,
  attendance: () => [...hrKeys.all, "attendance"] as const,
  leaveTypes: () => [...hrKeys.all, "leave-types"] as const,
  allocations: () => [...hrKeys.all, "allocations"] as const,
  leave: () => [...hrKeys.all, "leave"] as const,
  payroll: () => [...hrKeys.all, "payroll"] as const,
  reports: () => [...hrKeys.all, "reports"] as const,
};

export type MasterKind = "departments" | "designations";

/* ---------------------------------- Fetchers ---------------------------------- */

export interface StaffAccountCreate {
  username: string;
  password: string;
  role_id: number;
  must_change_password: boolean;
}

export const hrApi = {
  settings: () => api.get<HrSettings>("/hr/settings"),
  updateSettings: (body: Partial<HrSettings>) => api.put<HrSettings>("/hr/settings", body),

  masters: (kind: MasterKind, params: ListParams & { is_active?: boolean }) =>
    api.get<Page<Master>>(`/${kind}`, { query: { ...params } }),
  createMaster: (kind: MasterKind, body: { name: string; is_active: boolean }) =>
    api.post<Master>(`/${kind}`, body),
  updateMaster: (kind: MasterKind, id: number, body: { name?: string; is_active?: boolean }) =>
    api.patch<Master>(`/${kind}/${id}`, body),
  deleteMaster: (kind: MasterKind, id: number) => api.delete(`/${kind}/${id}`),

  staff: (params: StaffListParams) =>
    api.get<Page<StaffListItem>>("/staff", { query: { ...params } }),
  disabledStaff: (params: ListParams) =>
    api.get<Page<DisabledStaffItem>>("/staff/disabled", { query: { ...params } }),
  staffDetail: (id: number) => api.get<Staff>(`/staff/${id}`),
  myProfile: () => api.get<Staff>("/staff/me"),
  createStaff: (body: Record<string, unknown>) => api.post<Staff>("/staff", body),
  updateStaff: (id: number, body: Record<string, unknown>) =>
    api.patch<Staff>(`/staff/${id}`, body),
  deleteStaff: (id: number) => api.delete(`/staff/${id}`),
  disableStaff: (id: number, body: { reason: string; effective_date: string }) =>
    api.post<Staff>(`/staff/${id}/disable`, body),
  enableStaff: (id: number, body: { reason?: string | null }) =>
    api.post<Staff>(`/staff/${id}/enable`, body),
  createAccount: (id: number, body: StaffAccountCreate) =>
    api.post<Staff>(`/staff/${id}/login-account`, body),
  updateAccount: (id: number, body: { role_id?: number; is_active?: boolean }) =>
    api.patch<Staff>(`/staff/${id}/login-account`, body),
  uploadPhoto: (id: number, file: File) => api.upload<Staff>(`/staff/${id}/photo`, file),
  photoUrl: (id: number) => api.get<SignedUrl>(`/staff/${id}/photo-url`),
  documents: (id: number) => api.get<StaffDocument[]>(`/staff/${id}/documents`),
  addDocument: (id: number, title: string, file: File) =>
    api.upload<StaffDocument>(`/staff/${id}/documents`, file, { fields: { title } }),
  documentUrl: (id: number, docId: number) =>
    api.get<SignedUrl>(`/staff/${id}/documents/${docId}/url`),
  deleteDocument: (id: number, docId: number) => api.delete(`/staff/${id}/documents/${docId}`),
  timeline: (id: number) => api.get<TimelineEntry[]>(`/staff/${id}/timeline`),
  addTimeline: (
    id: number,
    body: { title: string; entry_date: string; description: string; visible_to_staff: boolean },
    file: File | null,
  ) => {
    const form = new FormData();
    form.append("title", body.title);
    form.append("entry_date", body.entry_date);
    if (body.description) form.append("description", body.description);
    form.append("visible_to_staff", String(body.visible_to_staff));
    if (file) form.append("file", file);
    return api.post<TimelineEntry>(`/staff/${id}/timeline`, form);
  },
  deleteTimeline: (id: number, entryId: number) => api.delete(`/staff/${id}/timeline/${entryId}`),
  timelineFileUrl: (id: number, entryId: number) =>
    api.get<SignedUrl>(`/staff/${id}/timeline/${entryId}/file-url`),
  importStaff: (file: File, dryRun: boolean) =>
    api.upload<StaffImportReport>("/staff/import", file, { fields: { dry_run: String(dryRun) } }),
  importTemplate: () => api.download("/staff/import/template", "staff-import-template.csv"),

  attendanceTypes: () => api.get<AttendanceType[]>("/staff-attendance-types"),
  createAttendanceType: (body: {
    name: string;
    code: string;
    category: AttendanceCategory;
    sort_order: number;
  }) => api.post<AttendanceType>("/staff-attendance-types", body),
  updateAttendanceType: (id: number, body: Partial<AttendanceType>) =>
    api.patch<AttendanceType>(`/staff-attendance-types/${id}`, body),
  attendanceGrid: (params: { date: string; department_id?: number; role_id?: number }) =>
    api.get<AttendanceGrid>("/staff-attendance", { query: { ...params } }),
  saveAttendance: (body: { date: string; entries: AttendanceEntryInput[] }) =>
    api.put<{ created: number; updated: number }>("/staff-attendance", body),
  attendanceReport: (params: {
    year: number;
    month: number;
    department_id?: number;
    staff_id?: number;
  }) => api.get<AttendanceReport>("/staff-attendance/report", { query: { ...params } }),

  /** CSV exports: the server file (name from Content-Disposition) is saved directly. */
  attendanceReportCsv: (params: { year: number; month: number; department_id?: number }) =>
    api.download(
      "/staff-attendance/report",
      `staff-attendance-${params.year}-${params.month}.csv`,
      {
        query: { ...params, format: "csv" },
      },
    ),
  staffReportCsv: (params: Record<string, string | number | undefined>) =>
    api.download("/hr/reports/staff", "staff-report.csv", { query: { ...params, format: "csv" } }),
  payrollReportCsv: (params: { year: number; month?: number; department_id?: number }) =>
    api.download("/hr/reports/payroll", "payroll-report.csv", {
      query: { ...params, format: "csv" },
    }),

  leaveTypes: (activeOnly = false) =>
    api.get<LeaveType[]>("/leave-types", { query: { active_only: activeOnly || undefined } }),
  createLeaveType: (body: Omit<LeaveType, "id">) => api.post<LeaveType>("/leave-types", body),
  updateLeaveType: (id: number, body: Partial<LeaveType>) =>
    api.patch<LeaveType>(`/leave-types/${id}`, body),
  deleteLeaveType: (id: number) => api.delete(`/leave-types/${id}`),
  allocations: (params: { staff_id?: number; role_id?: number }) =>
    api.get<Allocation[]>("/leave-allocations", { query: { ...params } }),
  setAllocations: (body: {
    staff_id?: number;
    role_id?: number;
    items: { leave_type_id: number; days: string }[];
  }) => api.put<Allocation[]>("/leave-allocations", body),
  myBalances: () => api.get<LeaveBalances>("/leave-balances/mine"),
  balances: (staffId: number) =>
    api.get<LeaveBalances>("/leave-balances", { query: { staff_id: staffId } }),
  workingDays: (start: string, end: string) =>
    api.get<WorkingDays>("/leave-requests/working-days", {
      query: { start_date: start, end_date: end },
    }),
  myRequests: (params: ListParams) =>
    api.get<Page<LeaveRequest>>("/leave-requests/mine", { query: { ...params } }),
  applyLeave: (body: {
    leave_type_id: number;
    start_date: string;
    end_date: string;
    reason?: string;
  }) => api.post<LeaveRequest>("/leave-requests/mine", body),
  cancelMine: (id: number) => api.post<LeaveRequest>(`/leave-requests/mine/${id}/cancel`),
  requests: (params: LeaveRequestListParams) =>
    api.get<Page<LeaveRequest>>("/leave-requests", { query: { ...params } }),
  createRequestFor: (body: {
    staff_id: number;
    leave_type_id: number;
    start_date: string;
    end_date: string;
    reason?: string;
  }) => api.post<LeaveRequest>("/leave-requests", body),
  approve: (id: number, note: string) =>
    api.post<LeaveRequest>(`/leave-requests/${id}/approve`, { note: note || null }),
  reject: (id: number, note: string) =>
    api.post<LeaveRequest>(`/leave-requests/${id}/reject`, { note: note || null }),
  deleteRequest: (id: number) => api.delete(`/leave-requests/${id}`),

  structure: (staffId: number) => api.get<SalaryStructure>(`/staff/${staffId}/salary-structure`),
  setStructure: (
    staffId: number,
    body: {
      basic_salary: string;
      components: { name: string; kind: ComponentKind; calc_type: CalcType; value: string }[];
    },
  ) => api.put<SalaryStructure>(`/staff/${staffId}/salary-structure`, body),
  preview: (body: { year: number; month: number; department_id?: number; staff_ids?: number[] }) =>
    api.post<PayrollPreview>("/payroll/preview", body),
  generate: (body: {
    year: number;
    month: number;
    staff_ids: number[];
    regenerate_drafts: boolean;
  }) => api.post<PayrollGenerateResult>("/payroll/generate", body),
  payslips: (params: PayslipListParams) =>
    api.get<Page<Payslip>>("/payslips", { query: { ...params } }),
  myPayslips: (params: ListParams) =>
    api.get<Page<Payslip>>("/payslips/mine", { query: { ...params } }),
  payslip: (id: number) => api.get<PayslipDetail>(`/payslips/${id}`),
  finalize: (id: number) => api.post<PayslipDetail>(`/payslips/${id}/finalize`),
  bulkFinalize: (ids: number[]) => api.post<BulkResult>("/payslips/bulk-finalize", { ids }),
  pay: (
    id: number,
    body: { payment_method: PaymentMethod; paid_on: string; reference?: string; note?: string },
  ) => api.post<PayslipDetail>(`/payslips/${id}/pay`, body),
  revert: (id: number) => api.post<PayslipDetail>(`/payslips/${id}/revert`),
  deletePayslip: (id: number) => api.delete(`/payslips/${id}`),
  pdfLink: (id: number) => api.get<SignedUrl>(`/payslips/${id}/pdf-link`),
  /** Opens the payslip PDF (fetched with the bearer token) in a new tab. */
  openPayslipPdf: (id: number) => openFile(`/payslips/${id}/pdf`),

  staffReport: (params: Record<string, string | number | undefined>) =>
    api.get<{ total: number; rows: StaffReportRow[] }>("/hr/reports/staff", { query: params }),
  payrollReport: (params: { year: number; month?: number; department_id?: number }) =>
    api.get<PayrollReport>("/hr/reports/payroll", { query: { ...params } }),
};

/** Opens a short-lived signed URL (file or PDF) in a new tab. */
export async function openSignedUrl(fetchUrl: () => Promise<SignedUrl>): Promise<void> {
  const { url } = await fetchUrl();
  window.open(url, "_blank", "noopener,noreferrer");
}

/* ----------------------------------- Hooks ----------------------------------- */

function useInvalidate() {
  const qc = useQueryClient();
  return (...keys: (readonly unknown[])[]) =>
    Promise.all(keys.map((queryKey) => qc.invalidateQueries({ queryKey })));
}

export function useHrSettings() {
  return useQuery({ queryKey: hrKeys.settings(), queryFn: hrApi.settings, staleTime: 60_000 });
}

export function useUpdateHrSettings() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: hrApi.updateSettings,
    onSuccess: () => invalidate(hrKeys.settings(), hrKeys.leave(), hrKeys.payroll()),
  });
}

export function useMasters(kind: MasterKind, params: ListParams & { is_active?: boolean }) {
  return useQuery({
    queryKey: hrKeys.mastersList(kind, params),
    queryFn: () => hrApi.masters(kind, params),
    placeholderData: keepPreviousData,
  });
}

/** All active departments/designations for selects (max 200). */
export function useMasterOptions(kind: MasterKind, enabled = true) {
  return useQuery({
    queryKey: hrKeys.mastersList(kind, { size: 200, is_active: true } as ListParams),
    queryFn: () => hrApi.masters(kind, { size: 200, is_active: true, sort: "name" }),
    select: (page) => page.items,
    enabled,
    staleTime: 60_000,
  });
}

export function useSaveMaster(kind: MasterKind) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: number | null;
      body: { name: string; is_active: boolean };
    }) => (id === null ? hrApi.createMaster(kind, body) : hrApi.updateMaster(kind, id, body)),
    onSuccess: () => invalidate(hrKeys.masters(kind)),
  });
}

export function useDeleteMaster(kind: MasterKind) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: number) => hrApi.deleteMaster(kind, id),
    onSuccess: () => invalidate(hrKeys.masters(kind)),
  });
}

export function useStaffList(params: StaffListParams) {
  return useQuery({
    queryKey: hrKeys.staffList(params),
    queryFn: () => hrApi.staff(params),
    placeholderData: keepPreviousData,
  });
}

export function useDisabledStaff(params: ListParams) {
  return useQuery({
    queryKey: hrKeys.disabledList(params),
    queryFn: () => hrApi.disabledStaff(params),
    placeholderData: keepPreviousData,
  });
}

export function useStaff(id: number, enabled = true) {
  return useQuery({
    queryKey: hrKeys.staffDetail(id),
    queryFn: () => hrApi.staffDetail(id),
    enabled,
  });
}

/** Any mutation on one staff record: refresh lists and the detail. */
export function useStaffMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => invalidate(hrKeys.staff()),
  });
}

/** The signed-in user's own staff id (null when the account has no staff record). */
export function useMyStaffId(): number | null {
  return useMe().staff_id;
}

export function useStaffDocuments(id: number, enabled = true) {
  return useQuery({
    queryKey: hrKeys.documents(id),
    queryFn: () => hrApi.documents(id),
    enabled,
  });
}

export function useStaffTimeline(id: number, enabled = true) {
  return useQuery({ queryKey: hrKeys.timeline(id), queryFn: () => hrApi.timeline(id), enabled });
}

export function useAttendanceTypes(enabled = true) {
  return useQuery({
    queryKey: hrKeys.attendanceTypes(),
    queryFn: hrApi.attendanceTypes,
    enabled,
  });
}

export function useAttendanceGrid(params: {
  date: string;
  department_id?: number;
  role_id?: number;
}) {
  return useQuery({
    queryKey: [...hrKeys.attendance(), "grid", params],
    queryFn: () => hrApi.attendanceGrid(params),
    enabled: Boolean(params.date),
  });
}

export function useAttendanceReport(
  params: { year: number; month: number; department_id?: number; staff_id?: number },
  enabled = true,
) {
  return useQuery({
    queryKey: [...hrKeys.attendance(), "report", params],
    queryFn: () => hrApi.attendanceReport(params),
    enabled,
  });
}

export function useLeaveTypes(activeOnly = false, enabled = true) {
  return useQuery({
    queryKey: [...hrKeys.leaveTypes(), activeOnly],
    queryFn: () => hrApi.leaveTypes(activeOnly),
    enabled,
  });
}

export function useAllocations(params: { staff_id?: number; role_id?: number }) {
  return useQuery({
    queryKey: [...hrKeys.allocations(), params],
    queryFn: () => hrApi.allocations(params),
    enabled: Boolean(params.staff_id ?? params.role_id),
  });
}

export function useMyBalances(enabled = true) {
  return useQuery({
    queryKey: [...hrKeys.leave(), "balances", "mine"],
    queryFn: hrApi.myBalances,
    enabled,
  });
}

export function useBalances(staffId: number, enabled = true) {
  return useQuery({
    queryKey: [...hrKeys.leave(), "balances", staffId],
    queryFn: () => hrApi.balances(staffId),
    enabled,
  });
}

export function useWorkingDays(start: string, end: string) {
  return useQuery({
    queryKey: [...hrKeys.leave(), "working-days", start, end],
    queryFn: () => hrApi.workingDays(start, end),
    enabled: Boolean(start && end && end >= start),
    staleTime: 60_000,
  });
}

export function useMyRequests(params: ListParams) {
  return useQuery({
    queryKey: [...hrKeys.leave(), "mine", params],
    queryFn: () => hrApi.myRequests(params),
    placeholderData: keepPreviousData,
  });
}

export function useLeaveRequests(params: LeaveRequestListParams, enabled = true) {
  return useQuery({
    queryKey: [...hrKeys.leave(), "list", params],
    queryFn: () => hrApi.requests(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** Leave mutations refresh requests, balances and the attendance grid (on-leave flags). */
export function useLeaveMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => invalidate(hrKeys.leave(), hrKeys.attendance(), hrKeys.leaveTypes()),
  });
}

export function useSalaryStructure(staffId: number, enabled = true) {
  return useQuery({
    queryKey: hrKeys.structure(staffId),
    queryFn: () => hrApi.structure(staffId),
    enabled,
  });
}

export function usePayslips(params: PayslipListParams, enabled = true) {
  return useQuery({
    queryKey: [...hrKeys.payroll(), "payslips", params],
    queryFn: () => hrApi.payslips(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function usePayslip(id: number) {
  return useQuery({
    queryKey: [...hrKeys.payroll(), "payslip", id],
    queryFn: () => hrApi.payslip(id),
  });
}

/** Generic HR mutation: failures toast automatically; refreshes every HR query. */
export function useHrMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: fn, onSuccess: () => invalidate(hrKeys.all) });
}

/** Payroll mutations refresh payslips, previews and reports. */
export function usePayrollMutation<TArgs, TResult>(fn: (args: TArgs) => Promise<TResult>) {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => invalidate(hrKeys.payroll(), hrKeys.reports(), hrKeys.staff()),
  });
}
