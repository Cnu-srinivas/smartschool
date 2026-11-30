"use client";

import { ImageIcon, Loader2, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { IMAGE_ACCEPT } from "@/features/files/schemas";

import { useUploadLogo } from "../api";

const MAX_LOGO_BYTES = 2 * 1024 * 1024;

/** POST /settings/logo: uploads and applies the school logo in one step. */
export function LogoUploader({
  logoUrl,
  disabled,
}: {
  logoUrl: string | null;
  disabled?: boolean;
}) {
  const t = useTranslations("settings");
  const tForm = useTranslations("form");
  const inputRef = useRef<HTMLInputElement>(null);
  const upload = useUploadLogo();

  return (
    <div className="flex flex-wrap items-center gap-4">
      <div className="flex size-20 items-center justify-center overflow-hidden rounded-lg border bg-muted">
        {logoUrl ? (
          // eslint-disable-next-line @next/next/no-img-element -- API-served public file
          <img src={logoUrl} alt={t("logo")} className="size-full object-contain" />
        ) : (
          <ImageIcon className="size-8 text-muted-foreground" aria-hidden />
        )}
      </div>
      <div className="space-y-1">
        <input
          ref={inputRef}
          type="file"
          accept={IMAGE_ACCEPT}
          className="sr-only"
          tabIndex={-1}
          aria-hidden
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (!file) return;
            if (file.size > MAX_LOGO_BYTES) {
              toast.error(tForm("file_too_large", { max: 2 }));
              return;
            }
            upload.mutate(file, { onSuccess: () => toast.success(t("logo_updated")) });
          }}
        />
        <Button
          type="button"
          variant="outline"
          disabled={disabled || upload.isPending}
          onClick={() => inputRef.current?.click()}
        >
          {upload.isPending ? (
            <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
          ) : (
            <Upload data-icon="inline-start" aria-hidden />
          )}
          {logoUrl ? t("change_logo") : t("upload_logo")}
        </Button>
        <p className="text-sm text-muted-foreground">{t("logo_hint")}</p>
      </div>
    </div>
  );
}
