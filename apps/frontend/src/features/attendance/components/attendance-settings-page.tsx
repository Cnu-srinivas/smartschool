"use client";

import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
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
import { usePermission } from "@/lib/permissions";

import {
  useAttendanceClassSections,
  useAttendanceSettings,
  useAttendanceTypes,
  useCreateHoliday,
  useDeleteAttendanceType,
  useDeleteHoliday,
  useHolidays,
  useSaveAttendanceType,
  useSectionSettings,
  useUpdateAttendanceSettings,
  useUpdateSectionSetting,
} from "../api";
import type { AttendanceType, AttendanceTypeInput } from "../schemas";
import { OptionSelect } from "./option-select";

function Loading() {
  return (
    <div className="flex flex-col gap-2">
      {Array.from({ length: 4 }, (_, i) => (
        <Skeleton key={i} className="h-9 w-full" />
      ))}
    </div>
  );
}

export function AttendanceSettingsPage() {
  const t = useTranslations("attendance");
  return (
    <RequirePermission perm="student_attendance:view">
      <PageHeader title={t("settings_title")} description={t("settings_description")} />
      <Tabs defaultValue="general">
        <TabsList>
          <TabsTrigger value="general">{t("tab_general")}</TabsTrigger>
          <TabsTrigger value="types">{t("tab_types")}</TabsTrigger>
          <TabsTrigger value="holidays">{t("tab_holidays")}</TabsTrigger>
          <TabsTrigger value="cutoffs">{t("tab_cutoffs")}</TabsTrigger>
        </TabsList>
        <TabsContent value="general">
          <GeneralSettings />
        </TabsContent>
        <TabsContent value="types">
          <TypesSettings />
        </TabsContent>
        <TabsContent value="holidays">
          <HolidaySettings />
        </TabsContent>
        <TabsContent value="cutoffs">
          <CutoffSettings />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

const WEEKDAYS = [0, 1, 2, 3, 4, 5, 6] as const;

function GeneralSettings() {
  const t = useTranslations("attendance");
  const query = useAttendanceSettings();
  const update = useUpdateAttendanceSettings();
  const canEdit = usePermission("student_attendance", "edit");
  const [windowDays, setWindowDays] = useState("");
  const [offDays, setOffDays] = useState<number[]>([]);
  const [autoAbsent, setAutoAbsent] = useState(true);

  useEffect(() => {
    if (!query.data) return;
    setWindowDays(query.data.edit_window_days === null ? "" : String(query.data.edit_window_days));
    setOffDays(query.data.weekly_off_days);
    setAutoAbsent(query.data.auto_absent_enabled);
  }, [query.data]);

  if (query.isPending) return <Loading />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;

  return (
    <Card>
      <CardContent className="flex max-w-xl flex-col gap-5 pt-6">
        <p className="text-sm text-muted-foreground">
          {t("mode_info", { mode: t(`mode_${query.data.attendance_mode}`) })}
        </p>
        <div className="flex flex-col gap-2">
          <Label htmlFor="edit-window">{t("edit_window_days")}</Label>
          <Input
            id="edit-window"
            type="number"
            min={0}
            max={366}
            className="w-32"
            value={windowDays}
            disabled={!canEdit}
            onChange={(e) => setWindowDays(e.target.value)}
          />
          <p className="text-xs text-muted-foreground">{t("edit_window_hint")}</p>
        </div>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 text-sm font-medium">{t("weekly_off_days")}</legend>
          <div className="flex flex-wrap gap-4">
            {WEEKDAYS.map((day) => (
              <label key={day} className="flex items-center gap-2 text-sm">
                <Checkbox
                  checked={offDays.includes(day)}
                  disabled={!canEdit}
                  onCheckedChange={(checked) =>
                    setOffDays((days) =>
                      checked ? [...days, day].sort() : days.filter((d) => d !== day),
                    )
                  }
                />
                {t(`weekday_${day}`)}
              </label>
            ))}
          </div>
        </fieldset>
        <label className="flex items-center gap-3 text-sm">
          <Switch checked={autoAbsent} disabled={!canEdit} onCheckedChange={setAutoAbsent} />
          {t("auto_absent_enabled")}
        </label>
        {canEdit ? (
          <div>
            <Button
              disabled={update.isPending}
              onClick={() =>
                update.mutate(
                  {
                    edit_window_days: windowDays === "" ? null : Number(windowDays),
                    weekly_off_days: offDays,
                    auto_absent_enabled: autoAbsent,
                  },
                  { onSuccess: () => toast.success(t("settings_saved")) },
                )
              }
            >
              {t("save")}
            </Button>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

const EMPTY_TYPE: AttendanceTypeInput = {
  code: "",
  name: "",
  short_code: "",
  counts_as_present: true,
  present_weight: "1.00",
  is_holiday: false,
  is_active: true,
  sort_order: 100,
};

function TypesSettings() {
  const t = useTranslations("attendance");
  const tCommon = useTranslations("common");
  const query = useAttendanceTypes();
  const save = useSaveAttendanceType();
  const remove = useDeleteAttendanceType();
  const canEdit = usePermission("student_attendance", "edit");
  const [editing, setEditing] = useState<{ id: number | null; values: AttendanceTypeInput } | null>(
    null,
  );
  const [deleting, setDeleting] = useState<AttendanceType | null>(null);

  if (query.isPending) return <Loading />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;

  const submit = () => {
    if (!editing) return;
    const { code, ...rest } = editing.values;
    save.mutate(
      { id: editing.id, body: editing.id === null ? { code, ...rest } : rest },
      {
        onSuccess: () => {
          toast.success(t("type_saved"));
          setEditing(null);
        },
      },
    );
  };
  const set = (patch: Partial<AttendanceTypeInput>) =>
    setEditing((e) => (e ? { ...e, values: { ...e.values, ...patch } } : e));

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle>{t("tab_types")}</CardTitle>
        {canEdit ? (
          <Button size="sm" onClick={() => setEditing({ id: null, values: EMPTY_TYPE })}>
            <Plus data-icon="inline-start" aria-hidden />
            {t("add_type")}
          </Button>
        ) : null}
      </CardHeader>
      <CardContent>
        <Table aria-label={t("tab_types")}>
          <TableHeader>
            <TableRow>
              <TableHead>{t("type_name")}</TableHead>
              <TableHead>{t("short_code")}</TableHead>
              <TableHead>{t("counts_as_present")}</TableHead>
              <TableHead>{t("present_weight")}</TableHead>
              <TableHead>{t("status")}</TableHead>
              <TableHead className="w-24" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {query.data.map((type) => (
              <TableRow key={type.id}>
                <TableCell>
                  {type.name}
                  {type.is_system ? (
                    <span className="ms-2 text-xs text-muted-foreground">{t("system")}</span>
                  ) : null}
                </TableCell>
                <TableCell>{type.short_code}</TableCell>
                <TableCell>
                  {type.is_holiday
                    ? t("holiday_type")
                    : type.counts_as_present
                      ? t("yes")
                      : t("no")}
                </TableCell>
                <TableCell>{type.counts_as_present ? type.present_weight : "-"}</TableCell>
                <TableCell>
                  <StatusBadge status={type.is_active ? "active" : "inactive"} />
                </TableCell>
                <TableCell>
                  {canEdit ? (
                    <div className="flex justify-end gap-1">
                      <Button
                        size="icon-sm"
                        variant="ghost"
                        aria-label={tCommon("edit")}
                        onClick={() => setEditing({ id: type.id, values: { ...type } })}
                      >
                        <Pencil aria-hidden />
                      </Button>
                      {!type.is_system ? (
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          aria-label={tCommon("delete")}
                          onClick={() => setDeleting(type)}
                        >
                          <Trash2 aria-hidden />
                        </Button>
                      ) : null}
                    </div>
                  ) : null}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
      <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{editing?.id === null ? t("add_type") : t("edit_type")}</DialogTitle>
          </DialogHeader>
          {editing ? (
            <div className="grid gap-3">
              {editing.id === null ? (
                <div className="grid gap-1">
                  <Label htmlFor="type-code">{t("type_code")}</Label>
                  <Input
                    id="type-code"
                    value={editing.values.code ?? ""}
                    dir="ltr"
                    onChange={(e) => set({ code: e.target.value.toLowerCase() })}
                  />
                </div>
              ) : null}
              <div className="grid gap-1">
                <Label htmlFor="type-name">{t("type_name")}</Label>
                <Input
                  id="type-name"
                  value={editing.values.name}
                  maxLength={100}
                  onChange={(e) => set({ name: e.target.value })}
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="grid gap-1">
                  <Label htmlFor="type-short">{t("short_code")}</Label>
                  <Input
                    id="type-short"
                    value={editing.values.short_code}
                    maxLength={4}
                    onChange={(e) => set({ short_code: e.target.value.toUpperCase() })}
                  />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="type-weight">{t("present_weight")}</Label>
                  <Input
                    id="type-weight"
                    type="number"
                    min={0.01}
                    max={1}
                    step={0.05}
                    value={editing.values.present_weight}
                    onChange={(e) => set({ present_weight: e.target.value })}
                  />
                </div>
              </div>
              <label className="flex items-center gap-2 text-sm">
                <Switch
                  checked={editing.values.counts_as_present}
                  onCheckedChange={(v) =>
                    set({ counts_as_present: v, is_holiday: v ? false : editing.values.is_holiday })
                  }
                />
                {t("counts_as_present")}
              </label>
              <label className="flex items-center gap-2 text-sm">
                <Switch
                  checked={editing.values.is_active}
                  onCheckedChange={(v) => set({ is_active: v })}
                />
                {t("active")}
              </label>
            </div>
          ) : null}
          <DialogFooter>
            <Button variant="outline" onClick={() => setEditing(null)}>
              {tCommon("cancel")}
            </Button>
            <Button onClick={submit} disabled={save.isPending}>
              {tCommon("save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_type_title", { name: deleting.name })}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("type_deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </Card>
  );
}

function HolidaySettings() {
  const t = useTranslations("attendance");
  const tCommon = useTranslations("common");
  const query = useHolidays({ page: 1, size: 100, sort: "-date" });
  const sections = useAttendanceClassSections();
  const create = useCreateHoliday();
  const remove = useDeleteHoliday();
  const canEdit = usePermission("student_attendance", "edit");
  const [date, setDate] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [sectionId, setSectionId] = useState<number | null>(null);

  return (
    <Card>
      <CardContent className="flex flex-col gap-4 pt-6">
        {canEdit ? (
          <div className="flex flex-wrap items-end gap-2">
            <DatePicker
              value={date}
              onChange={setDate}
              className="w-full sm:w-44"
              aria-label={t("date")}
            />
            <Input
              className="w-full sm:w-56"
              placeholder={t("holiday_name")}
              aria-label={t("holiday_name")}
              value={name}
              maxLength={150}
              onChange={(e) => setName(e.target.value)}
            />
            <OptionSelect
              label={t("class_section")}
              options={sections.data}
              value={sectionId}
              onChange={setSectionId}
              allowEmpty
              emptyLabel={t("whole_school")}
            />
            <Button
              disabled={!date || !name.trim() || create.isPending}
              onClick={() =>
                date &&
                create.mutate(
                  { date, name: name.trim(), class_section_id: sectionId },
                  {
                    onSuccess: () => {
                      toast.success(t("holiday_added"));
                      setName("");
                    },
                  },
                )
              }
            >
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_holiday")}
            </Button>
          </div>
        ) : null}
        {query.isPending ? (
          <Loading />
        ) : query.error ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data.items.length === 0 ? (
          <EmptyState title={t("no_holidays")} />
        ) : (
          <Table aria-label={t("tab_holidays")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("date")}</TableHead>
                <TableHead>{t("holiday_name")}</TableHead>
                <TableHead>{t("class_section")}</TableHead>
                <TableHead className="w-12" />
              </TableRow>
            </TableHeader>
            <TableBody>
              {query.data.items.map((holiday) => (
                <TableRow key={holiday.id}>
                  <TableCell>
                    <DateText value={holiday.date} />
                  </TableCell>
                  <TableCell>{holiday.name}</TableCell>
                  <TableCell>{holiday.class_section_label ?? t("whole_school")}</TableCell>
                  <TableCell>
                    {canEdit ? (
                      <Button
                        size="icon-sm"
                        variant="ghost"
                        aria-label={tCommon("delete")}
                        onClick={() =>
                          remove.mutate(holiday.id, {
                            onSuccess: () => toast.success(t("holiday_deleted")),
                          })
                        }
                      >
                        <Trash2 aria-hidden />
                      </Button>
                    ) : null}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

function CutoffSettings() {
  const t = useTranslations("attendance");
  const query = useSectionSettings();
  const update = useUpdateSectionSetting();
  const canEdit = usePermission("student_attendance", "edit");
  const [draft, setDraft] = useState<Record<number, { cutoff: string; late: string }>>({});

  if (query.isPending) return <Loading />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.length === 0) return <EmptyState title={t("no_class_sections")} />;

  return (
    <Card>
      <CardContent className="pt-6">
        <p className="mb-3 text-sm text-muted-foreground">{t("cutoff_hint")}</p>
        <Table aria-label={t("tab_cutoffs")}>
          <TableHeader>
            <TableRow>
              <TableHead>{t("class_section")}</TableHead>
              <TableHead>{t("cutoff_time")}</TableHead>
              <TableHead>{t("late_after")}</TableHead>
              <TableHead className="w-24" />
            </TableRow>
          </TableHeader>
          <TableBody>
            {query.data.map((row) => {
              const value = draft[row.class_section_id] ?? {
                cutoff: row.cutoff_time?.slice(0, 5) ?? "",
                late: row.late_after?.slice(0, 5) ?? "",
              };
              const setValue = (patch: Partial<typeof value>) =>
                setDraft((d) => ({ ...d, [row.class_section_id]: { ...value, ...patch } }));
              return (
                <TableRow key={row.class_section_id}>
                  <TableCell>{row.class_section_label}</TableCell>
                  <TableCell>
                    <Input
                      type="time"
                      className="w-32"
                      value={value.cutoff}
                      disabled={!canEdit}
                      aria-label={t("cutoff_for", { section: row.class_section_label })}
                      onChange={(e) => setValue({ cutoff: e.target.value })}
                    />
                  </TableCell>
                  <TableCell>
                    <Input
                      type="time"
                      className="w-32"
                      value={value.late}
                      disabled={!canEdit}
                      aria-label={t("late_after_for", { section: row.class_section_label })}
                      onChange={(e) => setValue({ late: e.target.value })}
                    />
                  </TableCell>
                  <TableCell>
                    {canEdit && draft[row.class_section_id] ? (
                      <Button
                        size="sm"
                        disabled={update.isPending}
                        onClick={() =>
                          update.mutate(
                            {
                              id: row.class_section_id,
                              body: {
                                cutoff_time: value.cutoff || null,
                                late_after: value.late || null,
                              },
                            },
                            {
                              onSuccess: () => {
                                toast.success(t("settings_saved"));
                                setDraft(({ [row.class_section_id]: _, ...rest }) => rest);
                              },
                            },
                          )
                        }
                      >
                        {t("save")}
                      </Button>
                    ) : null}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}
