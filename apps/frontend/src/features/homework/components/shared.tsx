"use client";

import { Download, FileIcon, Loader2, Paperclip, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useRef, useState } from "react";
import { toast } from "sonner";

import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useAllClassSections } from "@/features/academics/api";
import { fileSize } from "@/features/portal/utils";
import { isApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import type { HomeworkFile, HomeworkSubjectOption, StudentHomeworkState } from "../schemas";

const ALL = "__all__";

export interface Option {
  value: string;
  label: string;
}

/** Toolbar select with an "All" entry; emits `undefined` for "All". */
export function FilterSelect({
  value,
  onChange,
  options,
  label,
  allLabel,
  className,
  disabled,
}: {
  value: string | undefined;
  onChange: (value: string | undefined) => void;
  options: readonly Option[];
  label: string;
  allLabel: string;
  className?: string;
  disabled?: boolean;
}) {
  return (
    <Select
      value={value ?? ALL}
      onValueChange={(v) => onChange(v === ALL ? undefined : v)}
      disabled={disabled}
    >
      <SelectTrigger className={cn("w-full sm:w-48", className)} aria-label={label}>
        <SelectValue placeholder={label} />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{allLabel}</SelectItem>
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/** Class-section options (GET /class-sections, staff only). */
export function useClassSectionOptions(): Option[] {
  const { data } = useAllClassSections();
  return (data ?? []).map((cs) => ({ value: String(cs.id), label: cs.label }));
}

export function subjectOptions(subjects: readonly HomeworkSubjectOption[] | undefined): Option[] {
  return (subjects ?? []).map((s) => ({
    value: String(s.id),
    label: s.code ? `${s.name} (${s.code})` : s.name,
  }));
}

export function ClassSectionFilter({
  value,
  onChange,
  allLabel,
  label,
}: {
  value: number | undefined;
  onChange: (value: number | undefined) => void;
  label: string;
  allLabel: string;
}) {
  const options = useClassSectionOptions();
  return (
    <FilterSelect
      label={label}
      allLabel={allLabel}
      value={value ? String(value) : undefined}
      onChange={(v) => onChange(v ? Number(v) : undefined)}
      options={options}
    />
  );
}

/** Renders HTML that the backend sanitised with its allowlist before storing it. */
export function SafeHtml({ html, className }: { html: string | null; className?: string }) {
  if (!html) return null;
  return (
    <div
      className={cn(
        "prose prose-sm dark:prose-invert max-w-none [&_a]:underline [&_ol]:list-decimal [&_ol]:ps-5 [&_p]:my-1 [&_ul]:list-disc [&_ul]:ps-5",
        className,
      )}
      // Sanitised server-side (communications allowlist sanitiser) before storage.
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

const STATE_TONES: Record<StudentHomeworkState, "warning" | "info" | "danger" | "success"> = {
  pending: "warning",
  submitted: "info",
  late: "danger",
  evaluated: "success",
};

export function StudentStateBadge({ state }: { state: StudentHomeworkState }) {
  const t = useTranslations("homework.states");
  return <StatusBadge status={state} label={t(state)} tone={STATE_TONES[state]} />;
}

/** Files of a record with a download button each. */
export function FileList({
  files,
  onDownload,
  className,
}: {
  files: readonly HomeworkFile[];
  onDownload: (file: HomeworkFile) => Promise<void>;
  className?: string;
}) {
  const t = useTranslations("homework");
  const tErrors = useTranslations("errors");
  if (files.length === 0) return null;
  return (
    <ul className={cn("space-y-1", className)}>
      {files.map((file) => (
        <li
          key={file.file_id}
          className="flex items-center justify-between gap-2 rounded-md border px-3 py-1.5 text-sm"
        >
          <span className="flex min-w-0 items-center gap-2">
            <FileIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
            <span className="truncate">{file.original_name}</span>
            <span className="shrink-0 text-xs text-muted-foreground">
              {fileSize(file.size_bytes)}
            </span>
          </span>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t("download_file", { name: file.original_name })}
            onClick={() =>
              void onDownload(file).catch((error: unknown) =>
                toast.error(isApiError(error) ? error.message : tErrors("generic")),
              )
            }
          >
            <Download aria-hidden />
          </Button>
        </li>
      ))}
    </ul>
  );
}

export const ATTACHMENT_ACCEPT =
  ".pdf,.jpg,.jpeg,.png,.gif,.webp,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.txt";

/**
 * Multi-file uploader: every chosen file is uploaded right away through `upload` (validated
 * by the server) and the returned references are kept; the owning record sends their ids.
 */
export function AttachmentsInput({
  label,
  value,
  onChange,
  upload,
  max = 10,
  accept = ATTACHMENT_ACCEPT,
  hint,
  disabled,
}: {
  label: string;
  value: readonly HomeworkFile[];
  onChange: (files: HomeworkFile[]) => void;
  upload: (file: File) => Promise<HomeworkFile>;
  max?: number;
  accept?: string;
  hint?: string;
  disabled?: boolean;
}) {
  const t = useTranslations("homework");
  const tErrors = useTranslations("errors");
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [pending, setPending] = useState(false);

  const onFiles = async (list: FileList | null) => {
    if (!list || list.length === 0) return;
    const room = Math.max(0, max - value.length);
    const chosen = Array.from(list).slice(0, room);
    if (chosen.length < list.length) toast.error(t("too_many_files", { max }));
    setPending(true);
    const added: HomeworkFile[] = [];
    for (const file of chosen) {
      try {
        added.push(await upload(file));
      } catch (error) {
        toast.error(isApiError(error) ? error.message : tErrors("generic"));
      }
    }
    setPending(false);
    if (inputRef.current) inputRef.current.value = "";
    if (added.length > 0) onChange([...value, ...added]);
  };

  return (
    <div className="space-y-2">
      <label htmlFor={inputId} className="text-sm font-medium">
        {label}
      </label>
      <input
        id={inputId}
        ref={inputRef}
        type="file"
        multiple={max > 1}
        accept={accept}
        className="sr-only"
        disabled={disabled || pending}
        onChange={(event) => void onFiles(event.target.files)}
      />
      {value.length > 0 ? (
        <ul className="space-y-1">
          {value.map((file) => (
            <li
              key={file.file_id}
              className="flex items-center justify-between gap-2 rounded-md border px-3 py-1.5 text-sm"
            >
              <span className="flex min-w-0 items-center gap-2">
                <FileIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                <span className="truncate">{file.original_name}</span>
                <span className="shrink-0 text-xs text-muted-foreground">
                  {fileSize(file.size_bytes)}
                </span>
              </span>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                disabled={disabled}
                aria-label={t("remove_file", { name: file.original_name })}
                onClick={() => onChange(value.filter((f) => f.file_id !== file.file_id))}
              >
                <X aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      {value.length < max ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={disabled || pending}
          onClick={() => inputRef.current?.click()}
        >
          {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Paperclip aria-hidden />}
          {pending ? t("uploading") : t("add_files")}
        </Button>
      ) : null}
      <p className="text-xs text-muted-foreground">{hint ?? t("files_hint", { max })}</p>
    </div>
  );
}
