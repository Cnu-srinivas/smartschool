"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { ClipboardCheck, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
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
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { usePermission } from "@/lib/permissions";

import {
  customFieldsApi,
  useCustomFieldMutation,
  useProfileRequests,
  useProfileSettings,
} from "../api";
import {
  CUSTOM_PREFIX,
  formatCustomValue,
  type ProfileEditableField,
  type ProfileRequest,
  type ProfileRequestStatus,
  type ProfileUpdateSettings,
} from "../schemas";

const STATUSES: readonly ProfileRequestStatus[] = ["pending", "approved", "rejected", "cancelled"];
const ALL = "all";

/** Label of an editable-field key (built-in keys are translated, custom ones carry a label). */
export function useProfileFieldLabel(available?: ProfileEditableField[]) {
  const t = useTranslations("customFields");
  return (key: string) => {
    const known = available?.find((f) => f.key === key);
    if (known?.label) return known.label;
    if (key.startsWith(CUSTOM_PREFIX)) return key.slice(CUSTOM_PREFIX.length);
    return t.has(`profile_fields.${key}`) ? t(`profile_fields.${key}`) : key;
  };
}

export function StudentProfileUpdatePage() {
  const t = useTranslations("customFields");
  const [tab, setTab] = useState("requests");
  return (
    <RequirePermission perm="student_profile_update:view">
      <PageHeader title={t("profile_title")} description={t("profile_description")} />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="requests">{t("requests_tab")}</TabsTrigger>
          <TabsTrigger value="settings">{t("settings_tab")}</TabsTrigger>
        </TabsList>
        <TabsContent value="requests" className="pt-4">
          <RequestsQueue />
        </TabsContent>
        <TabsContent value="settings" className="pt-4">
          <ProfileSettingsForm />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

/* --------------------------------- Settings --------------------------------- */

type Draft = Pick<
  ProfileUpdateSettings,
  "student_enabled" | "parent_enabled" | "requires_approval" | "student_fields" | "parent_fields"
>;

function toDraft(s: ProfileUpdateSettings): Draft {
  return {
    student_enabled: s.student_enabled,
    parent_enabled: s.parent_enabled,
    requires_approval: s.requires_approval,
    student_fields: s.student_fields,
    parent_fields: s.parent_fields,
  };
}

export function ProfileSettingsForm() {
  const t = useTranslations("customFields");
  const query = useProfileSettings();
  const canEdit = usePermission("student_profile_update", "edit");
  const [draft, setDraft] = useState<Draft | null>(null);
  const label = useProfileFieldLabel(query.data?.available_fields);
  const save = useCustomFieldMutation((body: Draft) => customFieldsApi.updateProfileSettings(body));
  useEffect(() => {
    if (query.data) setDraft(toDraft(query.data));
  }, [query.data]);
  const groups = useMemo(() => {
    const out = new Map<string, ProfileEditableField[]>();
    for (const f of query.data?.available_fields ?? []) {
      out.set(f.group, [...(out.get(f.group) ?? []), f]);
    }
    return [...out.entries()];
  }, [query.data]);

  if (query.isPending || !draft) return <Skeleton className="h-64 w-full" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;

  const toggleField = (panel: "student_fields" | "parent_fields", key: string, on: boolean) =>
    setDraft((d) =>
      d
        ? {
            ...d,
            [panel]: on ? [...d[panel], key] : d[panel].filter((k) => k !== key),
          }
        : d,
    );
  const flag = (name: "student_enabled" | "parent_enabled" | "requires_approval") => (
    <div className="flex items-center justify-between gap-4 rounded-lg border p-3">
      <div>
        <Label htmlFor={`spu-${name}`}>{t(`spu.${name}`)}</Label>
        <p className="text-sm text-muted-foreground">{t(`spu.${name}_hint`)}</p>
      </div>
      <Switch
        id={`spu-${name}`}
        checked={draft[name]}
        disabled={!canEdit}
        onCheckedChange={(checked) => setDraft((d) => (d ? { ...d, [name]: checked } : d))}
      />
    </div>
  );

  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-3">
        {flag("student_enabled")}
        {flag("parent_enabled")}
        {flag("requires_approval")}
      </div>
      {groups.map(([group, fields]) => (
        <Card key={group}>
          <CardHeader>
            <CardTitle className="text-base">{t(`groups.${group}`)}</CardTitle>
          </CardHeader>
          <CardContent>
            <table className="w-full text-sm">
              <caption className="sr-only">{t(`groups.${group}`)}</caption>
              <thead>
                <tr className="text-muted-foreground">
                  <th scope="col" className="py-2 text-start font-medium">
                    {t("field")}
                  </th>
                  <th scope="col" className="w-24 py-2 text-center font-medium">
                    {t("spu.students")}
                  </th>
                  <th scope="col" className="w-24 py-2 text-center font-medium">
                    {t("spu.parents")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {fields.map((f) => {
                  const name = label(f.key);
                  return (
                    <tr key={f.key}>
                      <th scope="row" className="py-2 text-start font-normal">
                        {name}
                        {!f.available ? (
                          <span className="ms-2 text-xs text-muted-foreground">
                            {t("spu.hidden_by_system_fields")}
                          </span>
                        ) : null}
                      </th>
                      {(["student_fields", "parent_fields"] as const).map((panel) => (
                        <td key={panel} className="py-2 text-center">
                          <Checkbox
                            aria-label={t(`spu.${panel}_named`, { field: name })}
                            disabled={!canEdit || !f.available}
                            checked={draft[panel].includes(f.key)}
                            onCheckedChange={(checked) =>
                              toggleField(panel, f.key, checked === true)
                            }
                          />
                        </td>
                      ))}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </CardContent>
        </Card>
      ))}
      {canEdit ? (
        <div className="flex justify-end">
          <Button
            disabled={save.isPending}
            onClick={() => save.mutate(draft, { onSuccess: () => toast.success(t("saved")) })}
          >
            {save.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : null}
            {t("save")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

/* --------------------------------- Requests --------------------------------- */

export function RequestsQueue() {
  const t = useTranslations("customFields");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [status, setStatus] = useState<ProfileRequestStatus | typeof ALL>("pending");
  const query = useProfileRequests({
    ...table.params,
    status: status === ALL ? undefined : status,
  });
  const settings = useProfileSettings();
  const label = useProfileFieldLabel(settings.data?.available_fields);
  const [reviewing, setReviewing] = useState<ProfileRequest | null>(null);

  const columns = useMemo<ColumnDef<ProfileRequest>[]>(
    () => [
      {
        id: "student",
        header: t("student"),
        enableHiding: false,
        meta: { label: t("student"), csv: (r) => `${r.student_name} (${r.admission_no})` },
        cell: ({ row }) => (
          <div>
            <p className="font-medium">{row.original.student_name}</p>
            <p className="text-xs text-muted-foreground">
              {row.original.admission_no}
              {row.original.class_section_label ? ` · ${row.original.class_section_label}` : ""}
            </p>
          </div>
        ),
      },
      {
        id: "requested_by",
        header: t("requested_by"),
        meta: { label: t("requested_by"), csv: (r) => r.requested_by },
        cell: ({ row }) => (
          <span>
            {row.original.requested_by}{" "}
            <span className="text-xs text-muted-foreground">
              ({t(`requester.${row.original.requester_type}`)})
            </span>
          </span>
        ),
      },
      {
        id: "changes",
        header: t("changes"),
        meta: { label: t("changes"), csv: (r) => Object.keys(r.changes).map(label).join(", ") },
        cell: ({ row }) => Object.keys(row.original.changes).map(label).join(", "),
      },
      {
        id: "created_at",
        accessorKey: "created_at",
        header: t("submitted"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} withTime />,
      },
      {
        id: "status",
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        cell: ({ row }) => <StatusBadge status={row.original.status} />,
      },
    ],
    [t, label],
  );

  return (
    <>
      <DataTable
        label={t("requests_tab")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        searchable={false}
        exportFileName="profile-change-requests"
        toolbar={
          <Select
            value={status}
            onValueChange={(v) => {
              setStatus(v as ProfileRequestStatus | typeof ALL);
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-44" aria-label={t("status")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>{t("all")}</SelectItem>
              {STATUSES.map((s) => (
                <SelectItem key={s} value={s}>
                  {t(`statuses.${s}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("review"), icon: ClipboardCheck, onSelect: () => setReviewing(row) },
            ]}
          />
        )}
      />
      <ReviewDialog request={reviewing} label={label} onClose={() => setReviewing(null)} />
    </>
  );
}

export function ChangesTable({
  changes,
  label,
}: {
  changes: ProfileRequest["changes"];
  label: (key: string) => string;
}) {
  const t = useTranslations("customFields");
  const tCommon = useTranslations("common");
  const show = (v: unknown) => formatCustomValue(v, tCommon("yes"), tCommon("no")) || "—";
  return (
    <table className="w-full text-sm">
      <caption className="sr-only">{t("changes")}</caption>
      <thead>
        <tr className="text-muted-foreground">
          <th scope="col" className="py-1 text-start font-medium">
            {t("field")}
          </th>
          <th scope="col" className="py-1 text-start font-medium">
            {t("current_value")}
          </th>
          <th scope="col" className="py-1 text-start font-medium">
            {t("requested_value")}
          </th>
        </tr>
      </thead>
      <tbody className="divide-y">
        {Object.entries(changes).map(([key, change]) => (
          <tr key={key}>
            <th scope="row" className="py-1 text-start font-normal">
              {label(key)}
            </th>
            <td className="py-1 break-words text-muted-foreground line-through">
              {show(change.from)}
            </td>
            <td className="py-1 font-medium break-words">{show(change.to)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function ReviewDialog({
  request,
  label,
  onClose,
}: {
  request: ProfileRequest | null;
  label: (key: string) => string;
  onClose: () => void;
}) {
  const t = useTranslations("customFields");
  const canEdit = usePermission("student_profile_update", "edit");
  const [note, setNote] = useState("");
  const review = useCustomFieldMutation((action: "approve" | "reject") =>
    customFieldsApi.review(request?.id ?? 0, action, note.trim() || null),
  );
  useEffect(() => setNote(request?.review_note ?? ""), [request]);
  const pending = request?.status === "pending";
  const act = (action: "approve" | "reject") =>
    review.mutate(action, {
      onSuccess: () => {
        toast.success(action === "approve" ? t("approved_toast") : t("rejected_toast"));
        onClose();
      },
    });
  return (
    <Dialog
      open={request !== null}
      onOpenChange={(open) => !open && !review.isPending && onClose()}
    >
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t("review_title", { student: request?.student_name ?? "" })}</DialogTitle>
          <DialogDescription>
            {request
              ? t("review_description", {
                  user: request.requested_by,
                  type: t(`requester.${request.requester_type}`),
                })
              : null}
          </DialogDescription>
        </DialogHeader>
        {request ? (
          <div className="space-y-4">
            <ChangesTable changes={request.changes} label={label} />
            {pending && canEdit ? (
              <div className="space-y-2">
                <Label htmlFor="review-note">{t("review_note")}</Label>
                <Textarea
                  id="review-note"
                  value={note}
                  maxLength={1000}
                  onChange={(e) => setNote(e.target.value)}
                />
              </div>
            ) : request.review_note ? (
              <p className="text-sm">
                <span className="text-muted-foreground">{t("review_note")}: </span>
                {request.review_note}
              </p>
            ) : null}
          </div>
        ) : null}
        <DialogFooter>
          <Button variant="outline" onClick={onClose} disabled={review.isPending}>
            {t("close")}
          </Button>
          {pending && canEdit ? (
            <>
              <Button
                variant="destructive"
                disabled={review.isPending}
                onClick={() => act("reject")}
              >
                {t("reject")}
              </Button>
              <Button disabled={review.isPending} onClick={() => act("approve")}>
                {review.isPending ? (
                  <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
                ) : null}
                {t("approve")}
              </Button>
            </>
          ) : null}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
