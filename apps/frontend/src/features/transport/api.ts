import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  ActiveListParams,
  FineRule,
  ReportParams,
  RouteVehicleListParams,
  SignedUrl,
  StopListParams,
  StudentListParams,
  SummaryGroup,
  TransportAssignmentResult,
  TransportFeeMaster,
  TransportPickupPoint,
  TransportPortalView,
  TransportReportRow,
  TransportRoute,
  TransportRouteStop,
  TransportRouteVehicle,
  TransportStudentDetail,
  TransportStudentRow,
  TransportSummary,
  TransportSyncResult,
  TransportVehicle,
  TransportVehicleDocument,
} from "./schemas";

export const transportKeys = {
  all: ["transport"] as const,
  vehicles: (p: object) => [...transportKeys.all, "vehicles", p] as const,
  documents: (vehicleId: number) => [...transportKeys.all, "documents", vehicleId] as const,
  routes: (p: object) => [...transportKeys.all, "routes", p] as const,
  points: (p: object) => [...transportKeys.all, "points", p] as const,
  stops: (p: object) => [...transportKeys.all, "stops", p] as const,
  routeVehicles: (p: object) => [...transportKeys.all, "route-vehicles", p] as const,
  feeMaster: () => [...transportKeys.all, "fee-master"] as const,
  students: (p: object) => [...transportKeys.all, "students", p] as const,
  student: (id: number) => [...transportKeys.all, "student", id] as const,
  report: (p: object) => [...transportKeys.all, "report", p] as const,
  summary: (p: object) => [...transportKeys.all, "summary", p] as const,
  portal: (studentId: number) => [...transportKeys.all, "portal", studentId] as const,
};

export interface VehicleBody {
  vehicle_no: string;
  model: string | null;
  manufacture_year: number | null;
  registration_no: string | null;
  chassis_no: string | null;
  capacity: number;
  driver_name: string | null;
  driver_licence: string | null;
  driver_phone: string | null;
  note: string | null;
  is_active: boolean;
}

export interface RouteBody {
  title: string;
  description: string | null;
  is_active: boolean;
}

export interface PickupPointBody {
  name: string;
  address: string | null;
  latitude: string | null;
  longitude: string | null;
}

export interface StopBody {
  pickup_point_id?: number;
  pickup_time: string | null;
  drop_time: string | null;
  distance_km: string | null;
  stop_order?: number | null;
}

export interface AssignmentBody {
  student_id: number;
  route_id: number;
  pickup_point_id: number;
  vehicle_id: number | null;
  start_date: string | null;
  note: string | null;
}

export interface ChangeBody {
  route_id: number;
  pickup_point_id: number;
  vehicle_id: number | null;
  effective_date: string;
  note: string | null;
}

export interface ScheduleMonthBody {
  month: string;
  due_date: string;
  fine_rule: FineRule;
}

export const transportApi = {
  vehicles: (p: ActiveListParams) =>
    api.get<Page<TransportVehicle>>("/transport/vehicles", { query: { ...p } }),
  createVehicle: (b: VehicleBody) => api.post<TransportVehicle>("/transport/vehicles", b),
  updateVehicle: (id: number, b: Partial<VehicleBody>) =>
    api.patch<TransportVehicle>(`/transport/vehicles/${id}`, b),
  deleteVehicle: (id: number) => api.delete(`/transport/vehicles/${id}`),
  documents: (vehicleId: number) =>
    api.get<TransportVehicleDocument[]>(`/transport/vehicles/${vehicleId}/documents`),
  uploadDocument: (vehicleId: number, title: string, file: File) =>
    api.upload<TransportVehicleDocument>(`/transport/vehicles/${vehicleId}/documents`, file, {
      fields: { title },
    }),
  documentUrl: (vehicleId: number, documentId: number) =>
    api.get<SignedUrl>(`/transport/vehicles/${vehicleId}/documents/${documentId}/url`),
  deleteDocument: (vehicleId: number, documentId: number) =>
    api.delete(`/transport/vehicles/${vehicleId}/documents/${documentId}`),

  routes: (p: ActiveListParams) =>
    api.get<Page<TransportRoute>>("/transport/routes", { query: { ...p } }),
  createRoute: (b: RouteBody) => api.post<TransportRoute>("/transport/routes", b),
  updateRoute: (id: number, b: Partial<RouteBody>) =>
    api.patch<TransportRoute>(`/transport/routes/${id}`, b),
  deleteRoute: (id: number) => api.delete(`/transport/routes/${id}`),

  points: (p: ListParams & { route_id?: number }) =>
    api.get<Page<TransportPickupPoint>>("/transport/pickup-points", { query: { ...p } }),
  createPoint: (b: PickupPointBody) =>
    api.post<TransportPickupPoint>("/transport/pickup-points", b),
  updatePoint: (id: number, b: Partial<PickupPointBody>) =>
    api.patch<TransportPickupPoint>(`/transport/pickup-points/${id}`, b),
  deletePoint: (id: number) => api.delete(`/transport/pickup-points/${id}`),

  stops: (p: StopListParams) =>
    api.get<Page<TransportRouteStop>>("/transport/route-stops", { query: { ...p } }),
  addStop: (routeId: number, b: StopBody) =>
    api.post<TransportRouteStop>(`/transport/routes/${routeId}/stops`, b),
  updateStop: (id: number, b: StopBody) =>
    api.patch<TransportRouteStop>(`/transport/route-stops/${id}`, b),
  deleteStop: (id: number) => api.delete(`/transport/route-stops/${id}`),
  reorderStops: (routeId: number, stopIds: number[]) =>
    api.put<TransportRouteStop[]>(`/transport/routes/${routeId}/stops/order`, {
      stop_ids: stopIds,
    }),

  routeVehicles: (p: RouteVehicleListParams) =>
    api.get<Page<TransportRouteVehicle>>("/transport/route-vehicles", { query: { ...p } }),
  addRouteVehicle: (b: { route_id: number; vehicle_id: number }) =>
    api.post<TransportRouteVehicle>("/transport/route-vehicles", b),
  removeRouteVehicle: (id: number) => api.delete(`/transport/route-vehicles/${id}`),

  feeMaster: () => api.get<TransportFeeMaster>("/transport/fee-master"),
  saveSchedule: (months: ScheduleMonthBody[]) =>
    api.put<TransportFeeMaster>("/transport/fee-master/schedule", { months }),
  savePointFees: (fees: { pickup_point_id: number; amount: string | null }[]) =>
    api.put<TransportFeeMaster>("/transport/fee-master/pickup-point-fees", { fees }),

  students: (p: StudentListParams) =>
    api.get<Page<TransportStudentRow>>("/transport/students", { query: { ...p } }),
  student: (id: number) => api.get<TransportStudentDetail>(`/transport/students/${id}`),
  assign: (b: AssignmentBody) => api.post<TransportAssignmentResult>("/transport/assignments", b),
  change: (id: number, b: ChangeBody) =>
    api.post<TransportAssignmentResult>(`/transport/assignments/${id}/change`, b),
  cancel: (id: number, b: { effective_date: string; note: string | null }) =>
    api.post<TransportAssignmentResult>(`/transport/assignments/${id}/cancel`, b),
  generate: (b: { class_section_id?: number | null; student_ids?: number[] | null }) =>
    api.post<TransportSyncResult>("/transport/fees/generate", b),

  report: (p: ReportParams) =>
    api.get<Page<TransportReportRow>>("/transport/reports/students", { query: { ...p } }),
  reportCsv: (p: ReportParams) =>
    api.download("/transport/reports/students", "transport-students.csv", {
      query: { ...p, format: "csv" },
    }),
  summary: (p: { group_by: SummaryGroup; as_of?: string }) =>
    api.get<TransportSummary>("/transport/reports/summary", { query: { ...p } }),
  summaryCsv: (p: { group_by: SummaryGroup; as_of?: string }) =>
    api.download("/transport/reports/summary", `transport-by-${p.group_by}.csv`, {
      query: { ...p, format: "csv" },
    }),

  portal: (studentId: number) =>
    api.get<TransportPortalView>(`/portal/students/${studentId}/transport`),
};

