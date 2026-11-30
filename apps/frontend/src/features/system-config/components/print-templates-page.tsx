"use client";

import { ImageUp, Loader2, Save, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { Can, usePermission } from "@/lib/permissions";

import { usePrintTemplates, useUpdatePrintTemplate, useUploadHeaderImage } from "../api";
import { PRINT_HTML_MAX, type PrintTemplate } from "../schemas";

/** Sandboxed preview document (no scripts; the server sanitises on save anyway). */
export function previewDocument(header: string, footer: string, image: string | null): string {
  const img = image
    ? `<img src="${image.replace(/"/g, "&quot;")}" alt="" style="max-width:100%;max-height:120px;display:block;margin:0 auto 8px">`
    : "";
  return `<!doctype html><html><head><meta charset="utf-8"><style>body{font-family:sans-serif;font-size:13px;margin:12px;color:#111}hr{border:0;border-top:1px dashed #bbb;margin:16px 0}</style></head><body>${img}${header}<hr>${footer}</body></html>`;
}

function TemplateEditor({ template }: { template: PrintTemplate }) {
  const t = useTranslations("systemConfig");
  const canEdit = usePermission("print_header_footer", "edit");
  const save = useUpdatePrintTemplate();
  const upload = useUploadHeaderImage();
  const fileInput = useRef<HTMLInputElement>(null);
  const [header, setHeader] = useState(template.header_html);
  const [footer, setFooter] = useState(template.footer_html);
  useEffect(() => {
    setHeader(template.header_html);
    setFooter(template.footer_html);
  }, [template]);
  const disabled = !canEdit || save.isPending;
  const tooLong = header.length > PRINT_HTML_MAX || footer.length > PRINT_HTML_MAX;

  const persist = (imageId: number | null) =>
    save.mutate(
      {
        kind: template.kind,
        body: { header_html: header, footer_html: footer, header_image_file_id: imageId },
      },
      { onSuccess: () => toast.success(t("saved")) },
    );

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>{t(`print_kind_${template.kind}`)}</CardTitle>
          <CardDescription>{t("print_editor_description")}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <Label>{t("header_image")}</Label>
            {template.header_image_url ? (
              // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
              <img
                src={template.header_image_url}
                alt={t("header_image")}
                className="max-h-32 rounded border object-contain"
              />
            ) : (
              <p className="text-sm text-muted-foreground">{t("no_header_image")}</p>
            )}
            <Can perm="print_header_footer:edit">
              <div className="flex flex-wrap gap-2">
                <input
                  ref={fileInput}
                  type="file"
                  accept="image/png,image/jpeg,image/gif,image/webp"
                  className="sr-only"
                  aria-label={t("upload_header_image")}
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = "";
                    if (file)
                      upload.mutate(
                        { kind: template.kind, file },
                        { onSuccess: () => toast.success(t("image_uploaded")) },
                      );
                  }}
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={upload.isPending}
                  onClick={() => fileInput.current?.click()}
                >
                  {upload.isPending ? (
                    <Loader2 className="animate-spin" aria-hidden />
                  ) : (
                    <ImageUp aria-hidden />
                  )}
                  {t("upload_header_image")}
                </Button>
                {template.header_image_file_id ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    disabled={disabled}
                    onClick={() => persist(null)}
                  >
                    <Trash2 aria-hidden />
                    {t("remove_image")}
                  </Button>
                ) : null}
              </div>
            </Can>
          </div>
          <div className="space-y-1">
            <Label htmlFor={`header-${template.kind}`}>{t("header_html")}</Label>
            <Textarea
              id={`header-${template.kind}`}
              dir="ltr"
              rows={6}
              className="font-mono text-xs"
              value={header}
              disabled={disabled}
              onChange={(event) => setHeader(event.target.value)}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor={`footer-${template.kind}`}>{t("footer_html")}</Label>
            <Textarea
              id={`footer-${template.kind}`}
              dir="ltr"
              rows={4}
              className="font-mono text-xs"
              value={footer}
              disabled={disabled}
              onChange={(event) => setFooter(event.target.value)}
            />
          </div>
          <p className="text-xs text-muted-foreground">{t("html_sanitised_hint")}</p>
          {tooLong ? (
            <p role="alert" className="text-sm text-destructive">
              {t("html_too_long", { max: PRINT_HTML_MAX })}
            </p>
          ) : null}
          <Can perm="print_header_footer:edit">
            <Button
              type="button"
              disabled={disabled || tooLong}
              onClick={() => persist(template.header_image_file_id)}
            >
              {save.isPending ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <Save aria-hidden />
              )}
              {t("save")}
            </Button>
          </Can>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>{t("preview")}</CardTitle>
          <CardDescription>{t("preview_description")}</CardDescription>
        </CardHeader>
        <CardContent>
          <iframe
            title={t("preview")}
            sandbox=""
            className="h-80 w-full rounded border bg-white"
            srcDoc={previewDocument(header, footer, template.header_image_url)}
          />
        </CardContent>
      </Card>
    </div>
  );
}

export function PrintTemplatesPage() {
  const t = useTranslations("systemConfig");
  const query = usePrintTemplates();
  return (
    <RequirePermission perm="print_header_footer:view">
      <PageHeader title={t("print_title")} description={t("print_description")} />
      {query.isPending ? (
        <Skeleton className="h-96 w-full" aria-busy />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <Tabs defaultValue={query.data[0]?.kind ?? "general"} className="space-y-4">
          <TabsList className="h-auto flex-wrap">
            {query.data.map((template) => (
              <TabsTrigger key={template.kind} value={template.kind} className="gap-2">
                {t(`print_kind_${template.kind}`)}
                {template.is_configured ? (
                  <StatusBadge status="ready" label={t("configured")} />
                ) : null}
              </TabsTrigger>
            ))}
          </TabsList>
          {query.data.map((template) => (
            <TabsContent key={template.kind} value={template.kind}>
              <TemplateEditor template={template} />
            </TabsContent>
          ))}
        </Tabs>
      )}
    </RequirePermission>
  );
}
