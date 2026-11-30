import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page, QueryParams } from "@/lib/api-types";

import type {
  AttendanceSettings,
  AttendanceType,
  AttendanceTypeInput,
  ClassSectionOption,
  ClassSectionSetting,
  DailySummaryReport,
  Device,
  DeviceInput,
  DeviceWithSecret,
  Holiday,
  LeaveCreateInput,
  LeaveListParams,
  LeaveRequest,
  MonthlyRegister,
  PeriodSummaryReport,
  PunchLog,
  Sheet,
  SheetQuery,
  SheetSaveInput,
  SheetSaveResult,
  StudentSummaryReport,
} from "./schemas";

export const attendanceKeys = {
  all: ["attendance"] as const,
  settings: () => [...attendanceKeys.all, "settings"] as const,
  classSections: () => [...attendanceKeys.all, "class-sections"] as const,
  sectionSettings: () => [...attendanceKeys.all, "section-settings"] as const,
  types: () => [...attendanceKeys.all, "types"] as const,
  holidays: (params: ListParams) => [...attendanceKeys.all, "holidays", params] as const,
  sheet: (q: SheetQuery) => [...attendanceKeys.all, "sheet", q] as const,
  byDate: (q: SheetQuery) => [...attendanceKeys.all, "by-date", q] as const,
  leaves: () => [...attendanceKeys.all, "leaves"] as const,
  leaveList: (p: LeaveListParams) => [...attendanceKeys.leaves(), p] as const,
  devices: (p: ListParams) => [...attendanceKeys.all, "devices", p] as const,
  punches: (p: QueryParams) => [...attendanceKeys.all, "punches", p] as const,
  report: (name: string, p: QueryParams) => [...attendanceKeys.all, "report", name, p] as const,
};

export const attendanceApi = {
  settings: () => api.get<AttendanceSettings>("/attendance/settings"),
  updateSettings: (body: Partial<Omit<AttendanceSettings, "attendance_mode">>) =>
    api.patch<AttendanceSettings>("/attendance/settings", body),
  classSections: () => api.get<ClassSectionOption[]>("/attendance/class-sections"),
  subjects: () => api.get<ClassSectionOption[]>("/attendance/subjects"),
  sectionSettings: () => api.get<ClassSectionSetting[]>("/attendance/class-section-settings"),
  updateSectionSetting: (
    id: number,
    body: { cutoff_time: string | null; late_after: string | null },
  ) => api.put<ClassSectionSetting>(`/attendance/class-section-settings/${id}`, body),
  types: () => api.get<AttendanceType[]>("/attendance/types"),
  createType: (body: AttendanceTypeInput) => api.post<AttendanceType>("/attendance/types", body),
  updateType: (id: number, body: Partial<AttendanceTypeInput>) =>
    api.patch<AttendanceType>(`/attendance/types/${id}`, body),
  deleteType: (id: number) => api.delete(`/attendance/types/${id}`),
  holidays: (params: ListParams) =>
    api.get<Page<Holiday>>("/attendance/holidays", { query: { ...params } }),
  createHoliday: (body: { date: string; name: string; class_section_id: number | null }) =>
    api.post<Holiday>("/attendance/holidays", body),
  deleteHoliday: (id: number) => api.delete(`/attendance/holidays/${id}`),
  sheet: (q: SheetQuery) => api.get<Sheet>("/attendance/sheet", { query: { ...q } }),
  saveSheet: (body: SheetSaveInput) => api.put<SheetSaveResult>("/attendance/sheet", body),
  byDate: (q: SheetQuery) => api.get<Sheet>("/attendance/by-date", { query: { ...q } }),
  leaves: (p: LeaveListParams) =>
    api.get<Page<LeaveRequest>>("/attendance/leave-requests", { query: { ...p } }),
  createLeave: (body: LeaveCreateInput) =>
    api.post<LeaveRequest>("/attendance/leave-requests", body),
  approveLeave: (id: number, note: string | null) =>
    api.post<LeaveRequest>(`/attendance/leave-requests/${id}/approve`, { note }),
  rejectLeave: (id: number, note: string | null) =>
    api.post<LeaveRequest>(`/attendance/leave-requests/${id}/reject`, { note }),
  deleteLeave: (id: number) => api.delete(`/attendance/leave-requests/${id}`),
  devices: (p: ListParams) => api.get<Page<Device>>("/attendance/devices", { query: { ...p } }),
  createDevice: (body: DeviceInput) => api.post<DeviceWithSecret>("/attendance/devices", body),
  updateDevice: (id: number, body: DeviceInput) =>
    api.patch<Device>(`/attendance/devices/${id}`, body),
  rotateSecret: (id: number) =>
    api.post<DeviceWithSecret>(`/attendance/devices/${id}/rotate-secret`),
  deleteDevice: (id: number) => api.delete(`/attendance/devices/${id}`),
  punches: (p: QueryParams) => api.get<Page<PunchLog>>("/attendance/biometric-log", { query: p }),
  monthlyRegister: (p: QueryParams) =>
    api.get<MonthlyRegister>("/attendance/reports/monthly-register", { query: p }),
  studentSummary: (p: QueryParams) =>
    api.get<StudentSummaryReport>("/attendance/reports/student-summary", { query: p }),
  dailySummary: (p: QueryParams) =>
    api.get<DailySummaryReport>("/attendance/reports/daily-summary", { query: p }),
  periodSummary: (p: QueryParams) =>
    api.get<PeriodSummaryReport>("/attendance/reports/period-summary", { query: p }),
};

