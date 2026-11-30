"use client";

import { format } from "date-fns";
import { Download, Plus, Save } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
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
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, usePermission } from "@/lib/permissions";

import {
  hrApi,
  useAttendanceGrid,
  useAttendanceTypes,
  useHrMutation,
  useMasterOptions,
} from "../api";
import {
  ATTENDANCE_CATEGORIES,
  type AttendanceCategory,
  type AttendanceEntryInput,
} from "../schemas";
import { AttendanceRegister } from "./attendance-register";
import { MonthPicker, currentYearMonth } from "./month-picker";

const ALL = "all";

function DepartmentSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const t = useTranslations("hr");
  const departments = useMasterOptions("departments");
  return (
    <Select value={value} onValueChange={onChange}>
      <SelectTrigger className="w-full sm:w-48" aria-label={t("department")}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{t("all_departments")}</SelectItem>
        {(departments.data ?? []).map((d) => (
          <SelectItem key={d.id} value={String(d.id)}>
            {d.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export function StaffAttendancePage() {
  const t = useTranslations("hr");
  const canReport = usePermission("staff_attendance_report", "view");
  return (
    <RequirePermission perm="staff_attendance:view">
      <PageHeader title={t("staff_attendance")} description={t("staff_attendance_description")} />
      <Tabs defaultValue="mark" className="space-y-4">
        <TabsList>
          <TabsTrigger value="mark">{t("mark_attendance")}</TabsTrigger>
          {canReport ? (
            <TabsTrigger value="register">{t("attendance_register")}</TabsTrigger>
          ) : null}
          <TabsTrigger value="types">{t("attendance_types")}</TabsTrigger>
        </TabsList>
        <TabsContent value="mark">
          <MarkAttendance />
        </TabsContent>
        <TabsContent value="register">
          <RegisterTab />
        </TabsContent>
        <TabsContent value="types">
          <AttendanceTypesTab />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

type Draft = Record<number, AttendanceEntryInput>;

function MarkAttendance() {
  const t = useTranslations("hr");
  const [day, setDay] = useState(() => format(new Date(), "yyyy-MM-dd"));
  const [department, setDepartment] = useState(ALL);
  const grid = useAttendanceGrid({
    date: day,
    department_id: department === ALL ? undefined : Number(department),
  });
  const canAdd = usePermission("staff_attendance", "add");
  const canEdit = usePermission("staff_attendance", "edit");
  const [draft, setDraft] = useState<Draft>({});
  const saveMutation = useHrMutation((body: { date: string; entries: AttendanceEntryInput[] }) =>
    hrApi.saveAttendance(body),
  );

  useEffect(() => {
    if (!grid.data) return;
    const present = grid.data.types.find((ty) => ty.category === "present");
    const onLeave = grid.data.types.find((ty) => ty.category === "leave");
    const next: Draft = {};
    for (const row of grid.data.rows) {
      const fallback = row.on_leave ? onLeave?.id : present?.id;
      const typeId = row.attendance_type_id ?? fallback;
      if (typeId === undefined) continue;
      next[row.staff_id] = {
        staff_id: row.staff_id,
        attendance_type_id: typeId,
        in_time: row.in_time?.slice(0, 5) ?? null,
        out_time: row.out_time?.slice(0, 5) ?? null,
        remark: row.remark ?? "",
      };
    }
    setDraft(next);
  }, [grid.data]);

  const readOnly = grid.data?.already_marked ? !canEdit : !canAdd;
  const update = (staffId: number, patch: Partial<AttendanceEntryInput>) =>
    setDraft((d) => {
      const current = d[staffId];
      return current ? { ...d, [staffId]: { ...current, ...patch } } : d;
    });

  const save = () => {
    const entries = Object.values(draft).map((e) => ({
      ...e,
      in_time: e.in_time || null,
      out_time: e.out_time || null,
      remark: e.remark || null,
    }));
    saveMutation.mutate(
      { date: day, entries },
      {
        onSuccess: (result) =>
          toast.success(
            t("attendance_saved", { created: result.created, updated: result.updated }),
          ),
      },
    );
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <div className="space-y-1">
          <Label>{t("date")}</Label>
          <DatePicker value={day} onChange={(v) => v && setDay(v)} />
        </div>
        <DepartmentSelect value={department} onChange={setDepartment} />
        {grid.data && grid.data.types.length ? (
          <Select
            onValueChange={(typeId) =>
              setDraft((d) =>
                Object.fromEntries(
                  Object.entries(d).map(([k, v]) => [
                    k,
                    { ...v, attendance_type_id: Number(typeId) },
                  ]),
                ),
              )
            }
          >
            <SelectTrigger
              className="w-full sm:w-48"
              aria-label={t("mark_all_as")}
              disabled={readOnly}
            >
              <SelectValue placeholder={t("mark_all_as")} />
            </SelectTrigger>
            <SelectContent>
              {grid.data.types.map((ty) => (
                <SelectItem key={ty.id} value={String(ty.id)}>
                  {ty.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        ) : null}
        <Button
          className="ms-auto"
          disabled={readOnly || saveMutation.isPending || !Object.keys(draft).length}
          onClick={save}
        >
          <Save className="size-4" aria-hidden />
          {t("save_attendance")}
        </Button>
      </div>
      {grid.data?.is_weekend ? (
        <Alert>
          <AlertDescription>{t("weekend_notice")}</AlertDescription>
        </Alert>
      ) : null}
      {grid.data?.already_marked ? (
        <p className="text-sm text-muted-foreground">{t("already_marked")}</p>
      ) : null}
      {grid.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : grid.error ? (
        <ErrorState error={grid.error} onRetry={() => void grid.refetch()} />
      ) : grid.data.rows.length === 0 ? (
        <EmptyState title={t("no_staff_found")} />
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table aria-label={t("mark_attendance")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("staff")}</TableHead>
                <TableHead>{t("attendance")}</TableHead>
                <TableHead>{t("in_time")}</TableHead>
                <TableHead>{t("out_time")}</TableHead>
                <TableHead>{t("remark")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {grid.data.rows.map((row) => {
                const entry = draft[row.staff_id];
                return (
                  <TableRow key={row.staff_id}>
                    <TableCell>
                      <span className="font-medium">{row.full_name}</span>
                      <span className="block text-xs text-muted-foreground">
                        {row.employee_id}
                        {row.role ? ` · ${row.role}` : ""}
                      </span>
                      {row.on_leave ? <Badge variant="outline">{t("on_leave")}</Badge> : null}
                    </TableCell>
                    <TableCell>
                      <Select
                        value={entry ? String(entry.attendance_type_id) : ""}
                        onValueChange={(v) =>
                          update(row.staff_id, { attendance_type_id: Number(v) })
                        }
                        disabled={readOnly}
                      >
                        <SelectTrigger
                          className="w-36"
                          aria-label={t("attendance_for", { name: row.full_name })}
                        >
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {grid.data.types.map((ty) => (
                            <SelectItem key={ty.id} value={String(ty.id)}>
                              {ty.name}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </TableCell>
                    <TableCell>
                      <Input
                        type="time"
                        className="w-28"
                        aria-label={t("in_time")}
                        disabled={readOnly}
                        value={entry?.in_time ?? ""}
                        onChange={(e) => update(row.staff_id, { in_time: e.target.value })}
                      />
                    </TableCell>
                    <TableCell>
                      <Input
                        type="time"
                        className="w-28"
                        aria-label={t("out_time")}
                        disabled={readOnly}
                        value={entry?.out_time ?? ""}
                        onChange={(e) => update(row.staff_id, { out_time: e.target.value })}
                      />
                    </TableCell>
                    <TableCell>
                      <Input
                        className="min-w-40"
                        aria-label={t("remark")}
                        maxLength={255}
                        disabled={readOnly}
                        value={entry?.remark ?? ""}
                        onChange={(e) => update(row.staff_id, { remark: e.target.value })}
                      />
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}

function RegisterTab() {
  const t = useTranslations("hr");
  const [period, setPeriod] = useState<{ year: number; month: number | null }>(currentYearMonth());
  const [department, setDepartment] = useState(ALL);
  const month = period.month ?? 1;
  const departmentId = department === ALL ? undefined : Number(department);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <MonthPicker value={period} onChange={setPeriod} />
        <DepartmentSelect value={department} onChange={setDepartment} />
        <Button
          variant="outline"
          className="ms-auto"
          onClick={() =>
            void hrApi.attendanceReportCsv({
              year: period.year,
              month,
              department_id: departmentId,
            })
          }
        >
          <Download className="size-4" aria-hidden />
          {t("export_csv")}
        </Button>
      </div>
      <AttendanceRegister year={period.year} month={month} departmentId={departmentId} />
    </div>
  );
}

function AttendanceTypesTab() {
  const t = useTranslations("hr");
  const types = useAttendanceTypes();
  const createType = useHrMutation(hrApi.createAttendanceType);
  const toggleType = useHrMutation(({ id, is_active }: { id: number; is_active: boolean }) =>
    hrApi.updateAttendanceType(id, { is_active }),
  );
  const canEdit = usePermission("staff_attendance", "edit");
  const [draft, setDraft] = useState<{ name: string; code: string; category: AttendanceCategory }>({
    name: "",
    code: "",
    category: "present",
  });
  const categories = useMemo(
    () => ATTENDANCE_CATEGORIES.map((c) => ({ value: c, label: t(`category_${c}`) })),
    [t],
  );

  if (types.isPending) return <Skeleton className="h-40 w-full" />;
  if (types.error) return <ErrorState error={types.error} onRetry={() => void types.refetch()} />;
  return (
    <div className="space-y-4">
      <Can perm="staff_attendance:edit">
        <div className="flex flex-wrap items-end gap-2">
          <div className="space-y-1">
            <Label htmlFor="at-name">{t("name")}</Label>
            <Input
              id="at-name"
              value={draft.name}
              maxLength={50}
              onChange={(e) => setDraft({ ...draft, name: e.target.value })}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="at-code">{t("code")}</Label>
            <Input
              id="at-code"
              className="w-24"
              value={draft.code}
              maxLength={10}
              onChange={(e) => setDraft({ ...draft, code: e.target.value })}
            />
          </div>
          <Select
            value={draft.category}
            onValueChange={(v) => setDraft({ ...draft, category: v as AttendanceCategory })}
          >
            <SelectTrigger className="w-40" aria-label={t("category")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {categories.map((c) => (
                <SelectItem key={c.value} value={c.value}>
                  {c.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Button
            disabled={!draft.name.trim() || !draft.code.trim()}
            onClick={() =>
              createType.mutate(
                { ...draft, sort_order: types.data.length },
                {
                  onSuccess: () => {
                    toast.success(t("saved"));
                    setDraft({ name: "", code: "", category: "present" });
                  },
                },
              )
            }
          >
            <Plus className="size-4" aria-hidden />
            {t("add_attendance_type")}
          </Button>
        </div>
      </Can>
      <div className="rounded-md border">
        <Table aria-label={t("attendance_types")}>
          <TableHeader>
            <TableRow>
              <TableHead>{t("name")}</TableHead>
              <TableHead>{t("code")}</TableHead>
              <TableHead>{t("category")}</TableHead>
              <TableHead>{t("active")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {types.data.map((ty) => (
              <TableRow key={ty.id}>
                <TableCell>{ty.name}</TableCell>
                <TableCell className="font-mono">{ty.code}</TableCell>
                <TableCell>{t(`category_${ty.category}`)}</TableCell>
                <TableCell>
                  {canEdit ? (
                    <Switch
                      aria-label={t("active")}
                      checked={ty.is_active}
                      onCheckedChange={(checked) =>
                        toggleType.mutate({ id: ty.id, is_active: checked })
                      }
                    />
                  ) : (
                    <StatusBadge status={ty.is_active ? "active" : "inactive"} />
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
