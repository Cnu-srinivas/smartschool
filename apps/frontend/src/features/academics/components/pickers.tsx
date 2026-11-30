"use client";

import { useTranslations } from "next-intl";
import type { FieldPath, FieldValues } from "react-hook-form";

import {
  AsyncCombobox,
  AsyncSelectField,
  FieldShell,
  type BaseFieldProps,
} from "@/components/form";
import { Checkbox } from "@/components/ui/checkbox";
import { FormControl, FormField } from "@/components/ui/form";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";

import type { ClassSectionOption, StaffOption } from "../schemas";

const toClassSection = (cs: ClassSectionOption) => ({ value: cs.id, label: cs.label });
const toStaff = (s: StaffOption) => ({
  value: s.id,
  label: s.full_name,
  description: s.employee_id,
});

interface PickerProps {
  value: number | null;
  onChange: (value: number | null) => void;
  placeholder?: string;
  initialLabel?: string | null;
  disabled?: boolean;
  "aria-label"?: string;
}

/** Searchable class-section filter (any staff user may list class-sections). */
export function ClassSectionPicker({
  value,
  onChange,
  placeholder,
  initialLabel,
  ...rest
}: PickerProps) {
  const t = useTranslations("academics");
  return (
    <AsyncCombobox<ClassSectionOption>
      endpoint="/class-sections"
      toOption={toClassSection}
      value={value}
      onChange={(v) => onChange(typeof v === "number" ? v : null)}
      initialOption={value && initialLabel ? { value, label: initialLabel } : null}
      placeholder={placeholder ?? t("pick_class_section")}
      aria-label={rest["aria-label"] ?? t("class_section")}
      disabled={rest.disabled}
    />
  );
}

export function StaffPicker({ value, onChange, placeholder, initialLabel, ...rest }: PickerProps) {
  const t = useTranslations("academics");
  return (
    <AsyncCombobox<StaffOption>
      endpoint="/academics/staff-options"
      toOption={toStaff}
      value={value}
      onChange={(v) => onChange(typeof v === "number" ? v : null)}
      initialOption={value && initialLabel ? { value, label: initialLabel } : null}
      placeholder={placeholder ?? t("pick_teacher")}
      aria-label={rest["aria-label"] ?? t("teacher")}
      disabled={rest.disabled}
    />
  );
}

export function ClassSectionField<T extends FieldValues, N extends FieldPath<T>>(
  props: BaseFieldProps<T, N> & { initialOption?: { value: number; label: string } | null },
) {
  const t = useTranslations("academics");
  const { initialOption, ...rest } = props;
  return (
    <AsyncSelectField<T, N, ClassSectionOption>
      {...rest}
      endpoint="/class-sections"
      toOption={toClassSection}
      params={{ is_active: true }}
      placeholder={t("pick_class_section")}
      initialOption={initialOption ?? null}
    />
  );
}

export function StaffField<T extends FieldValues, N extends FieldPath<T>>(
  props: BaseFieldProps<T, N>,
) {
  const t = useTranslations("academics");
  return (
    <AsyncSelectField<T, N, StaffOption>
      {...props}
      endpoint="/academics/staff-options"
      toOption={toStaff}
      placeholder={t("pick_teacher")}
    />
  );
}

interface CheckboxListFieldProps<
  T extends FieldValues,
  N extends FieldPath<T>,
> extends BaseFieldProps<T, N> {
  options: readonly { value: number; label: string }[] | undefined;
  loading?: boolean;
  emptyLabel?: string;
}

/** Multi-select as a checkbox grid; stores `number[]`. */
export function CheckboxListField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  disabled,
  className,
  options,
  loading,
  emptyLabel,
}: CheckboxListFieldProps<T, N>) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => {
        const selected = new Set<number>((field.value as number[] | undefined) ?? []);
        const toggle = (id: number, on: boolean) => {
          const next = new Set(selected);
          if (on) next.add(id);
          else next.delete(id);
          field.onChange([...next]);
        };
        return (
          <FieldShell
            label={label}
            description={description}
            required={required}
            className={className}
          >
            <FormControl>
              <div
                role="group"
                className="grid max-h-56 gap-2 overflow-y-auto rounded-md border p-3 sm:grid-cols-2"
              >
                {loading ? (
                  <Skeleton className="h-5 w-40" />
                ) : options && options.length > 0 ? (
                  options.map((option) => {
                    const id = `${name}-${option.value}`;
                    return (
                      <div key={option.value} className="flex items-center gap-2">
                        <Checkbox
                          id={id}
                          checked={selected.has(option.value)}
                          disabled={disabled}
                          onCheckedChange={(on) => toggle(option.value, on === true)}
                        />
                        <Label htmlFor={id} className="font-normal">
                          {option.label}
                        </Label>
                      </div>
                    );
                  })
                ) : (
                  <p className="text-sm text-muted-foreground">{emptyLabel}</p>
                )}
              </div>
            </FormControl>
          </FieldShell>
        );
      }}
    />
  );
}
