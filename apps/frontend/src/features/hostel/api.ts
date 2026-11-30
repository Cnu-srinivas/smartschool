import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type { FineRule } from "@/features/fees/schemas";
import type {
  Hostel,
  HostelAllocationResult,
  HostelFeeSchedule,
  HostelKind,
  HostelListParams,
  HostelOccupancyReport,
  HostelPortalView,
  HostelReportParams,
  HostelReportRow,
  HostelRoom,
  HostelRoomType,
  HostelStudentDetail,
  HostelStudentParams,
  HostelStudentRow,
  HostelSyncResult,
  RoomListParams,
} from "./schemas";

export const hostelKeys = {
  all: ["hostel"] as const,
  hostels: (p: object) => [...hostelKeys.all, "hostels", p] as const,
  roomTypes: (p: object) => [...hostelKeys.all, "room-types", p] as const,
  rooms: (p: object) => [...hostelKeys.all, "rooms", p] as const,
  students: (p: object) => [...hostelKeys.all, "students", p] as const,
  student: (id: number) => [...hostelKeys.all, "student", id] as const,
  schedule: () => [...hostelKeys.all, "schedule"] as const,
  occupancy: (p: object) => [...hostelKeys.all, "occupancy", p] as const,
  report: (p: object) => [...hostelKeys.all, "report", p] as const,
  portal: (studentId: number) => [...hostelKeys.all, "portal", studentId] as const,
};

export interface HostelBody {
  name: string;
  kind: HostelKind;
  address: string | null;
  intake: number | null;
  warden_staff_id: number | null;
  phone: string | null;
  description: string | null;
  is_active: boolean;
}

export interface RoomTypeBody {
  name: string;
  description: string | null;
}

export interface RoomBody {
  hostel_id: number;
  room_type_id: number;
  room_no: string;
  floor: string | null;
  beds: number;
  cost_per_bed: string;
  description: string | null;
  is_active: boolean;
}

export interface FeePeriodBody {
  label: string;
  start_date: string;
  due_date: string;
  fine_rule: FineRule;
}

export const hostelApi = {
  hostels: (p: HostelListParams) => api.get<Page<Hostel>>("/hostel/hostels", { query: { ...p } }),
  createHostel: (b: HostelBody) => api.post<Hostel>("/hostel/hostels", b),
  updateHostel: (id: number, b: Partial<HostelBody>) =>
    api.patch<Hostel>(`/hostel/hostels/${id}`, b),
  deleteHostel: (id: number) => api.delete(`/hostel/hostels/${id}`),

  roomTypes: (p: ListParams) =>
    api.get<Page<HostelRoomType>>("/hostel/room-types", { query: { ...p } }),
  createRoomType: (b: RoomTypeBody) => api.post<HostelRoomType>("/hostel/room-types", b),
  updateRoomType: (id: number, b: Partial<RoomTypeBody>) =>
    api.patch<HostelRoomType>(`/hostel/room-types/${id}`, b),
  deleteRoomType: (id: number) => api.delete(`/hostel/room-types/${id}`),

  rooms: (p: RoomListParams) => api.get<Page<HostelRoom>>("/hostel/rooms", { query: { ...p } }),
  createRoom: (b: RoomBody) => api.post<HostelRoom>("/hostel/rooms", b),
  updateRoom: (id: number, b: Partial<RoomBody>) => api.patch<HostelRoom>(`/hostel/rooms/${id}`, b),
  deleteRoom: (id: number) => api.delete(`/hostel/rooms/${id}`),

  students: (p: HostelStudentParams) =>
    api.get<Page<HostelStudentRow>>("/hostel/students", { query: { ...p } }),
  student: (id: number) => api.get<HostelStudentDetail>(`/hostel/students/${id}`),
  allocate: (b: {
    student_id: number;
    room_id: number;
    bed_label: string | null;
    start_date: string | null;
    note: string | null;
  }) => api.post<HostelAllocationResult>("/hostel/allocations", b),
  transfer: (
    id: number,
    b: { room_id: number; bed_label: string | null; effective_date: string; note: string | null },
  ) => api.post<HostelAllocationResult>(`/hostel/allocations/${id}/transfer`, b),
  vacate: (id: number, b: { vacate_date: string; note: string | null }) =>
    api.post<HostelAllocationResult>(`/hostel/allocations/${id}/vacate`, b),

  schedule: () => api.get<HostelFeeSchedule>("/hostel/fee-schedule"),
  saveSchedule: (periods: FeePeriodBody[]) =>
    api.put<HostelFeeSchedule>("/hostel/fee-schedule", { periods }),
  generate: (b: { hostel_id?: number | null; student_ids?: number[] | null }) =>
    api.post<HostelSyncResult>("/hostel/fees/generate", b),

  occupancy: (p: { group_by: "hostel" | "room"; as_of?: string; hostel_id?: number }) =>
    api.get<HostelOccupancyReport>("/hostel/reports/occupancy", { query: { ...p } }),
  occupancyCsv: (p: { group_by: "hostel" | "room"; as_of?: string; hostel_id?: number }) =>
    api.download("/hostel/reports/occupancy", `hostel-occupancy-${p.group_by}.csv`, {
      query: { ...p, format: "csv" },
    }),
  report: (p: HostelReportParams) =>
    api.get<Page<HostelReportRow>>("/hostel/reports/students", { query: { ...p } }),
  reportCsv: (p: HostelReportParams) =>
    api.download("/hostel/reports/students", "hostel-students.csv", {
      query: { ...p, format: "csv" },
    }),

  portal: (studentId: number) => api.get<HostelPortalView>(`/portal/students/${studentId}/hostel`),
};

