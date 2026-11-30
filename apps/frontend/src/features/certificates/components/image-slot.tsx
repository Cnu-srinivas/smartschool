"use client";

import { ImageIcon, Loader2, Trash2, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useRef } from "react";

import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";

interface ImageSlotProps {
  label: string;
  /** Short-lived signed URL of the current image (from the template read). */
  url: string | null;
  onUpload: (file: File) => void;
  onRemove: () => void;
  pending?: boolean;
  disabled?: boolean;
}

/** One template image (background, signature, logo): preview + upload/replace + remove. */
export function ImageSlot({ label, url, onUpload, onRemove, pending, disabled }: ImageSlotProps) {
  const t = useTranslations("certificates");
  const inputRef = useRef<HTMLInputElement>(null);
  const id = useId();
  return (
    <div className="space-y-2 rounded-lg border p-3">
      <Label htmlFor={id}>{label}</Label>
      <div className="flex items-center gap-3">
        <div className="flex size-16 shrink-0 items-center justify-center overflow-hidden rounded-md border bg-muted">
          {url ? (
            // eslint-disable-next-line @next/next/no-img-element -- signed, short-lived private URL
            <img src={url} alt={label} className="size-full object-contain" />
          ) : (
            <ImageIcon className="size-6 text-muted-foreground" aria-hidden />
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          <input
            ref={inputRef}
            id={id}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif"
            className="sr-only"
            disabled={disabled || pending}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) onUpload(file);
              event.target.value = "";
            }}
          />
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={disabled || pending}
            onClick={() => inputRef.current?.click()}
          >
            {pending ? <Loader2 className="animate-spin" aria-hidden /> : <Upload aria-hidden />}
            {url ? t("replace_image") : t("upload_image")}
          </Button>
          {url ? (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              disabled={disabled || pending}
              onClick={onRemove}
            >
              <Trash2 aria-hidden />
              {t("remove_image")}
            </Button>
          ) : null}
        </div>
      </div>
    </div>
  );
}