/** Server-generated CSV export of any report/by-date endpoint (`?format=csv`). */
export async function downloadServerCsv(path: string, query: QueryParams, fileName: string) {
  const fallback = fileName.endsWith(".csv") ? fileName : `${fileName}.csv`;
  await api.download(path, fallback, { query: { ...query, format: "csv" } });
}

export function useAttendanceSettings() {
  return useQuery({
    queryKey: attendanceKeys.settings(),
    queryFn: attendanceApi.settings,
    staleTime: 60_000,
  });
}

export function useUpdateAttendanceSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: attendanceApi.updateSettings,
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.settings() }),
  });
}

export function useAttendanceClassSections() {
  return useQuery({
    queryKey: attendanceKeys.classSections(),
    queryFn: attendanceApi.classSections,
    staleTime: 5 * 60_000,
  });
}

export function useAttendanceSubjects(enabled = true) {
  return useQuery({
    queryKey: [...attendanceKeys.all, "subjects"],
    queryFn: attendanceApi.subjects,
    staleTime: 5 * 60_000,
    enabled,
  });
}

export function useSectionSettings(enabled = true) {
  return useQuery({
    queryKey: attendanceKeys.sectionSettings(),
    queryFn: attendanceApi.sectionSettings,
    enabled,
  });
}

export function useUpdateSectionSetting() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({
      id,
      body,
    }: {
      id: number;
      body: { cutoff_time: string | null; late_after: string | null };
    }) => attendanceApi.updateSectionSetting(id, body),
    onSuccess: () => qc.invalidateQueries({ queryKey: attendanceKeys.sectionSettings() }),
  });
}

export function useAttendanceTypes() {
  return useQuery({
    queryKey: attendanceKeys.types(),
    queryFn: attendanceApi.types,
    staleTime: 60_000,
  });
}

function useInvalidate(key: readonly unknown[]) {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: key });
}

export function useSaveAttendanceType() {
  const invalidate = useInvalidate(attendanceKeys.types());
  return useMutation({
    mutationFn: ({ id, body }: { id: number | null; body: AttendanceTypeInput }) =>
      id === null ? attendanceApi.createType(body) : attendanceApi.updateType(id, body),
    onSuccess: invalidate,
  });
}

export function useDeleteAttendanceType() {
  const invalidate = useInvalidate(attendanceKeys.types());
  return useMutation({ mutationFn: attendanceApi.deleteType, onSuccess: invalidate });
}

