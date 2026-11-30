"use client";

import { Download, FileUp, Loader2, Paperclip, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, type ReactNode } from "react";
import type { FieldPath, FieldValues } from "react-hook-form";
import { toast } from "sonner";

import { AsyncSelectField, DatePicker, type BaseFieldProps } from "@/components/form";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Can } from "@/lib/permissions";
import type { PermissionKey } from "@/config/resources";

import type {
  ClassOption,
  ClassSectionOption,
  ComplaintStatus,
  EnquiryStatus,
  FileMeta,
  Lookup,
  LookupKind,
  NamedRef,
  StaffOption,
  StudentOption,
} from "../schemas";

type Tone = "success" | "warning" | "danger" | "info" | "neutral";

const ENQUIRY_TONES: Record<EnquiryStatus, Tone> = {
  active: "info",
  passive: "warning",
  won: "success",
  lost: "danger",
  dead: "neutral",
};
const COMPLAINT_TONES: Record<ComplaintStatus, Tone> = {
  open: "warning",
  in_progress: "info",
  resolved: "success",
  closed: "neutral",
};

export function EnquiryStatusBadge({ status }: { status: EnquiryStatus }) {
  const t = useTranslations("frontOffice.enquiry_status");
  return <StatusBadge status={status} label={t(status)} tone={ENQUIRY_TONES[status]} />;
}

export function ComplaintStatusBadge({ status }: { status: ComplaintStatus }) {
  const t = useTranslations("frontOffice.complaint_status");
  return <StatusBadge status={status} label={t(status)} tone={COMPLAINT_TONES[status]} />;
}

/* ---------------------------------- Pickers ---------------------------------- */

type Initial = { initial?: NamedRef | null };

function initialOption(ref: NamedRef | null | undefined) {
  return ref ? { value: ref.id, label: ref.name } : null;
}

export function LookupSelectField<T extends FieldValues, N extends FieldPath<T>>({
  kind,
  initial,
  ...props
}: BaseFieldProps<T, N> & Initial & { kind: LookupKind }) {
  const t = useTranslations("frontOffice");
  return (
    <AsyncSelectField<T, N, Lookup>
      {...props}
      endpoint={`/front-office/setup/${kind}`}
      params={{ is_active: true }}
      toOption={(item) => ({ value: item.id, label: item.name })}
      initialOption={initialOption(initial)}
      placeholder={t("select_option")}
    />
  );
}

export function StaffSelectField<T extends FieldValues, N extends FieldPath<T>>({
  initial,
  ...props
}: BaseFieldProps<T, N> & Initial) {
  const t = useTranslations("frontOffice");
  return (
    <AsyncSelectField<T, N, StaffOption>
      {...props}
      endpoint="/front-office/options/staff"
      toOption={(s) => ({ value: s.id, label: s.full_name, description: s.employee_id })}
      initialOption={initialOption(initial)}
      placeholder={t("select_staff")}
    />
  );
}

export function ClassSelectField<T extends FieldValues, N extends FieldPath<T>>({
  initial,
  ...props
}: BaseFieldProps<T, N> & Initial) {
  const t = useTranslations("frontOffice");
  return (
    <AsyncSelectField<T, N, ClassOption>
      {...props}
      endpoint="/front-office/options/classes"
      toOption={(c) => ({ value: c.id, label: c.name })}
      initialOption={initialOption(initial)}
      placeholder={t("select_class")}
    />
  );
}

export function ClassSectionSelectField<T extends FieldValues, N extends FieldPath<T>>({
  classId,
  ...props
}: BaseFieldProps<T, N> & { classId?: number | null }) {
  const t = useTranslations("frontOffice");
  return (
    <AsyncSelectField<T, N, ClassSectionOption>
      {...props}
      endpoint="/front-office/options/class-sections"
      params={classId ? { class_id: classId } : undefined}
      toOption={(c) => ({ value: c.id, label: c.label })}
      placeholder={t("select_class_section")}
    />
  );
}

