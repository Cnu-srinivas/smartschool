"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { Eye, FileDown } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useRef } from "react";
import {
  useForm,
  useWatch,
  type Control,
  type FieldPath,
  type FieldValues,
  type Path,
  type UseFormSetError,
} from "react-hook-form";
import { toast } from "sonner";

import {
  EntityFormSheet,
  FieldShell,
  SelectField,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FormControl, FormField } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { isApiError } from "@/lib/api-client";
import { usePermission } from "@/lib/permissions";
import { useDebouncedValue } from "@/lib/use-debounced-value";

import { certificateKeys, certificatesApi, useCertificateMutation, usePlaceholders } from "../api";
import {
  EMPTY_CERTIFICATE_TEMPLATE,
  certificateFormToBody,
  certificateTemplateFormSchema,
  certificateTemplateToForm,
  placeholderToken,
  type CertificateTemplate,
  type CertificateTemplateFormValues,
} from "../schemas";
import { ImageSlot } from "./image-slot";

type HtmlField = "header_html" | "body_html" | "footer_html";
const FORM_FIELDS: readonly Path<CertificateTemplateFormValues>[] = [
  "name",
  "serial_prefix",
  "page_size",
  "orientation",
  "header_html",
  "body_html",
  "footer_html",
  "signature_label",
];

/** Maps the backend's `details.field` (placeholder/syntax errors) onto the form too. */
export function applyFieldError<T extends FieldValues>(
  error: unknown,
  setError: UseFormSetError<T>,
  fields: readonly Path<T>[],
): boolean {
  if (applyServerErrors(error, setError, fields)) return true;
  if (!isApiError(error)) return false;
  const details = error.details as { field?: unknown; unknown?: unknown } | null | undefined;
  const field = fields.find((f) => f === details?.field);
  if (!field) return false;
  const unknown = Array.isArray(details?.unknown) ? ` (${details.unknown.join(", ")})` : "";
  setError(field, { type: "server", message: `${error.message}${unknown}` });
  return true;
}

interface Cursor {
  field: HtmlField;
  start: number;
  end: number;
}

function HtmlSourceField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  rows,
  required,
  onCursor,
}: {
  control: Control<T>;
  name: N;
  label: string;
  description?: string;
  rows: number;
  required?: boolean;
  onCursor: (start: number, end: number) => void;
}) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FieldShell label={label} description={description} required={required}>
          <FormControl>
            <Textarea
              {...field}
              value={(field.value as string | undefined) ?? ""}
              rows={rows}
              dir="ltr"
              className="font-mono text-xs"
              spellCheck={false}
              onSelect={(e) =>
                onCursor(e.currentTarget.selectionStart, e.currentTarget.selectionEnd)
              }
              onFocus={(e) =>
                onCursor(e.currentTarget.selectionStart, e.currentTarget.selectionEnd)
              }
            />
          </FormControl>
        </FieldShell>
      )}
    />
  );
}

function LivePreview({
  values,
  templateId,
}: {
  values: CertificateTemplateFormValues;
  templateId: number | null;
}) {
  const t = useTranslations("certificates");
  const input = useDebouncedValue(
    {
      template_id: templateId,
      page_size: values.page_size,
      orientation: values.orientation,
      header_html: values.header_html,
      body_html: values.body_html,
      footer_html: values.footer_html,
      show_photo: values.show_photo,
      show_logo: values.show_logo,
      signature_label: values.signature_label.trim() || null,
    },
    500,
  );
  const query = useQuery({
    queryKey: [...certificateKeys.all, "preview", input],
    queryFn: () => certificatesApi.preview(input),
    retry: false,
  });
  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-sm font-medium">
        <Eye className="size-4" aria-hidden />
        {t("live_preview")}
      </div>
      {query.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : query.error ? (
        <p
          role="alert"
          className="rounded-md border border-destructive/40 p-3 text-sm text-destructive"
        >
          {isApiError(query.error) ? query.error.message : t("preview_failed")}
        </p>
      ) : (
        <iframe
          title={t("live_preview")}
          // No scripts, no same-origin: the document is server-sanitised and only displayed.
          sandbox=""
          srcDoc={query.data.document}
          className="h-80 w-full rounded-md border bg-white"
        />
      )}
      <p className="text-xs text-muted-foreground">{t("preview_hint")}</p>
    </div>
  );
}

