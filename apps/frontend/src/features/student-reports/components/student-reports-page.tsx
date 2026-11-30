"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Download, Printer } from "lucide-react";
import { useTranslations } from "next-intl";
import { useCallback, useMemo, useState, type ReactNode } from "react";
import { toast } from "sonner";

import { DataTable, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { AdmissionListItem } from "@/features/admissions/schemas";
import { ClassSectionPicker } from "@/features/academics/components/pickers";
import { formatCustomValue } from "@/features/custom-fields/schemas";
import { isApiError } from "@/lib/api-client";
import type { Page, QueryParams } from "@/lib/api-types";
import { useCan } from "@/lib/permissions";

import { studentReportsApi, useStudentReport } from "../api";
import {
  ALL_STUDENT_REPORT_PERMS,
  STUDENT_REPORTS,
  type ClassSubjectRow,
  type GenderRatioReport,
  type GuardianReportRow,
  type HistoryRow,
  type LoginInfo,
  type LoginReportRow,
  type OnlineAdmissionPage,
  type ProfilePage,
  type SiblingRow,
  type StudentReportKey,
  type StudentReportPage,
  type StudentReportRow,
  type TeacherRatioReport,
} from "../schemas";

const ANY = "any";

export function StudentReportsPage() {
  const t = useTranslations("studentReports");
  const can = useCan();
  const visible = STUDENT_REPORTS.filter((r) => can(r.perm));
  const [tab, setTab] = useState<StudentReportKey | undefined>(visible[0]?.key);
  return (
    <RequirePermission perm={ALL_STUDENT_REPORT_PERMS}>
      <PageHeader title={t("title")} description={t("description")} />
      {visible.length === 0 ? (
        <EmptyState title={t("none")} />
      ) : (
        <Tabs value={tab ?? visible[0]?.key} onValueChange={(v) => setTab(v as StudentReportKey)}>
          <TabsList className="flex h-auto flex-wrap print:hidden">
            {visible.map((r) => (
              <TabsTrigger key={r.key} value={r.key}>
                {t(`reports.${r.key}`)}
              </TabsTrigger>
            ))}
          </TabsList>
          {visible.map((r) => (
            <TabsContent key={r.key} value={r.key} className="pt-4">
              <ReportView report={r.key} />
            </TabsContent>
          ))}
        </Tabs>
      )}
    </RequirePermission>
  );
}

function ReportView({ report }: { report: StudentReportKey }) {
  switch (report) {
    case "students":
      return <StudentListReport report="students" />;
    case "admissions":
      return <StudentListReport report="admissions" />;
    case "guardians":
      return <GuardianReport />;
    case "history":
      return <HistoryReport />;
    case "login-credentials":
      return <LoginReport />;
    case "class-subjects":
      return <ClassSubjectReport />;
    case "siblings":
      return <SiblingReport />;
    case "profiles":
      return <ProfileReport />;
    case "gender-ratio":
      return <GenderRatio />;
    case "teacher-ratio":
      return <TeacherRatio />;
    case "online-admissions":
      return <OnlineAdmissionReport />;
  }
}

/* ------------------------------------ Shared bits ------------------------------------ */

function FilterField({ label, id, children }: { label: string; id: string; children: ReactNode }) {
  return (
    <div className="space-y-1">
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </Label>
      {children}
    </div>
  );
}

function ChoiceFilter({
  id,
  label,
  value,
  onChange,
  options,
}: {
  id: string;
  label: string;
  value: string | undefined;
  onChange: (value: string | undefined) => void;
  options: { value: string; label: string }[];
}) {
  const t = useTranslations("studentReports");
  return (
    <FilterField label={label} id={id}>
      <Select value={value ?? ANY} onValueChange={(v) => onChange(v === ANY ? undefined : v)}>
        <SelectTrigger id={id} className="w-40">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={ANY}>{t("any")}</SelectItem>
          {options.map((o) => (
            <SelectItem key={o.value} value={o.value}>
              {o.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </FilterField>
  );
}

function ClassFilter({
  report,
  value,
  onChange,
}: {
  report: string;
  value: number | null;
  onChange: (v: number | null) => void;
}) {
  const t = useTranslations("studentReports");
  return (
    <FilterField label={t("class_section")} id={`${report}-class`}>
      <div className="w-56">
        <ClassSectionPicker value={value} onChange={onChange} aria-label={t("class_section")} />
      </div>
    </FilterField>
  );
}

function CsvButton({ report, query }: { report: StudentReportKey; query: QueryParams }) {
  const t = useTranslations("studentReports");
  const [busy, setBusy] = useState(false);
  return (
    <Button
      variant="outline"
      size="sm"
      disabled={busy}
      className="print:hidden"
      onClick={async () => {
        setBusy(true);
        try {
          await studentReportsApi.csv(report, query);
        } catch (error) {
          toast.error(isApiError(error) ? error.message : t("export_failed"));
        } finally {
          setBusy(false);
        }
      }}
    >
      <Download aria-hidden />
      {t("download_csv")}
    </Button>
  );
}

/** A paged report: server pagination/search, filters, server CSV of all rows. */
function PagedReport<T>({
  report,
  columns,
  filters,
  toolbar,
  above,
}: {
  report: StudentReportKey;
  /** Static columns, or built from the current page (e.g. its custom-field columns). */
  columns: ColumnDef<T>[] | ((page: Page<T> | undefined) => ColumnDef<T>[]);
  filters: QueryParams;
  toolbar?: ReactNode;
  above?: (page: Page<T> | undefined) => ReactNode;
}) {
  const t = useTranslations("studentReports");
  const table = useDataTableState();
  const query = useStudentReport<Page<T>>(report, { ...table.params, ...filters });
  const resolved = useMemo(
    () => (typeof columns === "function" ? columns(query.data) : columns),
    [columns, query.data],
  );
  return (
    <div className="space-y-3">
      {above?.(query.data)}
      <DataTable
        label={t(`reports.${report}`)}
        columns={resolved}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName={report}
        toolbar={
          <div className="flex flex-wrap items-end gap-3">
            {toolbar}
            <CsvButton report={report} query={{ ...filters, q: table.params.q }} />
          </div>
        }
      />
    </div>
  );
}

function useStudentFilters(report: string, { dates = false } = {}) {
  const t = useTranslations("studentReports");
  const tStudents = useTranslations("students");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [gender, setGender] = useState<string | undefined>();
  const [status, setStatus] = useState<string | undefined>("active");
  const [rte, setRte] = useState<string | undefined>();
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const filters: QueryParams = {
    class_section_id: classSectionId ?? undefined,
    gender,
    status: status ?? "all",
    is_rte: rte,
    ...(dates ? { date_from: from ?? undefined, date_to: to ?? undefined } : {}),
  };
  const toolbar = (
    <>
      <ClassFilter report={report} value={classSectionId} onChange={setClassSectionId} />
      <ChoiceFilter
        id={`${report}-gender`}
        label={t("gender")}
        value={gender}
        onChange={setGender}
        options={["male", "female", "other"].map((g) => ({
          value: g,
          label: tStudents(`gender_${g}`),
        }))}
      />
      <ChoiceFilter
        id={`${report}-status`}
        label={t("status")}
        value={status}
        onChange={setStatus}
        options={["active", "disabled"].map((s) => ({ value: s, label: t(`statuses.${s}`) }))}
      />
      <ChoiceFilter
        id={`${report}-rte`}
        label={t("rte")}
        value={rte}
        onChange={setRte}
        options={[
          { value: "true", label: t("yes") },
          { value: "false", label: t("no") },
        ]}
      />
      {dates ? (
        <>
          <FilterField label={t("date_from")} id={`${report}-from`}>
            <DatePicker id={`${report}-from`} value={from} onChange={setFrom} />
          </FilterField>
          <FilterField label={t("date_to")} id={`${report}-to`}>
            <DatePicker id={`${report}-to`} value={to} onChange={setTo} />
          </FilterField>
        </>
      ) : null}
    </>
  );
  return { filters, toolbar };
}

function StudentCell({ name, admissionNo }: { name: string; admissionNo: string }) {
  return (
    <div>
      <p className="font-medium">{name}</p>
      <p className="text-xs text-muted-foreground">{admissionNo}</p>
    </div>
  );
}

/* ------------------------------------ Reports ------------------------------------ */

function StudentListReport({ report }: { report: "students" | "admissions" }) {
  const t = useTranslations("studentReports");
  const tCommon = useTranslations("common");
  const tStudents = useTranslations("students");
  const { filters, toolbar } = useStudentFilters(report, { dates: report === "admissions" });
  const base = useMemo<ColumnDef<StudentReportRow>[]>(
    () => [
      {
        id: "first_name",
        header: t("student"),
        enableSorting: true,
        enableHiding: false,
        meta: { label: t("student"), csv: (r) => `${r.full_name} (${r.admission_no})` },
        cell: ({ row }) => (
          <StudentCell name={row.original.full_name} admissionNo={row.original.admission_no} />
        ),
      },
      { id: "class", accessorKey: "class_section_label", header: t("class_section") },
      { id: "roll_no", accessorKey: "roll_no", header: t("roll_no"), enableSorting: true },
      {
        id: "gender",
        accessorKey: "gender",
        header: t("gender"),
        cell: ({ row }) => (row.original.gender ? tStudents(`gender_${row.original.gender}`) : "—"),
      },
      {
        id: "date_of_birth",
        accessorKey: "date_of_birth",
        header: t("date_of_birth"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.date_of_birth} />,
      },
      {
        id: "admission_date",
        accessorKey: "admission_date",
        header: t("admission_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.admission_date} />,
      },
      { id: "category", accessorKey: "category", header: t("category") },
      { id: "mobile_no", accessorKey: "mobile_no", header: t("mobile") },
      { id: "guardian", accessorKey: "guardian_name", header: t("guardian") },
      { id: "guardian_phone", accessorKey: "guardian_phone", header: t("guardian_phone") },
      {
        id: "is_rte",
        accessorKey: "is_rte",
        header: t("rte"),
        cell: ({ row }) => (row.original.is_rte ? tCommon("yes") : tCommon("no")),
      },
    ],
    [t, tCommon, tStudents],
  );
  const columns = useCallback(
    (page: Page<StudentReportRow> | undefined): ColumnDef<StudentReportRow>[] => [
      ...base,
      ...((page as StudentReportPage | undefined)?.custom_columns ?? []).map<
        ColumnDef<StudentReportRow>
      >((c) => ({
        id: `custom:${c.key}`,
        header: c.label,
        meta: {
          label: c.label,
          csv: (r) => formatCustomValue(r.custom_fields[c.key], tCommon("yes"), tCommon("no")),
        },
        cell: ({ row }) =>
          formatCustomValue(row.original.custom_fields[c.key], tCommon("yes"), tCommon("no")) ||
          "—",
      })),
    ],
    [base, tCommon],
  );
  return (
    <PagedReport<StudentReportRow>
      report={report}
      columns={columns}
      filters={filters}
      toolbar={toolbar}
    />
  );
}

function GuardianReport() {
  const t = useTranslations("studentReports");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const columns = useMemo<ColumnDef<GuardianReportRow>[]>(
    () => [
      {
        id: "first_name",
        header: t("student"),
        enableSorting: true,
        enableHiding: false,
        meta: { label: t("student"), csv: (r) => `${r.full_name} (${r.admission_no})` },
        cell: ({ row }) => (
          <StudentCell name={row.original.full_name} admissionNo={row.original.admission_no} />
        ),
      },
      { id: "class", accessorKey: "class_section_label", header: t("class_section") },
      { id: "guardian", accessorKey: "guardian_name", header: t("guardian") },
      { id: "relation", accessorKey: "guardian_relation", header: t("relation") },
      { id: "guardian_phone", accessorKey: "guardian_phone", header: t("guardian_phone") },
      { id: "guardian_email", accessorKey: "guardian_email", header: t("guardian_email") },
      { id: "father", accessorKey: "father_name", header: t("father") },
      { id: "father_phone", accessorKey: "father_phone", header: t("father_phone") },
      { id: "mother", accessorKey: "mother_name", header: t("mother") },
      { id: "mother_phone", accessorKey: "mother_phone", header: t("mother_phone") },
    ],
    [t],
  );
  return (
    <PagedReport<GuardianReportRow>
      report="guardians"
      columns={columns}
      filters={{ class_section_id: classSectionId ?? undefined }}
      toolbar={
        <ClassFilter report="guardians" value={classSectionId} onChange={setClassSectionId} />
      }
    />
  );
}

function HistoryReport() {
  const t = useTranslations("studentReports");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [year, setYear] = useState("");
  const columns = useMemo<ColumnDef<HistoryRow>[]>(
    () => [
      {
        id: "first_name",
        header: t("student"),
        enableSorting: true,
        enableHiding: false,
        meta: { label: t("student"), csv: (r) => `${r.full_name} (${r.admission_no})` },
        cell: ({ row }) => (
          <StudentCell name={row.original.full_name} admissionNo={row.original.admission_no} />
        ),
      },
      {
        id: "admission_date",
        accessorKey: "admission_date",
        header: t("admission_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.admission_date} />,
      },
      { id: "current", accessorKey: "current_class_section_label", header: t("current_class") },
      {
        id: "history",
        header: t("history"),
        meta: {
          label: t("history"),
          csv: (r) =>
            r.enrollments
              .map((e) => `${e.academic_year_name}: ${e.class_section_label}`)
              .join("; "),
        },
        cell: ({ row }) => (
          <ol className="space-y-0.5 text-sm">
            {row.original.enrollments.map((e) => (
              <li key={e.academic_year_id}>
                <span className="font-medium">{e.academic_year_name}</span> ·{" "}
                {e.class_section_label}
                {e.roll_no ? ` (#${e.roll_no})` : ""}{" "}
                <span className="text-xs text-muted-foreground">{t(`enrollment.${e.status}`)}</span>
              </li>
            ))}
          </ol>
        ),
      },
    ],
    [t],
  );
  const admissionYear = /^\d{4}$/.test(year) ? Number(year) : undefined;
  return (
    <PagedReport<HistoryRow>
      report="history"
      columns={columns}
      filters={{ class_section_id: classSectionId ?? undefined, admission_year: admissionYear }}
      toolbar={
        <>
          <ClassFilter report="history" value={classSectionId} onChange={setClassSectionId} />
          <FilterField label={t("admission_year")} id="history-year">
            <Input
              id="history-year"
              className="w-28"
              inputMode="numeric"
              dir="ltr"
              maxLength={4}
              value={year}
              onChange={(e) => setYear(e.target.value.replace(/\D/g, ""))}
            />
          </FilterField>
        </>
      }
    />
  );
}

function LoginCell({ info }: { info: LoginInfo | null }) {
  const t = useTranslations("studentReports");
  if (!info) return <span className="text-muted-foreground">{t("no_login")}</span>;
  return (
    <div className="space-y-0.5">
      <p className="font-mono text-sm" dir="ltr">
        {info.username}
      </p>
      <div className="flex flex-wrap items-center gap-1">
        <StatusBadge status={info.is_active ? "active" : "disabled"} />
        {info.must_change_password ? <Badge variant="outline">{t("must_change")}</Badge> : null}
      </div>
      <p className="text-xs text-muted-foreground">
        {info.last_login_at ? (
          <>
            {t("last_login")}: <DateText value={info.last_login_at} withTime />
          </>
        ) : (
          t("never_logged_in")
        )}
      </p>
    </div>
  );
}

function LoginReport() {
  const t = useTranslations("studentReports");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const columns = useMemo<ColumnDef<LoginReportRow>[]>(
    () => [
      {
        id: "first_name",
        header: t("student"),
        enableSorting: true,
        enableHiding: false,
        meta: { label: t("student"), csv: (r) => `${r.full_name} (${r.admission_no})` },
        cell: ({ row }) => (
          <StudentCell name={row.original.full_name} admissionNo={row.original.admission_no} />
        ),
      },
      { id: "class", accessorKey: "class_section_label", header: t("class_section") },
      {
        id: "student_login",
        header: t("student_login"),
        meta: { label: t("student_login"), csv: (r) => r.student_login?.username ?? "" },
        cell: ({ row }) => <LoginCell info={row.original.student_login} />,
      },
      {
        id: "parent_login",
        header: t("parent_login"),
        meta: { label: t("parent_login"), csv: (r) => r.parent_login?.username ?? "" },
        cell: ({ row }) => <LoginCell info={row.original.parent_login} />,
      },
    ],
    [t],
  );
  return (
    <PagedReport<LoginReportRow>
      report="login-credentials"
      columns={columns}
      filters={{ class_section_id: classSectionId ?? undefined }}
      above={() => <p className="text-sm text-muted-foreground">{t("no_passwords_hint")}</p>}
      toolbar={
        <ClassFilter
          report="login-credentials"
          value={classSectionId}
          onChange={setClassSectionId}
        />
      }
    />
  );
}

function ClassSubjectReport() {
  const t = useTranslations("studentReports");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const columns = useMemo<ColumnDef<ClassSubjectRow>[]>(
    () => [
      { id: "class", accessorKey: "class_section_label", header: t("class_section") },
      {
        id: "subject",
        header: t("subject"),
        enableHiding: false,
        meta: { label: t("subject"), csv: (r) => r.subject_name },
        cell: ({ row }) => (
          <span>
            {row.original.subject_name}
            {row.original.subject_code ? (
              <span className="text-xs text-muted-foreground"> ({row.original.subject_code})</span>
            ) : null}
          </span>
        ),
      },
      { id: "type", accessorKey: "subject_type", header: t("subject_type") },
      {
        id: "teachers",
        header: t("teachers"),
        meta: { label: t("teachers"), csv: (r) => r.teachers.join(", ") },
        cell: ({ row }) => row.original.teachers.join(", ") || "—",
      },
      { id: "periods", accessorKey: "periods_per_week", header: t("periods_per_week") },
    ],
    [t],
  );
  return (
    <PagedReport<ClassSubjectRow>
      report="class-subjects"
      columns={columns}
      filters={{ class_section_id: classSectionId ?? undefined }}
      toolbar={
        <ClassFilter report="class-subjects" value={classSectionId} onChange={setClassSectionId} />
      }
    />
  );
}

function SiblingReport() {
  const t = useTranslations("studentReports");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const columns = useMemo<ColumnDef<SiblingRow>[]>(
    () => [
      {
        id: "guardian",
        header: t("guardian"),
        enableHiding: false,
        meta: { label: t("guardian"), csv: (r) => r.guardian_name },
        cell: ({ row }) => (
          <div>
            <p className="font-medium">{row.original.guardian_name}</p>
            <p className="text-xs text-muted-foreground" dir="ltr">
              {row.original.guardian_phone ?? ""}
            </p>
          </div>
        ),
      },
      { id: "count", accessorKey: "child_count", header: t("children_count") },
      {
        id: "children",
        header: t("children"),
        meta: {
          label: t("children"),
          csv: (r) => r.children.map((c) => `${c.full_name} (${c.admission_no})`).join("; "),
        },
        cell: ({ row }) => (
          <ul className="space-y-0.5 text-sm">
            {row.original.children.map((c) => (
              <li key={c.student_id}>
                {c.full_name}{" "}
                <span className="text-xs text-muted-foreground">
                  {c.admission_no}
                  {c.class_section_label ? ` · ${c.class_section_label}` : ""}
                </span>
              </li>
            ))}
          </ul>
        ),
      },
    ],
    [t],
  );
  return (
    <PagedReport<SiblingRow>
      report="siblings"
      columns={columns}
      filters={{ class_section_id: classSectionId ?? undefined }}
      toolbar={
        <ClassFilter report="siblings" value={classSectionId} onChange={setClassSectionId} />
      }
    />
  );
}

function ProfileReport() {
  const t = useTranslations("studentReports");
  const tFields = useTranslations("studentReports.profile_fields");
  const tCommon = useTranslations("common");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const query = useStudentReport<ProfilePage>(
    "profiles",
    { class_section_id: classSectionId ?? undefined, page, size: 50 },
    classSectionId !== null,
  );
  const data = query.data;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3 print:hidden">
        <ClassFilter
          report="profiles"
          value={classSectionId}
          onChange={(v) => {
            setClassSectionId(v);
            setPage(1);
          }}
        />
        {classSectionId !== null ? (
          <>
            <Button variant="outline" size="sm" onClick={() => window.print()}>
              <Printer aria-hidden />
              {t("print")}
            </Button>
            <CsvButton report="profiles" query={{ class_section_id: classSectionId }} />
          </>
        ) : null}
      </div>
      {classSectionId === null ? (
        <EmptyState title={t("pick_class_first")} />
      ) : query.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : !data || data.items.length === 0 ? (
        <EmptyState title={t("no_rows")} />
      ) : (
        <>
          <div className="grid gap-4 print:block">
            {data.items.map((row) => (
              <Card
                key={row.student_id}
                className="break-inside-avoid print:mb-4 print:shadow-none"
              >
                <CardContent className="space-y-4">
                  <div className="flex items-center gap-3">
                    <Avatar className="size-14">
                      {row.photo_url ? <AvatarImage src={row.photo_url} alt="" /> : null}
                      <AvatarFallback>{row.full_name.slice(0, 2).toUpperCase()}</AvatarFallback>
                    </Avatar>
                    <div>
                      <p className="text-lg font-semibold">{row.full_name}</p>
                      <p className="text-sm text-muted-foreground">
                        {row.admission_no}
                        {row.class_section_label ? ` · ${row.class_section_label}` : ""}
                        {row.roll_no ? ` · #${row.roll_no}` : ""}
                      </p>
                    </div>
                  </div>
                  <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
                    {[
                      ...data.fields.map((key) => ({ key, label: tFields(key) })),
                      ...data.custom_columns.map((c) => ({
                        key: `custom:${c.key}`,
                        label: c.label,
                      })),
                    ].map(({ key, label }) => (
                      <div key={key} className="min-w-0">
                        <dt className="text-xs text-muted-foreground">{label}</dt>
                        <dd className="break-words">
                          {formatCustomValue(row.values[key], tCommon("yes"), tCommon("no")) || "—"}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </CardContent>
              </Card>
            ))}
          </div>
          {data.total > data.size ? (
            <div className="flex items-center justify-end gap-2 print:hidden">
              <Button
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => setPage(page - 1)}
              >
                {t("previous")}
              </Button>
              <span className="text-sm text-muted-foreground">
                {t("page_of", { page, pages: Math.ceil(data.total / data.size) })}
              </span>
              <Button
                variant="outline"
                size="sm"
                disabled={page * data.size >= data.total}
                onClick={() => setPage(page + 1)}
              >
                {t("next")}
              </Button>
            </div>
          ) : null}
        </>
      )}
    </div>
  );
}

function SummaryTable({
  caption,
  headers,
  rows,
  totals,
}: {
  caption: string;
  headers: string[];
  rows: ReactNode[][];
  totals: ReactNode[];
}) {
  return (
    <div className="rounded-lg border">
      <Table>
        <caption className="sr-only">{caption}</caption>
        <TableHeader>
          <TableRow>
            {headers.map((h, i) => (
              <TableHead key={h} className={i === 0 ? undefined : "text-end"}>
                {h}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((cells, r) => (
            <TableRow key={r}>
              {cells.map((c, i) => (
                <TableCell key={i} className={i === 0 ? undefined : "text-end tabular-nums"}>
                  {c}
                </TableCell>
              ))}
            </TableRow>
          ))}
          <TableRow className="font-semibold">
            {totals.map((c, i) => (
              <TableCell key={i} className={i === 0 ? undefined : "text-end tabular-nums"}>
                {c}
              </TableCell>
            ))}
          </TableRow>
        </TableBody>
      </Table>
    </div>
  );
}

function RatioShell({
  report,
  isPending,
  error,
  onRetry,
  empty,
  children,
}: {
  report: StudentReportKey;
  isPending: boolean;
  error: unknown;
  onRetry: () => void;
  empty: boolean;
  children: ReactNode;
}) {
  const t = useTranslations("studentReports");
  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <CsvButton report={report} query={{}} />
      </div>
      {isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : error ? (
        <ErrorState error={error} onRetry={onRetry} />
      ) : empty ? (
        <EmptyState title={t("no_rows")} />
      ) : (
        children
      )}
    </div>
  );
}

function GenderRatio() {
  const t = useTranslations("studentReports");
  const query = useStudentReport<GenderRatioReport>("gender-ratio", {});
  const data = query.data;
  const cells = (r: GenderRatioReport["totals"], label?: string) => [
    label ?? r.class_section_label,
    r.male,
    r.female,
    r.other,
    r.unspecified,
    r.total,
    r.boys_to_girls ?? "—",
  ];
  return (
    <RatioShell
      report="gender-ratio"
      isPending={query.isPending}
      error={query.error}
      onRetry={() => void query.refetch()}
      empty={!data || data.rows.length === 0}
    >
      {data ? (
        <SummaryTable
          caption={t("reports.gender-ratio")}
          headers={[
            t("class_section"),
            t("male"),
            t("female"),
            t("other"),
            t("unspecified"),
            t("total"),
            t("boys_to_girls"),
          ]}
          rows={data.rows.map((r) => cells(r))}
          totals={cells(data.totals, t("total"))}
        />
      ) : null}
    </RatioShell>
  );
}

function TeacherRatio() {
  const t = useTranslations("studentReports");
  const query = useStudentReport<TeacherRatioReport>("teacher-ratio", {});
  const data = query.data;
  const cells = (r: TeacherRatioReport["totals"], label?: string) => [
    label ?? r.class_section_label,
    r.students,
    r.teachers,
    r.students_per_teacher ?? "—",
    r.ratio ?? "—",
  ];
  return (
    <RatioShell
      report="teacher-ratio"
      isPending={query.isPending}
      error={query.error}
      onRetry={() => void query.refetch()}
      empty={!data || data.rows.length === 0}
    >
      {data ? (
        <>
          <p className="text-sm text-muted-foreground">{t("teacher_ratio_hint")}</p>
          <SummaryTable
            caption={t("reports.teacher-ratio")}
            headers={[
              t("class_section"),
              t("students"),
              t("teachers"),
              t("students_per_teacher"),
              t("ratio"),
            ]}
            rows={data.rows.map((r) => cells(r))}
            totals={cells(data.totals, t("total"))}
          />
        </>
      ) : null}
    </RatioShell>
  );
}

function OnlineAdmissionReport() {
  const t = useTranslations("studentReports");
  const tAdmissions = useTranslations("admissions");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [status, setStatus] = useState<string | undefined>();
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const columns = useMemo<ColumnDef<AdmissionListItem>[]>(
    () => [
      {
        id: "reference_no",
        accessorKey: "reference_no",
        header: t("reference"),
        enableSorting: true,
        cell: ({ row }) => (
          <span className="font-mono text-sm" dir="ltr">
            {row.original.reference_no}
          </span>
        ),
      },
      { id: "first_name", accessorKey: "full_name", header: t("applicant"), enableSorting: true },
      { id: "class", accessorKey: "class_section_label", header: t("class_section") },
      { id: "guardian", accessorKey: "guardian_name", header: t("guardian") },
      { id: "guardian_phone", accessorKey: "guardian_phone", header: t("guardian_phone") },
      {
        id: "submitted_at",
        accessorKey: "submitted_at",
        header: t("submitted"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.submitted_at} withTime />,
      },
      {
        id: "status",
        accessorKey: "status",
        header: t("status"),
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
    ],
    [t],
  );
  return (
    <PagedReport<AdmissionListItem>
      report="online-admissions"
      columns={columns}
      filters={{
        class_section_id: classSectionId ?? undefined,
        status,
        date_from: from ?? undefined,
        date_to: to ?? undefined,
      }}
      above={(page) =>
        page ? (
          <div className="flex flex-wrap gap-2">
            {Object.entries((page as OnlineAdmissionPage).status_counts ?? {}).map(([s, n]) => (
              <Badge key={s} variant="outline">
                {tAdmissions.has(`status_${s}`) ? tAdmissions(`status_${s}`) : s}: {n}
              </Badge>
            ))}
          </div>
        ) : null
      }
      toolbar={
        <>
          <ClassFilter
            report="online-admissions"
            value={classSectionId}
            onChange={setClassSectionId}
          />
          <ChoiceFilter
            id="online-admissions-status"
            label={t("status")}
            value={status}
            onChange={setStatus}
            options={["submitted", "approved", "rejected"].map((s) => ({
              value: s,
              label: tAdmissions.has(`status_${s}`) ? tAdmissions(`status_${s}`) : s,
            }))}
          />
          <FilterField label={t("date_from")} id="online-admissions-from">
            <DatePicker id="online-admissions-from" value={from} onChange={setFrom} />
          </FilterField>
          <FilterField label={t("date_to")} id="online-admissions-to">
            <DatePicker id="online-admissions-to" value={to} onChange={setTo} />
          </FilterField>
        </>
      }
    />
  );
}