/* ---------------------------------- queries ---------------------------------- */

export function useVehicles(p: ActiveListParams, enabled = true) {
  return useQuery({
    queryKey: transportKeys.vehicles(p),
    queryFn: () => transportApi.vehicles(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useVehicleDocuments(vehicleId: number | null) {
  return useQuery({
    queryKey: transportKeys.documents(vehicleId ?? 0),
    queryFn: () => transportApi.documents(vehicleId as number),
    enabled: vehicleId !== null,
  });
}

export function useRoutes(p: ActiveListParams, enabled = true) {
  return useQuery({
    queryKey: transportKeys.routes(p),
    queryFn: () => transportApi.routes(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** Every route (first 200), for selects and filters. */
export function useRouteOptions(enabled = true) {
  return useRoutes({ size: 200, sort: "title" }, enabled);
}

export function usePickupPoints(p: ListParams & { route_id?: number }, enabled = true) {
  return useQuery({
    queryKey: transportKeys.points(p),
    queryFn: () => transportApi.points(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useStops(p: StopListParams, enabled = true) {
  return useQuery({
    queryKey: transportKeys.stops(p),
    queryFn: () => transportApi.stops(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useRouteVehicles(p: RouteVehicleListParams, enabled = true) {
  return useQuery({
    queryKey: transportKeys.routeVehicles(p),
    queryFn: () => transportApi.routeVehicles(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useFeeMaster() {
  return useQuery({ queryKey: transportKeys.feeMaster(), queryFn: transportApi.feeMaster });
}

export function useTransportStudents(p: StudentListParams) {
  return useQuery({
    queryKey: transportKeys.students(p),
    queryFn: () => transportApi.students(p),
    placeholderData: keepPreviousData,
  });
}

export function useTransportStudent(id: number | null) {
  return useQuery({
    queryKey: transportKeys.student(id ?? 0),
    queryFn: () => transportApi.student(id as number),
    enabled: id !== null,
  });
}

export function useTransportReport(p: ReportParams, enabled = true) {
  return useQuery({
    queryKey: transportKeys.report(p),
    queryFn: () => transportApi.report(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useTransportSummary(p: { group_by: SummaryGroup; as_of?: string }, enabled = true) {
  return useQuery({
    queryKey: transportKeys.summary(p),
    queryFn: () => transportApi.summary(p),
    enabled,
  });
}

export function usePortalTransport(studentId: number) {
  return useQuery({
    queryKey: transportKeys.portal(studentId),
    queryFn: () => transportApi.portal(studentId),
  });
}

/** Mutation that refreshes every transport query (and fee screens) on success. */
export function useTransportMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
  options: { silentError?: boolean } = {},
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    meta: options.silentError ? { silentError: true } : undefined,
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: transportKeys.all }),
        qc.invalidateQueries({ queryKey: ["fees"] }),
      ]);
    },
  });
}
