import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  Checkout,
  CheckoutStart,
  CheckoutVerify,
  ExamScheduleRow,
  FeePayment,
  LeaveFormValues,
  LeaveRequest,
  Notice,
  OfflineSubmission,
  PortalAdmitCard,
  PortalAttendanceMonth,
  PortalExamResult,
  PortalExamSummary,
  PortalGateway,
  PortalNotification,
  PortalProfile,
  PortalSummary,
  PortalTimetable,
  PortalUpload,
  StudentFeeAccount,
} from "./schemas";

const student = (id: number) => `/portal/students/${id}`;

/* ------------------------------------ Query keys --------------------------------- */

export const portalKeys = {
  all: ["portal"] as const,
  student: (id: number) => [...portalKeys.all, "student", id] as const,
  summary: (id: number) => [...portalKeys.student(id), "summary"] as const,
  profile: (id: number) => [...portalKeys.student(id), "profile"] as const,
  timetable: (id: number) => [...portalKeys.student(id), "timetable"] as const,
  attendance: (id: number, year: number, month: number) =>
    [...portalKeys.student(id), "attendance", year, month] as const,
  leaves: (id: number) => [...portalKeys.student(id), "leaves"] as const,
  leaveList: (id: number, params: ListParams) => [...portalKeys.leaves(id), params] as const,
  exams: (id: number) => [...portalKeys.student(id), "exams"] as const,
  examResult: (id: number, examId: number) => [...portalKeys.exams(id), examId] as const,
  examSchedule: (id: number) => [...portalKeys.student(id), "exam-schedule"] as const,
  admitCards: (id: number) => [...portalKeys.student(id), "admit-cards"] as const,
  fees: (id: number) => [...portalKeys.student(id), "fees"] as const,
  feeAccount: (id: number) => [...portalKeys.fees(id), "account"] as const,
  feePayments: (id: number, params: ListParams) =>
    [...portalKeys.fees(id), "payments", params] as const,
  offline: (id: number, params: ListParams) => [...portalKeys.fees(id), "offline", params] as const,
  gateways: () => [...portalKeys.all, "gateways"] as const,
  checkout: (ref: string) => [...portalKeys.all, "checkout", ref] as const,
  notices: () => [...portalKeys.all, "notices"] as const,
  noticeList: (params: ListParams) => [...portalKeys.notices(), "list", params] as const,
  notice: (id: number) => [...portalKeys.notices(), "detail", id] as const,
  notifications: () => [...portalKeys.all, "notifications"] as const,
  notificationList: (params: ListParams & { unread_only?: boolean }) =>
    [...portalKeys.notifications(), "list", params] as const,
  unreadCount: () => [...portalKeys.notifications(), "unread"] as const,
};

/* ------------------------------------- Fetchers ---------------------------------- */

