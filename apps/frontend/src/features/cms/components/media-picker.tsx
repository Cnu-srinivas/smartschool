"use client";

import { Check, ImageIcon, ImagePlus, Loader2, Search, Upload, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useRef, useState } from "react";
import type { FieldPath, FieldValues, UseFormReturn } from "react-hook-form";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { FieldShell } from "@/components/form";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FormControl, FormField } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { MAX_UPLOAD_BYTES } from "@/features/files/schemas";
import { useDebouncedValue } from "@/lib/use-debounced-value";
import { usePermission } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import { useCmsMedia, useCmsMediaItem, useUploadCmsMedia } from "../api";
import type { CmsMedia, CmsMediaRef } from "../schemas";

const PAGE_SIZE = 24;

interface MediaPickerDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Called with the chosen images (one item unless `multiple`). */
  onSelect: (media: CmsMedia[]) => void;
  multiple?: boolean;
  title?: string;
}

/** Choose images from the media library (and upload new ones in place). */
export function MediaPickerDialog({
  open,
  onOpenChange,
  onSelect,
  multiple = false,
  title,
}: MediaPickerDialogProps) {
  const t = useTranslations("cms");
  const canUpload = usePermission("cms_media", "add");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<CmsMedia[]>([]);
  const q = useDebouncedValue(search, 300);
  const query = useCmsMedia({ kind: "image", q: q || undefined, page, size: PAGE_SIZE }, open);
  const upload = useUploadCmsMedia();
  const fileInput = useRef<HTMLInputElement>(null);
  const inputId = useId();

  useEffect(() => {
    if (open) {
      setSelected([]);
      setSearch("");
      setPage(1);
    }
  }, [open]);

  const choose = (media: CmsMedia) => {
    if (!multiple) {
      onSelect([media]);
      onOpenChange(false);
      return;
    }
    setSelected((list) =>
      list.some((m) => m.id === media.id)
        ? list.filter((m) => m.id !== media.id)
        : [...list, media],
    );
  };

  const uploadFiles = async (files: FileList | null) => {
    const list = Array.from(files ?? []);
    for (const file of list) {
      if (file.size > MAX_UPLOAD_BYTES) {
        toast.error(t("file_too_large", { name: file.name }));
        continue;
      }
      try {
        const media = await upload.mutateAsync({ file, kind: "image" });
        toast.success(t("uploaded", { name: media.original_name }));
        if (multiple) setSelected((current) => [...current, media]);
        else {
          onSelect([media]);
          onOpenChange(false);
          break;
        }
      } catch {
        // The global mutation handler shows the server message.
      }
    }
    if (fileInput.current) fileInput.current.value = "";
  };

  const data = query.data;
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{title ?? t("choose_image")}</DialogTitle>
          <DialogDescription>{t("choose_image_hint")}</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <div className="relative flex-1">
            <Search
              className="pointer-events-none absolute start-2.5 top-2.5 size-4 text-muted-foreground"
              aria-hidden
            />
            <Input
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              placeholder={t("search_media")}
              aria-label={t("search_media")}
              className="ps-8"
            />
          </div>
          {canUpload ? (
            <>
              <input
                ref={fileInput}
                id={inputId}
                type="file"
                accept="image/png,image/jpeg,image/gif,image/webp"
                multiple={multiple}
                className="sr-only"
                onChange={(e) => void uploadFiles(e.target.files)}
              />
              <Button
                type="button"
                variant="outline"
                disabled={upload.isPending}
                onClick={() => fileInput.current?.click()}
              >
                {upload.isPending ? (
                  <Loader2 className="animate-spin" aria-hidden />
                ) : (
                  <Upload aria-hidden />
                )}
                {t("upload")}
              </Button>
            </>
          ) : null}
        </div>
        <div className="max-h-[50vh] min-h-48 overflow-y-auto">
          {query.isPending ? (
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
              {Array.from({ length: 8 }, (_, i) => (
                <Skeleton key={i} className="aspect-square w-full" />
              ))}
            </div>
          ) : query.error ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : data && data.items.length === 0 ? (
            <EmptyState icon={ImageIcon} title={t("no_images")} description={t("no_images_hint")} />
          ) : (
            <ul className="grid grid-cols-3 gap-2 sm:grid-cols-4" aria-label={t("media_library")}>
              {data?.items.map((media) => {
                const isSelected = selected.some((m) => m.id === media.id);
                return (
                  <li key={media.id}>
                    <button
                      type="button"
                      onClick={() => choose(media)}
                      aria-pressed={multiple ? isSelected : undefined}
                      aria-label={media.title ?? media.original_name}
                      className={cn(
                        "group relative block aspect-square w-full overflow-hidden rounded-md border bg-muted outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        isSelected && "ring-2 ring-primary",
                      )}
                    >
                      {/* eslint-disable-next-line @next/next/no-img-element -- API-served public file */}
                      <img
                        src={media.url}
                        alt=""
                        loading="lazy"
                        className="size-full object-cover transition-transform group-hover:scale-105"
                      />
                      {isSelected ? (
                        <span className="absolute end-1 top-1 flex size-6 items-center justify-center rounded-full bg-primary text-primary-foreground">
                          <Check className="size-4" aria-hidden />
                        </span>
                      ) : null}
                      <span className="absolute inset-x-0 bottom-0 truncate bg-background/80 px-1 py-0.5 text-start text-xs">
                        {media.title ?? media.original_name}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
        {pages > 1 ? (
          <div className="flex items-center justify-between text-sm">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
            >
              {t("previous")}
            </Button>
            <span>{t("page_of", { page, pages })}</span>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={page >= pages}
              onClick={() => setPage((p) => p + 1)}
            >
              {t("next")}
            </Button>
          </div>
        ) : null}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            {t("cancel")}
          </Button>
          {multiple ? (
            <Button
              type="button"
              disabled={selected.length === 0}
              onClick={() => {
                onSelect(selected);
                onOpenChange(false);
              }}
            >
              {t("add_selected", { count: selected.length })}
            </Button>
          ) : null}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

interface MediaPickerFieldProps<T extends FieldValues> {
  form: UseFormReturn<T>;
  name: FieldPath<T>;
  label: string;
  description?: string;
  required?: boolean;
  /** The current image as returned by the API (avoids a fetch for the preview). */
  initial?: CmsMediaRef | null;
}

/** An image chosen from the media library, stored as a media id (`number | null`). */
export function MediaPickerField<T extends FieldValues>({
  form,
  name,
  label,
  description,
  required,
  initial,
}: MediaPickerFieldProps<T>) {
  const t = useTranslations("cms");
  const [open, setOpen] = useState(false);
  const [preview, setPreview] = useState<{ id: number; url: string; title: string | null } | null>(
    initial ?? null,
  );
  const value = form.watch(name) as number | null | undefined;
  const needsFetch = typeof value === "number" && value > 0 && preview?.id !== value;
  const fetched = useCmsMediaItem(needsFetch ? value : null);

  useEffect(() => {
    if (initial) setPreview(initial);
  }, [initial]);

  const shown =
    typeof value === "number" && value > 0
      ? preview?.id === value
        ? preview
        : fetched.data
          ? { id: fetched.data.id, url: fetched.data.url, title: fetched.data.title }
          : null
      : null;

  return (
    <FormField
      control={form.control}
      name={name}
      render={({ field }) => (
        <FieldShell label={label} description={description} required={required}>
          <FormControl>
            <div className="flex items-center gap-3">
              <div className="flex size-20 shrink-0 items-center justify-center overflow-hidden rounded-md border bg-muted">
                {shown ? (
                  // eslint-disable-next-line @next/next/no-img-element -- API-served public file
                  <img src={shown.url} alt={shown.title ?? ""} className="size-full object-cover" />
                ) : (
                  <ImageIcon className="size-6 text-muted-foreground" aria-hidden />
                )}
              </div>
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="outline" size="sm" onClick={() => setOpen(true)}>
                  <ImagePlus aria-hidden />
                  {shown ? t("change_image") : t("choose_image")}
                </Button>
                {typeof field.value === "number" ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => field.onChange(null)}
                  >
                    <X aria-hidden />
                    {t("remove_image")}
                  </Button>
                ) : null}
              </div>
            </div>
          </FormControl>
          <MediaPickerDialog
            open={open}
            onOpenChange={setOpen}
            onSelect={([media]) => {
              if (!media) return;
              setPreview({ id: media.id, url: media.url, title: media.title });
              field.onChange(media.id);
            }}
          />
        </FieldShell>
      )}
    />
  );
}