export function StudentSelectField<T extends FieldValues, N extends FieldPath<T>>({
  initial,
  ...props
}: BaseFieldProps<T, N> & { initial?: StudentOption | null }) {
  const t = useTranslations("frontOffice");
  return (
    <AsyncSelectField<T, N, StudentOption>
      {...props}
      endpoint="/front-office/options/students"
      toOption={(s) => ({
        value: s.id,
        label: s.full_name,
        description: [s.admission_no, s.class_section_label].filter(Boolean).join(" · "),
      })}
      initialOption={initial ? { value: initial.id, label: initial.full_name } : null}
      placeholder={t("select_student")}
    />
  );
}

/* ---------------------------------- Filters ---------------------------------- */

export interface DateRange {
  date_from?: string;
  date_to?: string;
}

/** "From" / "To" date pickers for list toolbars. */
export function DateRangeFilter({
  value,
  onChange,
}: {
  value: DateRange;
  onChange: (next: DateRange) => void;
}) {
  const t = useTranslations("frontOffice");
  return (
    <div className="flex flex-wrap items-center gap-2">
      <DatePicker
        className="w-40"
        value={value.date_from ?? null}
        placeholder={t("date_from")}
        aria-label={t("date_from")}
        onChange={(date) => onChange({ ...value, date_from: date ?? undefined })}
      />
      <DatePicker
        className="w-40"
        value={value.date_to ?? null}
        placeholder={t("date_to")}
        aria-label={t("date_to")}
        onChange={(date) => onChange({ ...value, date_to: date ?? undefined })}
      />
    </div>
  );
}

/* -------------------------------- Attachments -------------------------------- */

/** Upload / download / remove one protected attachment (ID proof, scan, ...). */
export function AttachmentControl({
  label,
  file,
  perm,
  pending,
  onUpload,
  onDownload,
  onRemove,
  accept = ".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx",
  hint,
}: {
  label: ReactNode;
  file: FileMeta | null;
  perm: PermissionKey;
  pending: boolean;
  onUpload: (file: File) => void;
  onDownload: () => void;
  onRemove: () => void;
  accept?: string;
  hint?: ReactNode;
}) {
  const t = useTranslations("frontOffice");
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="space-y-2 rounded-md border p-3">
      <Label className="flex items-center gap-2">
        <Paperclip className="size-4" aria-hidden />
        {label}
      </Label>
      {file ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="truncate font-medium">{file.original_name}</span>
          <Button type="button" size="sm" variant="outline" onClick={onDownload}>
            <Download data-icon="inline-start" aria-hidden />
            {t("download")}
          </Button>
          <Can perm={perm}>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={onRemove}
              disabled={pending}
              aria-label={t("remove_file")}
            >
              <Trash2 aria-hidden />
            </Button>
          </Can>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">{t("no_file")}</p>
      )}
      <Can perm={perm}>
        <input
          ref={input}
          type="file"
          accept={accept}
          className="sr-only"
          aria-label={t("choose_file")}
          onChange={(event) => {
            const picked = event.target.files?.[0];
            if (picked) onUpload(picked);
            event.target.value = "";
          }}
        />
        <Button
          type="button"
          size="sm"
          variant="secondary"
          disabled={pending}
          onClick={() => input.current?.click()}
        >
          {pending ? (
            <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
          ) : (
            <FileUp data-icon="inline-start" aria-hidden />
          )}
          {file ? t("replace_file") : t("upload_file")}
        </Button>
        {hint ? <p className="text-xs text-muted-foreground">{hint}</p> : null}
      </Can>
    </div>
  );
}

/** Runs a download and toasts failures (the API client already maps the error). */
export async function safeDownload(run: () => Promise<void>, failed: string) {
  try {
    await run();
  } catch {
    toast.error(failed);
  }
}

/** "09:30:00" → "09:30". */
export function shortTime(value: string | null | undefined): string {
  return value ? value.slice(0, 5) : "";
}
