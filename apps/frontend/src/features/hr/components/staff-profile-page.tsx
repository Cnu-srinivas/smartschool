"use client";

import { KeyRound, Pencil, Trash2, Upload, UserCheck, UserX } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { type ReactNode, useRef, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { ErrorState } from "@/components/error-state";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, usePermission } from "@/lib/permissions";
import { useCustomFieldDisplay } from "@/features/custom-fields/components/custom-field-inputs";
import { useQuery } from "@tanstack/react-query";

import {
  hrApi,
  hrKeys,
  useBalances,
  useLeaveRequests,
  useMyBalances,
  useMyStaffId,
  useStaff,
  useStaffMutation,
} from "../api";
import type { Staff } from "../schemas";
import { AttendanceRegister } from "./attendance-register";
import { LeaveBalancesTable } from "./leave-components";
import { MonthPicker, currentYearMonth } from "./month-picker";
import { PayslipsTable } from "./payslip-components";
import { SalaryStructureEditor } from "./salary-structure-editor";
import { DisableStaffDialog, LoginAccountDialog } from "./staff-dialogs";
import { StaffDocumentsTab, StaffTimelineTab } from "./staff-files-tabs";
import { LeaveStatusBadge } from "./leave-status-badge";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="truncate text-sm">{children ?? "—"}</dd>
    </div>
  );
}

export function StaffPhoto({
  staff,
  className,
}: {
  staff: Pick<Staff, "id" | "photo_file_id" | "first_name" | "last_name">;
  className?: string;
}) {
  const photo = useQuery({
    queryKey: [...hrKeys.staffDetail(staff.id), "photo", staff.photo_file_id],
    queryFn: () => hrApi.photoUrl(staff.id),
    enabled: staff.photo_file_id !== null,
    staleTime: 60_000,
  });
  const initials = `${staff.first_name[0] ?? ""}${staff.last_name?.[0] ?? ""}`.toUpperCase();
  return (
    <Avatar className={className}>
      {photo.data ? <AvatarImage src={photo.data.url} alt="" /> : null}
      <AvatarFallback>{initials}</AvatarFallback>
    </Avatar>
  );
}

export function StaffProfilePage({ staffId }: { staffId: number }) {
  const t = useTranslations("hr");
  const query = useStaff(staffId);
  return (
    <RequirePermission perm="staff:view">
      {query.isPending ? (
        <div className="space-y-4">
          <Skeleton className="h-20 w-full" />
          <Skeleton className="h-96 w-full" />
        </div>
      ) : query.error ? (
        <ErrorState
          error={query.error}
          onRetry={() => void query.refetch()}
          title={t("staff_not_available")}
        />
      ) : (
        <StaffProfile staff={query.data} />
      )}
    </RequirePermission>
  );
}

