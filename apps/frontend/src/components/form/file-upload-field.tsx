"use client";

import { FileIcon, Loader2, Upload, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useRef, useState } from "react";
import type { FieldPath, FieldValues } from "react-hook-form";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { FormControl, FormField } from "@/components/ui/form";
import { useUploadFile } from "@/features/files/api";
import { MAX_UPLOAD_BYTES, type FileKind, type FileMeta } from "@/features/files/schemas";
import { isApiError } from "@/lib/api-client";

import { FieldShell, type BaseFieldProps } from "./field-shell";

interface FileUploadFieldProps<
  T extends FieldValues,
  N extends FieldPath<T>,
> extends BaseFieldProps<T, N> {
  /** e.g. "image/*" or ".pdf,.docx". The server re-validates type and size. */
  accept?: string;
  maxBytes?: number;
  /** Storage category sent to POST /files (snake_case). */
  category?: string;
  /** Server-side validation profile. */
  kind?: FileKind;
  /** Current file (edit forms), for the preview; `url` from GET /files/{id}/signed-url. */
  initialFile?: PreviewFile | null;
  /** Called after a successful upload (e.g. to show the new logo elsewhere). */
  onUploaded?: (file: FileMeta) => void;
}

interface PreviewFile {
  filename: string;
  url: string;
  content_type: string;
}

/**
 * Uploads immediately through POST /files and stores the returned file id in the form
 * (`number | null`). The owning entity references the id when the form is saved.
 */
export function FileUploadField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
  accept,
  maxBytes = MAX_UPLOAD_BYTES,
  category = "general",
  kind = "any",
  initialFile = null,
  onUploaded,
}: FileUploadFieldProps<T, N>) {
  const t = useTranslations("form");
  const inputRef = useRef<HTMLInputElement>(null);
  const inputId = useId();
  const upload = useUploadFile();
  const [current, setCurrent] = useState<PreviewFile | null>(initialFile);

  return (
    <FormField
      control={control}
      name={name}
      render={({ field, fieldState }) => {
        const handleFile = (file: File | undefined) => {
          if (!file) return;
          if (file.size > maxBytes) {
            toast.error(t("file_too_large", { max: Math.round(maxBytes / 1024 / 1024) }));
            return;
          }
          upload.mutate(
            { file, category, kind },
            {
              onSuccess: (meta) => {
                setCurrent({
                  filename: meta.original_name,
                  url: URL.createObjectURL(file),
                  content_type: meta.content_type,
                });
                field.onChange(meta.id);
                onUploaded?.(meta);
                toast.success(t("file_uploaded"));
              },
              onError: (error) => {
                if (!isApiError(error)) toast.error(t("upload_failed"));
              },
            },
          );
        };
        const isImage = current?.content_type.startsWith("image/");

        return (
          <FieldShell
            label={label}
            description={description}
            required={required}
            className={className}
          >
            <div className="flex flex-wrap items-center gap-3">
              {current && field.value !== null ? (
                isImage ? (
                  // eslint-disable-next-line @next/next/no-img-element -- blob or signed URL
                  <img
                    src={current.url}
                    alt={current.filename}
                    className="size-16 rounded-md border object-contain"
                  />
                ) : (
                  <span className="inline-flex items-center gap-2 rounded-md border px-3 py-2 text-sm">
                    <FileIcon className="size-4" aria-hidden />
                    {current.filename}
                  </span>
                )
              ) : null}
              <input
                ref={inputRef}
                id={inputId}
                type="file"
                accept={accept}
                className="sr-only"
                tabIndex={-1}
                onChange={(event) => {
                  handleFile(event.target.files?.[0]);
                  event.target.value = "";
                }}
              />
              <FormControl>
                <Button
                  type="button"
                  variant="outline"
                  disabled={disabled || upload.isPending}
                  onClick={() => inputRef.current?.click()}
                  aria-invalid={Boolean(fieldState.error)}
                >
                  {upload.isPending ? (
                    <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
                  ) : (
                    <Upload data-icon="inline-start" aria-hidden />
                  )}
                  {upload.isPending
                    ? t("uploading")
                    : current
                      ? t("replace_file")
                      : t("choose_file")}
                </Button>
              </FormControl>
              {current && field.value !== null && !required ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={disabled || upload.isPending}
                  onClick={() => {
                    setCurrent(null);
                    field.onChange(null);
                  }}
                >
                  <X data-icon="inline-start" aria-hidden />
                  {t("remove_file")}
                </Button>
              ) : null}
            </div>
          </FieldShell>
        );
      }}
    />
  );
}