/* ---------------------------------- queries ---------------------------------- */

export function useHostels(p: HostelListParams, enabled = true) {
  return useQuery({
    queryKey: hostelKeys.hostels(p),
    queryFn: () => hostelApi.hostels(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useHostelOptions(enabled = true) {
  return useHostels({ size: 200, sort: "name" }, enabled);
}

export function useRoomTypes(p: ListParams, enabled = true) {
  return useQuery({
    queryKey: hostelKeys.roomTypes(p),
    queryFn: () => hostelApi.roomTypes(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useRooms(p: RoomListParams, enabled = true) {
  return useQuery({
    queryKey: hostelKeys.rooms(p),
    queryFn: () => hostelApi.rooms(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useHostelStudents(p: HostelStudentParams) {
  return useQuery({
    queryKey: hostelKeys.students(p),
    queryFn: () => hostelApi.students(p),
    placeholderData: keepPreviousData,
  });
}

export function useHostelStudent(id: number | null) {
  return useQuery({
    queryKey: hostelKeys.student(id ?? 0),
    queryFn: () => hostelApi.student(id as number),
    enabled: id !== null,
  });
}

export function useHostelSchedule() {
  return useQuery({ queryKey: hostelKeys.schedule(), queryFn: hostelApi.schedule });
}

export function useOccupancy(p: {
  group_by: "hostel" | "room";
  as_of?: string;
  hostel_id?: number;
}) {
  return useQuery({ queryKey: hostelKeys.occupancy(p), queryFn: () => hostelApi.occupancy(p) });
}

export function useHostelReport(p: HostelReportParams) {
  return useQuery({
    queryKey: hostelKeys.report(p),
    queryFn: () => hostelApi.report(p),
    placeholderData: keepPreviousData,
  });
}

export function usePortalHostel(studentId: number) {
  return useQuery({
    queryKey: hostelKeys.portal(studentId),
    queryFn: () => hostelApi.portal(studentId),
  });
}

/** Mutation that refreshes every hostel query (and fee screens) on success. */
export function useHostelMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
  options: { silentError?: boolean } = {},
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    meta: options.silentError ? { silentError: true } : undefined,
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: hostelKeys.all }),
        qc.invalidateQueries({ queryKey: ["fees"] }),
      ]);
    },
  });
}
