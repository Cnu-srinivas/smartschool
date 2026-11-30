"use client";

import { useTranslations } from "next-intl";
import { useId, type ReactNode } from "react";

import { DateText } from "@/components/date-text";
import { DatePicker, RequiredMark } from "@/components/form";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";

import { useActiveCustomFields } from "../api";
import {
  formatCustomValue,
  isEmptyValue,
  type CustomFieldDefinition,
  type CustomFieldEntity,
  type CustomFieldType,
  type CustomValues,
} from "../schemas";

const NONE = "__none__";
const INPUT_TYPES: Partial<Record<CustomFieldType, string>> = {
  text: "text",
  url: "url",
  email: "email",
  phone: "tel",
};
const LTR_TYPES: readonly CustomFieldType[] = ["url", "email", "phone", "number"];

export interface CustomFieldInputProps {
  definition: Pick<
    CustomFieldDefinition,
    "key" | "label" | "field_type" | "options" | "is_required" | "help_text"
  > & { validation?: CustomFieldDefinition["validation"] };
  value: unknown;
  onChange: (value: unknown) => void;
  error?: string;
  disabled?: boolean;
}

/** One dynamic input for a custom-field definition (controlled; values are JSON-ready). */
export function CustomFieldInput({
  definition: d,
  value,
  onChange,
  error,
  disabled,
}: CustomFieldInputProps) {
  const t = useTranslations("customFields");
  const id = useId();
  const describedBy = [d.help_text ? `${id}-help` : null, error ? `${id}-error` : null]
    .filter(Boolean)
    .join(" ");
  const common = {
    id,
    disabled,
    "aria-invalid": error ? true : undefined,
    "aria-describedby": describedBy || undefined,
    "aria-required": d.is_required || undefined,
  };

  let control: ReactNode;
  switch (d.field_type) {
    case "textarea":
      control = (
        <Textarea
          {...common}
          value={typeof value === "string" ? value : ""}
          maxLength={d.validation?.max_length ?? 2000}
          onChange={(e) => onChange(e.target.value)}
        />
      );
      break;
    case "number":
      control = (
        <Input
          {...common}
          type="number"
          inputMode="decimal"
          dir="ltr"
          min={d.validation?.min_value}
          max={d.validation?.max_value}
          value={typeof value === "number" || typeof value === "string" ? String(value) : ""}
          onChange={(e) => onChange(e.target.value === "" ? null : Number(e.target.value))}
        />
      );
      break;
    case "date":
      control = (
        <DatePicker
          id={id}
          disabled={disabled}
          value={typeof value === "string" ? value : null}
          onChange={(v) => onChange(v)}
          aria-invalid={error ? true : undefined}
          aria-describedby={describedBy || undefined}
        />
      );
      break;
    case "select":
      control = (
        <Select
          disabled={disabled}
          value={typeof value === "string" && value ? value : NONE}
          onValueChange={(v) => onChange(v === NONE ? null : v)}
        >
          <SelectTrigger
            id={id}
            className="w-full"
            aria-invalid={error ? true : undefined}
            aria-describedby={describedBy || undefined}
            aria-required={d.is_required || undefined}
          >
            <SelectValue placeholder={t("choose")} />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={NONE}>{t("not_set")}</SelectItem>
            {d.options.map((o) => (
              <SelectItem key={o} value={o}>
                {o}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      );
      break;
    case "multiselect": {
      const selected = Array.isArray(value) ? value.map(String) : [];
      control = (
        <div
          role="group"
          aria-labelledby={`${id}-label`}
          aria-describedby={describedBy || undefined}
          className="flex flex-wrap gap-x-4 gap-y-2 rounded-md border p-2"
        >
          {d.options.map((o) => {
            const optionId = `${id}-${o}`;
            return (
              <div key={o} className="flex items-center gap-2">
                <Checkbox
                  id={optionId}
                  disabled={disabled}
                  checked={selected.includes(o)}
                  onCheckedChange={(checked) =>
                    onChange(
                      checked === true
                        ? d.options.filter((x) => x === o || selected.includes(x))
                        : selected.filter((x) => x !== o),
                    )
                  }
                />
                <Label htmlFor={optionId} className="font-normal">
                  {o}
                </Label>
              </div>
            );
          })}
        </div>
      );
      break;
    }
    case "checkbox":
      return (
        <div className="space-y-1">
          <div className="flex items-center gap-2 pt-6">
            <Checkbox
              id={id}
              disabled={disabled}
              checked={value === true}
              aria-describedby={describedBy || undefined}
              onCheckedChange={(checked) => onChange(checked === true)}
            />
            <Label htmlFor={id}>
              {d.label}
              {d.is_required ? <RequiredMark /> : null}
            </Label>
          </div>
          <FieldHints id={id} help={d.help_text} error={error} />
        </div>
      );
    case "text":
    case "url":
    case "email":
    case "phone":
      control = (
        <Input
          {...common}
          type={INPUT_TYPES[d.field_type] ?? "text"}
          dir={LTR_TYPES.includes(d.field_type) ? "ltr" : undefined}
          maxLength={d.validation?.max_length ?? 255}
          value={typeof value === "string" ? value : ""}
          onChange={(e) => onChange(e.target.value)}
        />
      );
  }

  return (
    <div className="space-y-2">
      <Label htmlFor={id} id={`${id}-label`}>
        {d.label}
        {d.is_required ? <RequiredMark /> : null}
      </Label>
      {control}
      <FieldHints id={id} help={d.help_text} error={error} />
    </div>
  );
}

function FieldHints({ id, help, error }: { id: string; help?: string | null; error?: string }) {
  return (
    <>
      {help ? (
        <p id={`${id}-help`} className="text-sm text-muted-foreground">
          {help}
        </p>
      ) : null}
      {error ? (
        <p id={`${id}-error`} className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </>
  );
}

/**
 * The active custom fields of an entity as a card of inputs. Renders nothing when the
 * entity has no custom fields. ``values`` is the whole stored dict: keys that have no
 * active definition are left untouched.
 */
export function CustomFieldsSection({
  entity,
  values,
  onChange,
  errors = {},
  title,
}: {
  entity: CustomFieldEntity;
  values: CustomValues;
  onChange: (values: CustomValues) => void;
  errors?: Record<string, string>;
  title?: string;
}) {
  const t = useTranslations("customFields");
  const query = useActiveCustomFields(entity);
  if (query.isPending) return <Skeleton className="h-24 w-full" />;
  // A missing permission or a failed lookup must not block the profile form.
  if (query.isError || !query.data?.length) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title ?? t("section_title")}</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {query.data.map((d) => (
          <div key={d.key} className={d.field_type === "textarea" ? "sm:col-span-2" : undefined}>
            <CustomFieldInput
              definition={d}
              value={values[d.key]}
              error={errors[d.key]}
              onChange={(v) => onChange({ ...values, [d.key]: v })}
            />
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

/** Stored values with their labels (definitions first, then undeclared keys as-is). */
export function useCustomFieldDisplay(
  entity: CustomFieldEntity,
  values: CustomValues | null | undefined,
): { key: string; label: string; value: ReactNode }[] {
  const t = useTranslations("common");
  const query = useActiveCustomFields(entity);
  const stored = values ?? {};
  const defs = query.data ?? [];
  const known = new Set(defs.map((d) => d.key));
  const render = (type: CustomFieldType | null, value: unknown): ReactNode =>
    type === "date" && typeof value === "string" ? (
      <DateText value={value} />
    ) : (
      formatCustomValue(value, t("yes"), t("no"))
    );
  return [
    ...defs
      .filter((d) => !isEmptyValue(stored[d.key]))
      .map((d) => ({ key: d.key, label: d.label, value: render(d.field_type, stored[d.key]) })),
    ...Object.entries(stored)
      .filter(([key, value]) => !known.has(key) && !isEmptyValue(value))
      .map(([key, value]) => ({ key, label: key, value: render(null, value) })),
  ];
}