function StaffProfile({ staff }: { staff: Staff }) {
  const t = useTranslations("hr");
  const router = useRouter();
  const isSelf = useMyStaffId() === staff.id;
  const canEdit = usePermission("staff", "edit");
  const canDelete = usePermission("staff", "delete");
  const canDisable = usePermission("disable_staff", "edit");
  const canTimeline = usePermission("staff_timeline", "view");
  const canPayroll = usePermission("staff_payroll", "view");
  const canApprovals = usePermission("staff_leave_approval", "view");
  const canAttendance = usePermission("staff_attendance_report", "view");
  const [disableOpen, setDisableOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [confirm, setConfirm] = useState<"enable" | "delete" | null>(null);
  const photoInput = useRef<HTMLInputElement>(null);
  const enable = useStaffMutation(() => hrApi.enableStaff(staff.id, {}));
  const remove = useStaffMutation(() => hrApi.deleteStaff(staff.id));
  const photo = useStaffMutation((file: File) => hrApi.uploadPhoto(staff.id, file));

  return (
    <>
      <PageHeader
        title={
          <span className="flex items-center gap-3">
            <StaffPhoto staff={staff} className="size-12" />
            <span className="min-w-0">
              {staff.full_name}
              <span className="block text-sm font-normal text-muted-foreground">
                {staff.employee_id}
                {staff.designation ? ` · ${staff.designation.name}` : ""}
              </span>
            </span>
          </span>
        }
        description={
          <span className="flex flex-wrap gap-2">
            <StatusBadge status={staff.is_active ? "active" : "disabled"} />
            {staff.account?.role ? (
              <StatusBadge status="info" tone="info" label={staff.account.role.name} />
            ) : null}
          </span>
        }
        actions={
          <>
            {canEdit ? (
              <>
                <input
                  ref={photoInput}
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/gif"
                  className="hidden"
                  aria-label={t("upload_photo")}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file)
                      photo.mutate(file, { onSuccess: () => toast.success(t("photo_updated")) });
                    e.target.value = "";
                  }}
                />
                <Button
                  variant="outline"
                  onClick={() => photoInput.current?.click()}
                  disabled={photo.isPending}
                >
                  <Upload className="size-4" aria-hidden />
                  {t("upload_photo")}
                </Button>
                <Button variant="outline" asChild>
                  <Link href={`/admin/hr/staff/${staff.id}/edit`}>
                    <Pencil className="size-4" aria-hidden />
                    {t("edit")}
                  </Link>
                </Button>
              </>
            ) : null}
            {!staff.account && staff.is_active ? (
              <Can perm="user_account:add">
                <Button variant="outline" onClick={() => setAccountOpen(true)}>
                  <KeyRound className="size-4" aria-hidden />
                  {t("create_login")}
                </Button>
              </Can>
            ) : null}
            {canDisable && !isSelf ? (
              staff.is_active ? (
                <Button variant="outline" onClick={() => setDisableOpen(true)}>
                  <UserX className="size-4" aria-hidden />
                  {t("disable")}
                </Button>
              ) : (
                <Button variant="outline" onClick={() => setConfirm("enable")}>
                  <UserCheck className="size-4" aria-hidden />
                  {t("enable")}
                </Button>
              )
            ) : null}
            {canDelete && !staff.is_active && !isSelf ? (
              <Button variant="destructive" onClick={() => setConfirm("delete")}>
                <Trash2 className="size-4" aria-hidden />
                {t("delete")}
              </Button>
            ) : null}
          </>
        }
      />

      <Tabs defaultValue="profile" className="space-y-4">
        <TabsList className="flex-wrap">
          <TabsTrigger value="profile">{t("tab_profile")}</TabsTrigger>
          <TabsTrigger value="documents">{t("tab_documents")}</TabsTrigger>
          {canTimeline || isSelf ? (
            <TabsTrigger value="timeline">{t("tab_timeline")}</TabsTrigger>
          ) : null}
          {canAttendance ? (
            <TabsTrigger value="attendance">{t("tab_attendance")}</TabsTrigger>
          ) : null}
          {canApprovals || isSelf ? (
            <TabsTrigger value="leave">{t("tab_leave")}</TabsTrigger>
          ) : null}
          {canPayroll ? <TabsTrigger value="payroll">{t("tab_payroll")}</TabsTrigger> : null}
        </TabsList>
        <TabsContent value="profile">
          <ProfileDetails staff={staff} />
        </TabsContent>
        <TabsContent value="documents">
          <StaffDocumentsTab staffId={staff.id} />
        </TabsContent>
        <TabsContent value="timeline">
          <StaffTimelineTab staffId={staff.id} />
        </TabsContent>
        <TabsContent value="attendance">
          <AttendanceTab staffId={staff.id} />
        </TabsContent>
        <TabsContent value="leave">
          <LeaveTab staffId={staff.id} isSelf={isSelf} canApprovals={canApprovals} />
        </TabsContent>
        <TabsContent value="payroll" className="space-y-4">
          <SalaryStructureEditor staffId={staff.id} />
          <PayslipsTable filters={{ staff_id: staff.id }} showStaff={false} />
        </TabsContent>
      </Tabs>

      <DisableStaffDialog staff={staff} open={disableOpen} onOpenChange={setDisableOpen} />
      <LoginAccountDialog staff={staff} open={accountOpen} onOpenChange={setAccountOpen} />
      <ConfirmDialog
        open={confirm !== null}
        onOpenChange={(open) => !open && setConfirm(null)}
        title={
          confirm === "delete"
            ? t("delete_staff_title", { name: staff.full_name })
            : t("enable_title", { name: staff.full_name })
        }
        description={confirm === "delete" ? t("delete_staff_description") : t("enable_description")}
        confirmLabel={confirm === "delete" ? t("delete") : t("enable")}
        destructive={confirm === "delete"}
        pending={enable.isPending || remove.isPending}
        onConfirm={() => {
          if (confirm === "enable") {
            enable.mutate(undefined, {
              onSuccess: () => {
                toast.success(t("enabled"));
                setConfirm(null);
              },
            });
          } else {
            remove.mutate(undefined, {
              onSuccess: () => {
                toast.success(t("deleted"));
                router.push("/admin/hr/staff/disabled");
              },
              onError: () => setConfirm(null),
            });
          }
        }}
      />
    </>
  );
}