export const portalApi = {
  summary: (id: number) => api.get<PortalSummary>(`${student(id)}/summary`),
  profile: (id: number) => api.get<PortalProfile>(`${student(id)}/profile`),
  downloadDocument: (id: number, docId: number, name: string) =>
    api.download(`${student(id)}/documents/${docId}/download`, name),
  downloadTimelineFile: (id: number, entryId: number) =>
    api.download(`${student(id)}/timeline/${entryId}/file`, `timeline-${entryId}`),
  timetable: (id: number) => api.get<PortalTimetable>(`${student(id)}/timetable`),

  attendance: (id: number, year: number, month: number) =>
    api.get<PortalAttendanceMonth>(`${student(id)}/attendance`, { query: { year, month } }),
  leaves: (id: number, params: ListParams) =>
    api.get<Page<LeaveRequest>>(`${student(id)}/leave-requests`, { query: { ...params } }),
  applyLeave: (id: number, body: LeaveFormValues) =>
    api.post<LeaveRequest>(`${student(id)}/leave-requests`, body),
  cancelLeave: (id: number, leaveId: number) =>
    api.post<LeaveRequest>(`${student(id)}/leave-requests/${leaveId}/cancel`),
  downloadLeaveDocument: (id: number, leaveId: number) =>
    api.download(`${student(id)}/leave-requests/${leaveId}/document`, `leave-${leaveId}`),
  upload: (file: File) => api.upload<PortalUpload>("/portal/uploads", file),

  exams: (id: number) => api.get<PortalExamSummary[]>(`${student(id)}/exam-results`),
  examResult: (id: number, examId: number) =>
    api.get<PortalExamResult>(`${student(id)}/exam-results/${examId}`),
  downloadMarksheet: (id: number, examId: number) =>
    api.download(`${student(id)}/exam-results/${examId}/marksheet.pdf`, `marksheet-${examId}.pdf`),
  examSchedule: (id: number) => api.get<ExamScheduleRow[]>(`${student(id)}/exam-schedule`),
  admitCards: (id: number) => api.get<PortalAdmitCard[]>(`${student(id)}/admit-cards`),
  downloadAdmitCard: (id: number, examId: number) =>
    api.download(`${student(id)}/admit-cards/${examId}/admit-card.pdf`, `admit-card-${examId}.pdf`),

  feeAccount: (id: number) => api.get<StudentFeeAccount>(`/portal/fees/students/${id}/account`),
  feePayments: (id: number, params: ListParams) =>
    api.get<Page<FeePayment>>(`/portal/fees/students/${id}/payments`, { query: { ...params } }),
  downloadReceipt: (paymentId: number, receiptNo: string) =>
    api.download(`/portal/fees/payments/${paymentId}/receipt`, `receipt-${receiptNo}.pdf`, {
      query: { format: "pdf" },
    }),
  offlineList: (id: number, params: ListParams) =>
    api.get<Page<OfflineSubmission>>(`/portal/fees/students/${id}/offline-payments`, {
      query: { ...params },
    }),
  submitOffline: (id: number, file: File, fields: Record<string, string>) =>
    api.upload<OfflineSubmission>(`/portal/fees/students/${id}/offline-payments`, file, {
      fields,
    }),
  downloadSlip: (submissionId: number) =>
    api.download(`/portal/fees/offline-payments/${submissionId}/slip`, `slip-${submissionId}`),
  gateways: () => api.get<PortalGateway[]>("/portal/fees/gateways"),
  startCheckout: (body: CheckoutStart) => api.post<Checkout>("/portal/fees/checkout", body),
  checkout: (ref: string) => api.get<Checkout>(`/portal/fees/checkout/${encodeURIComponent(ref)}`),
  verifyCheckout: (ref: string, body: CheckoutVerify) =>
    api.post<Checkout>(`/portal/fees/checkout/${encodeURIComponent(ref)}/verify`, body),

  notices: (params: ListParams) =>
    api.get<Page<Notice>>("/portal/notices", { query: { ...params } }),
  notice: (id: number) => api.get<Notice>(`/portal/notices/${id}`),
  markNoticeRead: (id: number) => api.post<Notice>(`/portal/notices/${id}/read`),

  notifications: (params: ListParams & { unread_only?: boolean }) =>
    api.get<Page<PortalNotification>>("/notifications", { query: { ...params } }),
  unreadCount: () => api.get<{ count: number }>("/notifications/unread-count"),
  markNotificationRead: (id: number) => api.post<PortalNotification>(`/notifications/${id}/read`),
  markAllNotificationsRead: () => api.post<{ updated: number }>("/notifications/read-all"),
};

/* --------------------------------------- Hooks ----------------------------------- */

/** Hooks take the portal student id; `null` (parent without children) disables the query. */
const enabledFor = (id: number | null): id is number => id !== null;

export function usePortalSummary(id: number | null) {
  return useQuery({
    queryKey: portalKeys.summary(id ?? 0),
    queryFn: () => portalApi.summary(id ?? 0),
    enabled: enabledFor(id),
  });
}

export function usePortalProfile(id: number | null) {
  return useQuery({
    queryKey: portalKeys.profile(id ?? 0),
    queryFn: () => portalApi.profile(id ?? 0),
    enabled: enabledFor(id),
  });
}

export function usePortalTimetable(id: number | null) {
  return useQuery({
    queryKey: portalKeys.timetable(id ?? 0),
    queryFn: () => portalApi.timetable(id ?? 0),
    enabled: enabledFor(id),
  });
}

export function usePortalAttendance(id: number | null, year: number, month: number) {
  return useQuery({
    queryKey: portalKeys.attendance(id ?? 0, year, month),
    queryFn: () => portalApi.attendance(id ?? 0, year, month),
    enabled: enabledFor(id),
    placeholderData: keepPreviousData,
  });
}

export function usePortalLeaves(id: number | null, params: ListParams) {
  return useQuery({
    queryKey: portalKeys.leaveList(id ?? 0, params),
    queryFn: () => portalApi.leaves(id ?? 0, params),
    enabled: enabledFor(id),
    placeholderData: keepPreviousData,
  });
}

function useInvalidateStudent() {
  const qc = useQueryClient();
  return (id: number) => qc.invalidateQueries({ queryKey: portalKeys.student(id) });
}

export function useApplyLeave(id: number) {
  const invalidate = useInvalidateStudent();
  return useMutation({
    mutationFn: (body: LeaveFormValues) => portalApi.applyLeave(id, body),
    onSuccess: () => invalidate(id),
    meta: { silentError: true },
  });
}

export function useCancelLeave(id: number) {
  const invalidate = useInvalidateStudent();
  return useMutation({
    mutationFn: (leaveId: number) => portalApi.cancelLeave(id, leaveId),
    onSuccess: () => invalidate(id),
  });
}

export function usePortalUpload() {
  return useMutation({ mutationFn: portalApi.upload });
}

export function usePortalExams(id: number | null) {
  return useQuery({
    queryKey: portalKeys.exams(id ?? 0),
    queryFn: () => portalApi.exams(id ?? 0),
    enabled: enabledFor(id),
  });
}

