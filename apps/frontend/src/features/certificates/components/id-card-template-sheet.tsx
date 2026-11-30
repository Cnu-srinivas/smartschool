"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { FileDown } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo } from "react";
import { useForm, useWatch, type Control, type Path } from "react-hook-form";
import { toast } from "sonner";

import {
  DateField,
  EntityFormSheet,
  FieldShell,
  SelectField,
  SwitchField,
  TextField,
} from "@/components/form";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { FormControl, FormField } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { usePublicSettings } from "@/features/settings/api";
import { isApiError } from "@/lib/api-client";
import { usePermission } from "@/lib/permissions";

import { idCardsApi, useIdCardFields, useIdCardMutation, type ImageSlot as Slot } from "../api";
import {
  emptyIdCardTemplate,
  idCardFormToBody,
  idCardTemplateFormSchema,
  idCardTemplateToForm,
  type IdCardField,
  type IdCardKind,
  type IdCardTemplate,
  type IdCardTemplateFormValues,
} from "../schemas";
import { applyFieldError } from "./certificate-template-sheet";
import { IdCardPreview } from "./id-card-preview";
import { ImageSlot } from "./image-slot";

const FORM_FIELDS: readonly Path<IdCardTemplateFormValues>[] = [
  "name",
  "title",
  "school_name",
  "school_address",
  "header_color",
  "text_color",
  "background_color",
  "fields",
  "signature_label",
];

function ColorField({
  control,
  name,
  label,
}: {
  control: Control<IdCardTemplateFormValues>;
  name: "header_color" | "text_color" | "background_color";
  label: string;
}) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FieldShell label={label}>
          <FormControl>
            <Input type="color" className="h-9 w-full p-1" {...field} />
          </FormControl>
        </FieldShell>
      )}
    />
  );
}

function FieldsChecklist({
  control,
  registry,
  label,
}: {
  control: Control<IdCardTemplateFormValues>;
  registry: IdCardField[];
  label: string;
}) {
  return (
    <FormField
      control={control}
      name="fields"
      render={({ field }) => {
        const chosen = new Set(field.value);
        const toggle = (key: string, on: boolean) => {
          const next = new Set(chosen);
          if (on) next.add(key);
          else next.delete(key);
          field.onChange(registry.map((f) => f.key).filter((k) => next.has(k)));
        };
        return (
          <FieldShell label={label}>
            <div
              role="group"
              aria-label={label}
              className="grid gap-2 rounded-md border p-3 sm:grid-cols-2"
            >
              {registry.map((f) => {
                const id = `card-field-${f.key}`;
                return (
                  <div key={f.key} className="flex items-center gap-2">
                    <Checkbox
                      id={id}
                      checked={chosen.has(f.key)}
                      onCheckedChange={(on) => toggle(f.key, on === true)}
                    />
                    <Label htmlFor={id} className="font-normal">
                      {f.label}
                    </Label>
                  </div>
                );
              })}
            </div>
          </FieldShell>
        );
      }}
    />
  );
}