export function CertificateTemplateSheet({
  template,
  open,
  onOpenChange,
  onSaved,
}: {
  template: CertificateTemplate | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSaved?: (template: CertificateTemplate) => void;
}) {
  const t = useTranslations("certificates");
  const canEdit = usePermission("student_certificate", "edit");
  const placeholders = usePlaceholders(open);
  const cursor = useRef<Cursor>({ field: "body_html", start: -1, end: -1 });
  const form = useForm<CertificateTemplateFormValues>({
    resolver: zodResolver(certificateTemplateFormSchema),
    defaultValues: EMPTY_CERTIFICATE_TEMPLATE,
  });
  useEffect(() => {
    if (open) {
      form.reset(template ? certificateTemplateToForm(template) : EMPTY_CERTIFICATE_TEMPLATE);
      cursor.current = { field: "body_html", start: -1, end: -1 };
    }
  }, [open, template, form]);
  const watched = useWatch({ control: form.control }) as CertificateTemplateFormValues;
  const values = useMemo(() => ({ ...EMPTY_CERTIFICATE_TEMPLATE, ...watched }), [watched]);

  const save = useCertificateMutation((body: Record<string, unknown>) =>
    template
      ? certificatesApi.updateTemplate(template.id, body)
      : certificatesApi.createTemplate(body),
  );
  const image = useCertificateMutation(
    ({ slot, file }: { slot: "background" | "signature"; file: File | null }) => {
      if (!template) throw new Error("no template");
      return file
        ? certificatesApi.uploadImage(template.id, slot, file)
        : certificatesApi.removeImage(template.id, slot);
    },
  );

  const insert = (key: string) => {
    const { field, start, end } = cursor.current;
    const current = form.getValues(field) ?? "";
    const token = placeholderToken(key);
    const at = start < 0 ? current.length : start;
    const until = end < 0 ? current.length : end;
    const next = `${current.slice(0, at)}${token}${current.slice(until)}`;
    form.setValue(field, next, { shouldDirty: true, shouldValidate: true });
    cursor.current = { field, start: at + token.length, end: at + token.length };
  };
  const track = (field: HtmlField) => (start: number, end: number) => {
    cursor.current = { field, start, end };
  };

  const locked = (template?.issued_count ?? 0) > 0;
  const current = image.data ?? template;

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      className="sm:max-w-3xl"
      title={template ? t("edit_template") : t("add_template")}
      description={t("template_sheet_description")}
      form={form}
      pending={save.isPending}
      onSubmit={(v) =>
        save.mutate(certificateFormToBody(v), {
          onSuccess: (saved) => {
            toast.success(template ? t("template_updated") : t("template_created"));
            onSaved?.(saved);
            onOpenChange(false);
          },
          onError: (error) => {
            applyFieldError(error, form.setError, FORM_FIELDS);
          },
        })
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="name" label={t("name")} required />
        <TextField
          control={form.control}
          name="serial_prefix"
          label={t("serial_prefix")}
          description={locked ? t("serial_prefix_locked") : t("serial_prefix_hint")}
          disabled={locked}
          required
        />
        <SelectField
          control={form.control}
          name="page_size"
          label={t("page_size")}
          options={[
            { value: "a4", label: "A4" },
            { value: "a5", label: "A5" },
            { value: "letter", label: t("letter") },
          ]}
        />
        <SelectField
          control={form.control}
          name="orientation"
          label={t("orientation")}
          options={[
            { value: "landscape", label: t("landscape") },
            { value: "portrait", label: t("portrait") },
          ]}
        />
      </div>

      <div className="space-y-2">
        <p className="text-sm font-medium">{t("placeholders")}</p>
        <p className="text-xs text-muted-foreground">{t("placeholders_hint")}</p>
        {placeholders.isPending ? (
          <Skeleton className="h-8 w-full" />
        ) : (
          <div className="flex max-h-32 flex-wrap gap-1 overflow-y-auto" dir="ltr">
            {(placeholders.data ?? []).map((p) => (
              <Badge key={p.key} variant="outline" asChild>
                <button type="button" title={p.label} onClick={() => insert(p.key)}>
                  {p.key}
                </button>
              </Badge>
            ))}
          </div>
        )}
      </div>

      <HtmlSourceField
        control={form.control}
        name="header_html"
        label={t("header_html")}
        rows={3}
        onCursor={track("header_html")}
      />
      <HtmlSourceField
        control={form.control}
        name="body_html"
        label={t("body_html")}
        description={t("html_hint")}
        rows={7}
        required
        onCursor={track("body_html")}
      />
      <HtmlSourceField
        control={form.control}
        name="footer_html"
        label={t("footer_html")}
        rows={3}
        onCursor={track("footer_html")}
      />
      <TextField control={form.control} name="signature_label" label={t("signature_label")} />
      <div className="grid gap-3 sm:grid-cols-3">
        <SwitchField control={form.control} name="show_logo" label={t("show_logo")} />
        <SwitchField control={form.control} name="show_photo" label={t("show_photo")} />
        <SwitchField control={form.control} name="is_active" label={t("active")} />
      </div>

      {template ? (
        <div className="grid gap-3 sm:grid-cols-2">
          <ImageSlot
            label={t("background_image")}
            url={current?.background_url ?? null}
            disabled={!canEdit}
            pending={image.isPending}
            onUpload={(file) =>
              image.mutate(
                { slot: "background", file },
                { onSuccess: () => toast.success(t("image_saved")) },
              )
            }
            onRemove={() => image.mutate({ slot: "background", file: null })}
          />
          <ImageSlot
            label={t("signature_image")}
            url={current?.signature_url ?? null}
            disabled={!canEdit}
            pending={image.isPending}
            onUpload={(file) =>
              image.mutate(
                { slot: "signature", file },
                { onSuccess: () => toast.success(t("image_saved")) },
              )
            }
            onRemove={() => image.mutate({ slot: "signature", file: null })}
          />
          <Button
            type="button"
            variant="outline"
            className="sm:col-span-2"
            onClick={() =>
              void certificatesApi
                .previewPdf(template.id)
                .catch((error: unknown) =>
                  toast.error(isApiError(error) ? error.message : t("preview_failed")),
                )
            }
          >
            <FileDown aria-hidden />
            {t("preview_pdf")}
          </Button>
        </div>
      ) : (
        <p className="text-xs text-muted-foreground">{t("images_after_save")}</p>
      )}

      {open ? <LivePreview values={values} templateId={template?.id ?? null} /> : null}
    </EntityFormSheet>
  );
}