export function useHolidays(params: ListParams) {
  return useQuery({
    queryKey: attendanceKeys.holidays(params),
    queryFn: () => attendanceApi.holidays(params),
    placeholderData: keepPreviousData,
  });
}

export function useCreateHoliday() {
  const invalidate = useInvalidate(attendanceKeys.all);
  return useMutation({ mutationFn: attendanceApi.createHoliday, onSuccess: invalidate });
}

export function useDeleteHoliday() {
  const invalidate = useInvalidate(attendanceKeys.all);
  return useMutation({ mutationFn: attendanceApi.deleteHoliday, onSuccess: invalidate });
}

export function useAttendanceSheet(q: SheetQuery | null, readOnly = false) {
  return useQuery({
    queryKey: q
      ? readOnly
        ? attendanceKeys.byDate(q)
        : attendanceKeys.sheet(q)
      : attendanceKeys.all,
    queryFn: () => {
      if (!q) throw new Error("query disabled");
      return readOnly ? attendanceApi.byDate(q) : attendanceApi.sheet(q);
    },
    enabled: q !== null,
  });
}

export function useSaveSheet() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: attendanceApi.saveSheet,
    onSuccess: (result, input) => {
      const q: SheetQuery = {
        class_section_id: input.class_section_id,
        date: input.date,
        period_id: input.period_id ?? undefined,
      };
      qc.setQueryData(attendanceKeys.sheet(q), result.sheet);
      void qc.invalidateQueries({ queryKey: [...attendanceKeys.all, "report"] });
    },
  });
}

export function useLeaves(params: LeaveListParams) {
  return useQuery({
    queryKey: attendanceKeys.leaveList(params),
    queryFn: () => attendanceApi.leaves(params),
    placeholderData: keepPreviousData,
  });
}

export function useLeaveMutations() {
  const invalidate = useInvalidate(attendanceKeys.all);
  return {
    create: useMutation({ mutationFn: attendanceApi.createLeave, onSuccess: invalidate }),
    approve: useMutation({
      mutationFn: ({ id, note }: { id: number; note: string | null }) =>
        attendanceApi.approveLeave(id, note),
      onSuccess: invalidate,
    }),
    reject: useMutation({
      mutationFn: ({ id, note }: { id: number; note: string | null }) =>
        attendanceApi.rejectLeave(id, note),
      onSuccess: invalidate,
    }),
    remove: useMutation({ mutationFn: attendanceApi.deleteLeave, onSuccess: invalidate }),
  };
}

export function useDevices(params: ListParams) {
  return useQuery({
    queryKey: attendanceKeys.devices(params),
    queryFn: () => attendanceApi.devices(params),
    placeholderData: keepPreviousData,
  });
}

export function useDeviceMutations() {
  const invalidate = useInvalidate([...attendanceKeys.all, "devices"]);
  return {
    create: useMutation({ mutationFn: attendanceApi.createDevice, onSuccess: invalidate }),
    update: useMutation({
      mutationFn: ({ id, body }: { id: number; body: DeviceInput }) =>
        attendanceApi.updateDevice(id, body),
      onSuccess: invalidate,
    }),
    rotate: useMutation({ mutationFn: attendanceApi.rotateSecret, onSuccess: invalidate }),
    remove: useMutation({ mutationFn: attendanceApi.deleteDevice, onSuccess: invalidate }),
  };
}

export function usePunchLog(params: QueryParams, enabled = true) {
  return useQuery({
    queryKey: attendanceKeys.punches(params),
    queryFn: () => attendanceApi.punches(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useAttendanceReport<T>(
  name: string,
  fetcher: (p: QueryParams) => Promise<T>,
  params: QueryParams | null,
) {
  return useQuery({
    queryKey: attendanceKeys.report(name, params ?? {}),
    queryFn: () => {
      if (!params) throw new Error("query disabled");
      return fetcher(params);
    },
    enabled: params !== null,
  });
}
