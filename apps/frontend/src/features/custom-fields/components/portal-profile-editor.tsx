"use client";

import { Clock, Loader2, Pencil } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { DatePicker } from "@/components/form";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { isApiError } from "@/lib/api-client";

import { customFieldsApi, usePortalProfileMutation, usePortalProfileUpdate } from "../api";
import {
  PROFILE_FIELD_INPUTS,
  customFieldErrors,
  formatCustomValue,
  isEmptyValue,
  type PortalEditableField,
} from "../schemas";
import { CustomFieldInput } from "./custom-field-inputs";
import { ChangesTable } from "./student-profile-update-page";

const NONE = "__none__";
const SELECT_OPTIONS: Record<string, readonly string[]> = {
  gender: ["male", "female", "other"],
  blood_group: ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"],
};

function useFieldLabel() {
  const t = useTranslations("customFields");
  return (field: Pick<PortalEditableField, "key" | "label">) =>
    field.label ??
    (t.has(`profile_fields.${field.key}`) ? t(`profile_fields.${field.key}`) : field.key);
}

/**
 * Portal profile self-service: the school's "visible on portal" custom fields, the pending
 * change request (with cancel) and, when the school allows it, an "Edit details" dialog.
 * Shows ``readOnlyNotice`` when editing is not allowed. The backend enforces everything.
 */
export function ProfileSelfService({
  studentId,
  readOnlyNotice,
}: {
  studentId: number;
  readOnlyNotice: ReactNode;
}) {
  const t = useTranslations("customFields.portal");
  const tCommon = useTranslations("common");
  const label = useFieldLabel();
  const query = usePortalProfileUpdate(studentId);
  const [editing, setEditing] = useState(false);
  const cancel = usePortalProfileMutation(studentId, (requestId: number) =>
    customFieldsApi.portalCancel(studentId, requestId),
  );
  const info = query.data;
  if (!info) return query.isPending ? null : <>{readOnlyNotice}</>;
  const pending = info.pending_request;
  const last = info.last_request;
  const labelOf = (key: string) =>
    label(info.fields.find((f) => f.key === key) ?? { key, label: null });

  return (
    <div className="space-y-4">
      {pending ? (
        <Alert>
          <Clock aria-hidden />
          <AlertTitle>{t("pending_title")}</AlertTitle>
          <AlertDescription className="space-y-3">
            <p>
              {t("pending_description")} <DateText value={pending.created_at} withTime />
            </p>
            <ChangesTable changes={pending.changes} label={labelOf} />
            <Button
              variant="outline"
              size="sm"
              disabled={cancel.isPending}
              onClick={() =>
                cancel.mutate(pending.id, {
                  onSuccess: () => toast.success(t("cancelled")),
                  onError: (e) => toast.error(isApiError(e) ? e.message : t("failed")),
                })
              }
            >
              {t("cancel_request")}
            </Button>
          </AlertDescription>
        </Alert>
      ) : last?.status === "rejected" ? (
        <Alert>
          <AlertTitle>{t("rejected_title")}</AlertTitle>
          {last.review_note ? <AlertDescription>{last.review_note}</AlertDescription> : null}
        </Alert>
      ) : null}

      {info.can_edit ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border p-3">
          <p className="text-sm text-muted-foreground">
            {info.requires_approval ? t("edit_hint_approval") : t("edit_hint_direct")}
          </p>
          <Button
            size="sm"
            onClick={() => setEditing(true)}
            disabled={Boolean(pending) && info.requires_approval}
          >
            <Pencil aria-hidden />
            {t("edit")}
          </Button>
        </div>
      ) : (
        readOnlyNotice
      )}

      {info.custom_fields.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t("more_details")}</CardTitle>
          </CardHeader>
          <CardContent>
            <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
              {info.custom_fields.map((f) => (
                <div key={f.key} className="min-w-0">
                  <dt className="text-xs text-muted-foreground">{f.label}</dt>
                  <dd className="text-sm break-words">
                    {f.field_type === "date" && typeof f.value === "string" ? (
                      <DateText value={f.value} />
                    ) : (
                      formatCustomValue(f.value, tCommon("yes"), tCommon("no"))
                    )}
                  </dd>
                </div>
              ))}
            </dl>
          </CardContent>
        </Card>
      ) : null}

      <EditDialog
        studentId={studentId}
        open={editing}
        onOpenChange={setEditing}
        fields={info.fields}
        requiresApproval={info.requires_approval}
      />
    </div>
  );
}

function initialValues(fields: PortalEditableField[]): Record<string, unknown> {
  return Object.fromEntries(
    fields.map((f) => [f.key, f.value ?? (f.target === "custom" ? null : "")]),
  );
}