export function IdCardTemplateSheet({
  kind,
  template,
  open,
  onOpenChange,
}: {
  kind: IdCardKind;
  template: IdCardTemplate | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("certificates");
  const fields = useIdCardFields();
  const settings = usePublicSettings();
  const canEdit = usePermission(kind === "student" ? "student_id_card" : "staff_id_card", "edit");
  const form = useForm<IdCardTemplateFormValues>({
    resolver: zodResolver(idCardTemplateFormSchema),
    defaultValues: emptyIdCardTemplate(kind),
  });
  useEffect(() => {
    if (open) form.reset(template ? idCardTemplateToForm(template) : emptyIdCardTemplate(kind));
  }, [open, template, kind, form]);
  const watched = useWatch({ control: form.control }) as IdCardTemplateFormValues;
  const values = useMemo(() => ({ ...emptyIdCardTemplate(kind), ...watched }), [watched, kind]);

  const save = useIdCardMutation((body: Record<string, unknown>) =>
    template
      ? idCardsApi.updateTemplate(kind, template.id, body)
      : idCardsApi.createTemplate(kind, body),
  );
  const image = useIdCardMutation(({ slot, file }: { slot: Slot; file: File | null }) => {
    if (!template) throw new Error("no template");
    return file
      ? idCardsApi.uploadImage(kind, template.id, slot, file)
      : idCardsApi.removeImage(kind, template.id, slot);
  });
  const current = image.data ?? template;
  const registry = fields.data?.[kind] ?? [];

  const slots: { slot: Slot; label: string; url: string | null }[] = [
    { slot: "logo", label: t("logo_image"), url: current?.logo_url ?? null },
    { slot: "signature", label: t("signature_image"), url: current?.signature_url ?? null },
    { slot: "background", label: t("background_image"), url: current?.background_url ?? null },
  ];

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      className="sm:max-w-3xl"
      title={template ? t("edit_card_template") : t("add_card_template")}
      description={t(kind === "student" ? "student_card_description" : "staff_card_description")}
      form={form}
      pending={save.isPending}
      onSubmit={(v) =>
        save.mutate(idCardFormToBody(v), {
          onSuccess: () => {
            toast.success(template ? t("template_updated") : t("template_created"));
            onOpenChange(false);
          },
          onError: (error) => {
            applyFieldError(error, form.setError, FORM_FIELDS);
          },
        })
      }
    >
      <div className="flex justify-center rounded-lg bg-muted/40 p-4">
        {fields.isPending ? (
          <Skeleton className="h-[216px] w-[342px]" />
        ) : (
          <IdCardPreview
            kind={kind}
            values={values}
            registry={registry}
            schoolName={settings.data?.name ?? ""}
            logoUrl={current?.logo_url ?? settings.data?.logo_url ?? null}
            signatureUrl={current?.signature_url ?? null}
            backgroundUrl={current?.background_url ?? null}
          />
        )}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="name" label={t("name")} required />
        <TextField control={form.control} name="title" label={t("card_title")} required />
        <SelectField
          control={form.control}
          name="layout"
          label={t("layout")}
          options={[
            { value: "horizontal", label: t("horizontal") },
            { value: "vertical", label: t("vertical") },
          ]}
        />
        <DateField control={form.control} name="valid_until" label={t("valid_until_label")} />
        <TextField
          control={form.control}
          name="school_name"
          label={t("school_name_override")}
          description={t("school_override_hint")}
        />
        <TextField control={form.control} name="school_address" label={t("school_address")} />
      </div>
      <div className="grid gap-4 sm:grid-cols-3">
        <ColorField control={form.control} name="header_color" label={t("header_color")} />
        <ColorField control={form.control} name="text_color" label={t("text_color")} />
        <ColorField control={form.control} name="background_color" label={t("background_color")} />
      </div>
      {fields.isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : (
        <FieldsChecklist control={form.control} registry={registry} label={t("card_fields")} />
      )}
      <TextField control={form.control} name="signature_label" label={t("signature_label")} />
      <div className="grid gap-3 sm:grid-cols-2">
        <SwitchField control={form.control} name="show_photo" label={t("show_photo")} />
        <SwitchField control={form.control} name="show_logo" label={t("show_logo")} />
        <SwitchField
          control={form.control}
          name="show_barcode"
          label={t("show_barcode")}
          description={t("barcode_hint")}
        />
        <SwitchField control={form.control} name="is_active" label={t("active")} />
      </div>
      {template ? (
        <div className="grid gap-3 sm:grid-cols-3">
          {slots.map((s) => (
            <ImageSlot
              key={s.slot}
              label={s.label}
              url={s.url}
              disabled={!canEdit}
              pending={image.isPending}
              onUpload={(file) =>
                image.mutate(
                  { slot: s.slot, file },
                  { onSuccess: () => toast.success(t("image_saved")) },
                )
              }
              onRemove={() => image.mutate({ slot: s.slot, file: null })}
            />
          ))}
          <Button
            type="button"
            variant="outline"
            className="sm:col-span-3"
            onClick={() =>
              void idCardsApi
                .previewPdf(kind, template.id)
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
    </EntityFormSheet>
  );
}