export function usePortalExamResult(id: number | null, examId: number) {
  return useQuery({
    queryKey: portalKeys.examResult(id ?? 0, examId),
    queryFn: () => portalApi.examResult(id ?? 0, examId),
    enabled: enabledFor(id),
  });
}

export function usePortalExamSchedule(id: number | null) {
  return useQuery({
    queryKey: portalKeys.examSchedule(id ?? 0),
    queryFn: () => portalApi.examSchedule(id ?? 0),
    enabled: enabledFor(id),
  });
}

export function usePortalAdmitCards(id: number | null) {
  return useQuery({
    queryKey: portalKeys.admitCards(id ?? 0),
    queryFn: () => portalApi.admitCards(id ?? 0),
    enabled: enabledFor(id),
  });
}

export function usePortalFeeAccount(id: number | null) {
  return useQuery({
    queryKey: portalKeys.feeAccount(id ?? 0),
    queryFn: () => portalApi.feeAccount(id ?? 0),
    enabled: enabledFor(id),
  });
}

export function usePortalFeePayments(id: number | null, params: ListParams) {
  return useQuery({
    queryKey: portalKeys.feePayments(id ?? 0, params),
    queryFn: () => portalApi.feePayments(id ?? 0, params),
    enabled: enabledFor(id),
    placeholderData: keepPreviousData,
  });
}

export function usePortalOfflinePayments(id: number | null, params: ListParams) {
  return useQuery({
    queryKey: portalKeys.offline(id ?? 0, params),
    queryFn: () => portalApi.offlineList(id ?? 0, params),
    enabled: enabledFor(id),
    placeholderData: keepPreviousData,
  });
}

export function useSubmitOfflinePayment(id: number) {
  const invalidate = useInvalidateStudent();
  return useMutation({
    mutationFn: ({ file, fields }: { file: File; fields: Record<string, string> }) =>
      portalApi.submitOffline(id, file, fields),
    onSuccess: () => invalidate(id),
    meta: { silentError: true },
  });
}

export function usePortalGateways(enabled = true) {
  return useQuery({
    queryKey: portalKeys.gateways(),
    queryFn: portalApi.gateways,
    enabled,
    staleTime: 5 * 60_000,
  });
}

export function useStartCheckout() {
  return useMutation({ mutationFn: portalApi.startCheckout });
}

/** Polls the payment intent while it is still open (created/pending). */
export function useCheckoutStatus(ref: string | null, enabled = true) {
  return useQuery({
    queryKey: portalKeys.checkout(ref ?? ""),
    queryFn: () => portalApi.checkout(ref ?? ""),
    enabled: Boolean(ref) && enabled,
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status === "created" || status === "pending" ? 3_000 : false;
    },
  });
}

export function useVerifyCheckout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ ref, body }: { ref: string; body: CheckoutVerify }) =>
      portalApi.verifyCheckout(ref, body),
    onSuccess: (data) => qc.setQueryData(portalKeys.checkout(data.public_ref), data),
    meta: { silentError: true },
  });
}

export function usePortalNotices(params: ListParams, enabled = true) {
  return useQuery({
    queryKey: portalKeys.noticeList(params),
    queryFn: () => portalApi.notices(params),
    enabled,
    placeholderData: keepPreviousData,
  });
}

export function usePortalNotice(id: number) {
  return useQuery({ queryKey: portalKeys.notice(id), queryFn: () => portalApi.notice(id) });
}

export function useMarkNoticeRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: portalApi.markNoticeRead,
    onSuccess: (notice) => {
      qc.setQueryData(portalKeys.notice(notice.id), notice);
      void qc.invalidateQueries({ queryKey: [...portalKeys.notices(), "list"] });
    },
    meta: { silentError: true },
  });
}

export function usePortalNotifications(params: ListParams & { unread_only?: boolean }) {
  return useQuery({
    queryKey: portalKeys.notificationList(params),
    queryFn: () => portalApi.notifications(params),
    placeholderData: keepPreviousData,
  });
}

export function useUnreadNotificationCount() {
  return useQuery({
    queryKey: portalKeys.unreadCount(),
    queryFn: portalApi.unreadCount,
    refetchInterval: 60_000,
  });
}

function useInvalidateNotifications() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: portalKeys.notifications() });
    // The dashboard shows the unread count too.
    void qc.invalidateQueries({
      queryKey: portalKeys.all,
      predicate: (q) => q.queryKey[3] === "summary",
    });
  };
}

export function useMarkNotificationRead() {
  const invalidate = useInvalidateNotifications();
  return useMutation({ mutationFn: portalApi.markNotificationRead, onSuccess: invalidate });
}

export function useMarkAllNotificationsRead() {
  const invalidate = useInvalidateNotifications();
  return useMutation({ mutationFn: portalApi.markAllNotificationsRead, onSuccess: invalidate });
}
