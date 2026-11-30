"use client";

import { ChevronLeft, ChevronRight, FileIcon, Loader2, Paperclip, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useRef } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { isApiError } from "@/lib/api-client";

import { usePortalUpload } from "../api";
import type { PortalUpload } from "../schemas";
import { fileSize } from "../utils";

/** Previous / next pager for the portal's short lists. */
export function SimplePager({
  page,
  size,
  total,
  onPageChange,
}: {
  page: number;
  size: number;
  total: number;
  onPageChange: (page: number) => void;
}) {
  const t = useTranslations("portal");
  const pages = Math.max(1, Math.ceil(total / size));
  if (pages <= 1) return null;
  return (
    <nav aria-label={t("pagination")} className="flex items-center justify-between gap-2 pt-2">
      <Button
        variant="outline"
        size="sm"
        disabled={page <= 1}
        onClick={() => onPageChange(page - 1)}
      >
        <ChevronLeft className="rtl:rotate-180" aria-hidden />
        {t("previous")}
      </Button>
      <span className="text-sm text-muted-foreground" aria-live="polite">
        {t("page_of", { page, pages })}
      </span>
      <Button
        variant="outline"
        size="sm"
        disabled={page >= pages}
        onClick={() => onPageChange(page + 1)}
      >
        {t("next")}
        <ChevronRight className="rtl:rotate-180" aria-hidden />
      </Button>
    </nav>
  );
}

export const ATTACHMENT_ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx";

/**
 * Uploads a file right away through POST /portal/uploads (validated server-side) and reports
 * the stored file; the owning request references its id when submitted.
 */
export function AttachmentInput({
  label,
  value,
  onChange,
  disabled,
}: {
  label: string;
  value: PortalUpload | null;
  onChange: (file: PortalUpload | null) => void;
  disabled?: boolean;
}) {
  const t = useTranslations("portal");
  const tErrors = useTranslations("errors");
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const upload = usePortalUpload();

  const onFile = (file: File | undefined) => {
    if (!file) return;
    upload.mutate(file, {
      onSuccess: (stored) => onChange(stored),
      onError: (error) => toast.error(isApiError(error) ? error.message : tErrors("generic")),
      onSettled: () => {
        if (inputRef.current) inputRef.current.value = "";
      },
    });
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
        accept={ATTACHMENT_ACCEPT}
        className="sr-only"
        disabled={disabled || upload.isPending}
        onChange={(event) => onFile(event.target.files?.[0])}
      />
      {value ? (
        <div className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
          <span className="flex min-w-0 items-center gap-2">
            <FileIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
            <span className="truncate">{value.original_name}</span>
            <span className="shrink-0 text-xs text-muted-foreground">
              {fileSize(value.size_bytes)}
            </span>
          </span>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t("remove_attachment")}
            onClick={() => onChange(null)}
            disabled={disabled}
          >
            <X aria-hidden />
          </Button>
        </div>
      ) : (
        <Button
          type="button"
          variant="outline"
          disabled={disabled || upload.isPending}
          onClick={() => inputRef.current?.click()}
        >
          {upload.isPending ? (
            <Loader2 className="animate-spin" aria-hidden />
          ) : (
            <Paperclip aria-hidden />
          )}
          {upload.isPending ? t("uploading") : t("choose_file")}
        </Button>
      )}
      <p className="text-xs text-muted-foreground">{t("attachment_hint")}</p>
    </div>
  );
}