export function EditDialog({
  studentId,
  open,
  onOpenChange,
  fields,
  requiresApproval,
}: {
  studentId: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  fields: PortalEditableField[];
  requiresApproval: boolean;
}) {
  const t = useTranslations("customFields.portal");
  const tStudents = useTranslations("customFields.profile_fields");
  const label = useFieldLabel();
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const submit = usePortalProfileMutation(studentId, (changed: Record<string, unknown>) =>
    customFieldsApi.portalSubmit(studentId, changed),
  );
  useEffect(() => {
    if (open) {
      setValues(initialValues(fields));
      setErrors({});
    }
  }, [open, fields]);

  const onSubmit = (event: FormEvent) => {
    event.preventDefault();
    const start = initialValues(fields);
    const changed = Object.fromEntries(
      Object.entries(values)
        .filter(([key, value]) => JSON.stringify(value ?? "") !== JSON.stringify(start[key] ?? ""))
        .map(([key, value]) => [key, isEmptyValue(value) ? null : value]),
    );
    if (Object.keys(changed).length === 0) {
      toast.info(t("nothing_changed"));
      return;
    }
    submit.mutate(changed, {
      onSuccess: (result) => {
        toast.success(result.status === "pending" ? t("submitted") : t("applied"));
        onOpenChange(false);
      },
      onError: (error) => {
        const fieldErrors = customFieldErrors(error, "fields.");
        setErrors(fieldErrors);
        if (Object.keys(fieldErrors).length === 0) {
          toast.error(isApiError(error) ? error.message : t("failed"));
        }
      },
    });
  };

  const set = (key: string, value: unknown) => setValues((v) => ({ ...v, [key]: value }));

  return (
    <Dialog open={open} onOpenChange={(o) => !submit.isPending && onOpenChange(o)}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <form onSubmit={onSubmit} noValidate className="space-y-4">
          <DialogHeader>
            <DialogTitle>{t("edit_title")}</DialogTitle>
            <DialogDescription>
              {requiresApproval ? t("edit_hint_approval") : t("edit_hint_direct")}
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-4 sm:grid-cols-2">
            {fields.map((f) => {
              if (f.target === "custom" && f.field_type) {
                return (
                  <CustomFieldInput
                    key={f.key}
                    definition={{
                      key: f.key,
                      label: label(f),
                      field_type: f.field_type,
                      options: f.options,
                      is_required: f.is_required,
                      help_text: null,
                    }}
                    value={values[f.key]}
                    error={errors[f.key]}
                    onChange={(v) => set(f.key, v)}
                  />
                );
              }
              const id = `portal-edit-${f.key}`;
              const kind = PROFILE_FIELD_INPUTS[f.key] ?? "text";
              const value = typeof values[f.key] === "string" ? (values[f.key] as string) : "";
              const invalid = errors[f.key] ? true : undefined;
              const describedBy = errors[f.key] ? `${id}-error` : undefined;
              let control: ReactNode;
              if (kind === "date") {
                control = (
                  <DatePicker
                    id={id}
                    value={value || null}
                    onChange={(v) => set(f.key, v ?? "")}
                    aria-invalid={invalid}
                    aria-describedby={describedBy}
                  />
                );
              } else if (kind === "select") {
                control = (
                  <Select
                    value={value || NONE}
                    onValueChange={(v) => set(f.key, v === NONE ? "" : v)}
                  >
                    <SelectTrigger id={id} className="w-full" aria-invalid={invalid}>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value={NONE}>{t("not_set")}</SelectItem>
                      {(SELECT_OPTIONS[f.key] ?? []).map((o) => (
                        <SelectItem key={o} value={o}>
                          {f.key === "gender" ? tStudents(`gender_${o}`) : o}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                );
              } else if (kind === "textarea") {
                control = (
                  <Textarea
                    id={id}
                    value={value}
                    maxLength={2000}
                    aria-invalid={invalid}
                    aria-describedby={describedBy}
                    onChange={(e) => set(f.key, e.target.value)}
                  />
                );
              } else {
                control = (
                  <Input
                    id={id}
                    type={kind === "tel" ? "tel" : kind === "email" ? "email" : "text"}
                    inputMode={kind === "decimal" ? "decimal" : undefined}
                    dir={kind === "text" || kind === "decimal" ? undefined : "ltr"}
                    value={value}
                    maxLength={kind === "text" ? 150 : 255}
                    aria-invalid={invalid}
                    aria-describedby={describedBy}
                    onChange={(e) => set(f.key, e.target.value)}
                  />
                );
              }
              return (
                <div
                  key={f.key}
                  className={kind === "textarea" ? "space-y-2 sm:col-span-2" : "space-y-2"}
                >
                  <Label htmlFor={id}>{label(f)}</Label>
                  {control}
                  {errors[f.key] ? (
                    <p id={`${id}-error`} className="text-sm text-destructive">
                      {errors[f.key]}
                    </p>
                  ) : null}
                </div>
              );
            })}
          </div>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={submit.isPending}
            >
              {t("cancel")}
            </Button>
            <Button type="submit" disabled={submit.isPending}>
              {submit.isPending ? (
                <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
              ) : null}
              {requiresApproval ? t("submit_for_approval") : t("save")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