function ProfileDetails({ staff }: { staff: Staff }) {
  const custom = useCustomFieldDisplay("staff", staff.custom_fields);
  const t = useTranslations("hr");
  const enumLabel = (prefix: string, value: string | null) =>
    value ? t(`${prefix}_${value}`) : null;
  const date = (value: string | null) => (value ? <DateText value={value} /> : null);
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("section_basic")}</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-3">
            <Field label={t("gender")}>{enumLabel("gender", staff.gender)}</Field>
            <Field label={t("date_of_birth")}>{date(staff.date_of_birth)}</Field>
            <Field label={t("marital_status")}>{enumLabel("marital", staff.marital_status)}</Field>
            <Field label={t("father_name")}>{staff.father_name}</Field>
            <Field label={t("mother_name")}>{staff.mother_name}</Field>
            <Field label={t("email")}>{staff.email}</Field>
            <Field label={t("phone")}>{staff.phone}</Field>
            <Field label={t("emergency_phone")}>{staff.emergency_phone}</Field>
            <Field label={t("current_address")}>{staff.current_address}</Field>
            <Field label={t("permanent_address")}>{staff.permanent_address}</Field>
          </dl>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("section_employment")}</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-3">
            <Field label={t("department")}>{staff.department?.name}</Field>
            <Field label={t("designation")}>{staff.designation?.name}</Field>
            <Field label={t("contract_type")}>{enumLabel("contract", staff.contract_type)}</Field>
            <Field label={t("date_of_joining")}>{date(staff.date_of_joining)}</Field>
            <Field label={t("date_of_leaving")}>{date(staff.date_of_leaving)}</Field>
            <Field label={t("work_shift")}>{staff.work_shift}</Field>
            <Field label={t("work_location")}>{staff.work_location}</Field>
            <Field label={t("qualification")}>{staff.qualification}</Field>
            <Field label={t("basic_salary")}>
              <Money value={staff.basic_salary} />
            </Field>
            <Field label={t("epf_no")}>{staff.epf_no}</Field>
            <Field label={t("bank_name")}>{staff.bank_name}</Field>
            <Field label={t("bank_account_no")}>{staff.bank_account_no}</Field>
          </dl>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("login_account")}</CardTitle>
        </CardHeader>
        <CardContent>
          {staff.account ? (
            <dl className="grid grid-cols-2 gap-3">
              <Field label={t("username")}>{staff.account.username}</Field>
              <Field label={t("role")}>{staff.account.role?.name}</Field>
              <Field label={t("status")}>
                <StatusBadge status={staff.account.is_active ? "active" : "inactive"} />
              </Field>
              <Field label={t("last_login")}>
                {staff.account.last_login_at ? (
                  <DateText value={staff.account.last_login_at} withTime />
                ) : null}
              </Field>
            </dl>
          ) : (
            <p className="text-sm text-muted-foreground">{t("no_login_account")}</p>
          )}
          {staff.last_status_change ? (
            <p className="mt-3 text-sm text-muted-foreground">
              {t(`status_change_${staff.last_status_change.action}`)}{" "}
              <DateText value={staff.last_status_change.effective_date} />
              {staff.last_status_change.reason ? ` · ${staff.last_status_change.reason}` : ""}
            </p>
          ) : null}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{t("section_other")}</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-3">
            {custom.map((item) => (
              <Field key={item.key} label={item.label}>
                {item.value}
              </Field>
            ))}
            {Object.entries(staff.social_links).map(([key, value]) => (
              <Field key={key} label={key}>
                {value}
              </Field>
            ))}
          </dl>
          {staff.note ? <p className="mt-3 text-sm whitespace-pre-line">{staff.note}</p> : null}
        </CardContent>
      </Card>
    </div>
  );
}

function AttendanceTab({ staffId }: { staffId: number }) {
  const [period, setPeriod] = useState<{ year: number; month: number | null }>(currentYearMonth());
  return (
    <div className="space-y-4">
      <MonthPicker value={period} onChange={setPeriod} />
      <AttendanceRegister year={period.year} month={period.month ?? 1} staffId={staffId} />
    </div>
  );
}

function LeaveTab({
  staffId,
  isSelf,
  canApprovals,
}: {
  staffId: number;
  isSelf: boolean;
  canApprovals: boolean;
}) {
  const t = useTranslations("hr");
  const other = useBalances(staffId, canApprovals);
  const mine = useMyBalances(!canApprovals && isSelf);
  const balances = canApprovals ? other : mine;
  const requests = useLeaveRequests(
    { staff_id: staffId, size: 50, sort: "-start_date" },
    canApprovals,
  );
  return (
    <div className="space-y-4">
      <LeaveBalancesTable
        data={balances.data}
        isPending={balances.isPending}
        error={balances.error}
        onRetry={() => void balances.refetch()}
      />
      {canApprovals && requests.data ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t("leave_requests")}</CardTitle>
          </CardHeader>
          <CardContent>
            {requests.data.items.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t("no_leave_requests")}</p>
            ) : (
              <ul className="divide-y">
                {requests.data.items.map((r) => (
                  <li
                    key={r.id}
                    className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm"
                  >
                    <span>
                      {r.leave_type_name} · <DateText value={r.start_date} /> –{" "}
                      <DateText value={r.end_date} /> · {t("days_count", { days: r.days })}
                    </span>
                    <LeaveStatusBadge status={r.status} />
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
