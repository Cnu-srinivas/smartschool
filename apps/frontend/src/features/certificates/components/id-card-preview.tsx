"use client";

import { UserRound } from "lucide-react";
import { useTranslations } from "next-intl";

import { cn } from "@/lib/utils";

import type { IdCardField, IdCardKind, IdCardTemplateFormValues } from "../schemas";

interface IdCardPreviewProps {
  kind: IdCardKind;
  values: IdCardTemplateFormValues;
  /** Field registry (labels + sample values) from GET /id-cards/fields. */
  registry: IdCardField[];
  schoolName: string;
  logoUrl?: string | null;
  signatureUrl?: string | null;
  backgroundUrl?: string | null;
}

/**
 * Client-side, to-scale (CR80, 85.6 x 54 mm) preview of an ID card template with sample
 * data. The printed PDF is rendered by the server from the same settings.
 */
export function IdCardPreview({
  kind,
  values,
  registry,
  schoolName,
  logoUrl,
  signatureUrl,
  backgroundUrl,
}: IdCardPreviewProps) {
  const t = useTranslations("certificates");
  const vertical = values.layout === "vertical";
  const byKey = new Map(registry.map((f) => [f.key, f]));
  const rows = values.fields
    .map((key) => byKey.get(key))
    .filter((f): f is IdCardField => f !== undefined);
  const name = kind === "student" ? "Ann Marie Lee" : "Maria Doe";
  const school = values.school_name.trim() || schoolName;

  const photo = values.show_photo ? (
    <div
      className="flex h-[88px] w-[72px] shrink-0 items-center justify-center rounded-sm border bg-muted"
      aria-hidden
    >
      <UserRound className="size-8 text-muted-foreground" />
    </div>
  ) : null;

  return (
    <figure
      aria-label={t("card_preview")}
      data-testid="id-card-preview"
      data-layout={values.layout}
      className={cn(
        "relative overflow-hidden rounded-lg border shadow-sm",
        vertical ? "h-[342px] w-[216px]" : "h-[216px] w-[342px]",
      )}
      style={{ backgroundColor: values.background_color, color: values.text_color }}
    >
      {backgroundUrl ? (
        // eslint-disable-next-line @next/next/no-img-element -- signed private URL
        <img src={backgroundUrl} alt="" className="absolute inset-0 size-full object-cover" />
      ) : null}
      <div className="relative">
        <div
          className="flex items-center gap-2 px-2 py-1.5 text-white"
          style={{ backgroundColor: values.header_color }}
        >
          {values.show_logo && logoUrl ? (
            // eslint-disable-next-line @next/next/no-img-element -- signed private URL
            <img src={logoUrl} alt="" className="h-8 max-w-12 object-contain" />
          ) : null}
          <div className="min-w-0">
            <div className="truncate text-sm font-bold">{school}</div>
            {values.school_address.trim() ? (
              <div className="truncate text-[10px]">{values.school_address}</div>
            ) : null}
          </div>
        </div>
        <div className="my-1 text-center text-[11px] font-bold uppercase">{values.title}</div>
        <div className={cn("flex gap-2 px-2", vertical && "flex-col items-center")}>
          {photo}
          <div className={cn("min-w-0", vertical && "text-center")}>
            <div className="text-sm font-bold">{name}</div>
            <dl className="mt-0.5 grid grid-cols-[auto_1fr] gap-x-2 text-[10px]">
              {rows.map((f) => (
                <div key={f.key} className="contents">
                  <dt className="font-semibold">{f.label}</dt>
                  <dd className="truncate text-start">{f.sample || "-"}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>
      </div>
      <div className="absolute inset-x-2 bottom-1.5 flex items-end justify-between gap-2 text-[9px]">
        <div>
          {values.show_barcode ? (
            <div
              data-testid="barcode-placeholder"
              className="h-6 w-28"
              style={{
                backgroundImage:
                  "repeating-linear-gradient(90deg, #000 0 1px, transparent 1px 3px, #000 3px 5px, transparent 5px 6px)",
              }}
              aria-label={t("barcode")}
              role="img"
            />
          ) : null}
          {values.valid_until ? <div>{t("valid_until", { date: values.valid_until })}</div> : null}
        </div>
        {signatureUrl || values.signature_label.trim() ? (
          <div className="text-center">
            {signatureUrl ? (
              // eslint-disable-next-line @next/next/no-img-element -- signed private URL
              <img src={signatureUrl} alt="" className="mx-auto h-5 max-w-20 object-contain" />
            ) : null}
            {values.signature_label.trim() ? (
              <div className="border-t" style={{ borderColor: values.text_color }}>
                {values.signature_label}
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    </figure>
  );
}
