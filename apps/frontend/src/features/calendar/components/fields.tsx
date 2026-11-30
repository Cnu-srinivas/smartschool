"use client";

import { useQuery } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useTranslations } from "next-intl";
import type { FieldPath, FieldValues } from "react-hook-form";

import { FieldShell, type BaseFieldProps } from "@/components/form";
import { Checkbox } from "@/components/ui/checkbox";
import { FormControl, FormField } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";
import { cn } from "@/lib/utils";

import { COLOR_SWATCHES, type CalendarRef, type ClassSectionRef } from "../schemas";

/** Colour swatches + a native colour input; stores "#rrggbb". */
export function ColorField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  className,
}: BaseFieldProps<T, N>) {
  const t = useTranslations("calendar");
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => (
        <FieldShell label={label} description={description} className={className}>
          <div
            className="flex flex-wrap items-center gap-2"
            role="radiogroup"
            aria-label={String(label)}
          >
            {COLOR_SWATCHES.map((swatch) => {
              const selected = String(field.value).toLowerCase() === swatch;
              return (
                <button
                  key={swatch}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  aria-label={t("color_swatch", { color: swatch })}
                  onClick={() => field.onChange(swatch)}
                  className={cn(
                    "flex size-7 items-center justify-center rounded-full border-2 border-transparent",
                    selected && "border-foreground",
                  )}
                  style={{ backgroundColor: swatch }}
                >
                  {selected ? <Check className="size-4 text-white" aria-hidden /> : null}
                </button>
              );
            })}
            <FormControl>
              <Input
                type="color"
                className="h-8 w-12 cursor-pointer p-1"
                aria-label={t("custom_color")}
                value={String(field.value ?? "#2563eb")}
                onChange={(event) => field.onChange(event.target.value)}
                onBlur={field.onBlur}
              />
            </FormControl>
          </div>
        </FieldShell>
      )}
    />
  );
}

interface Option {
  id: number;
  label: string;
}

function useAllOptions<TItem>(endpoint: string, map: (item: TItem) => Option, enabled: boolean) {
  return useQuery({
    queryKey: ["calendar-options", endpoint],
    queryFn: async () => {
      const page = await api.get<Page<TItem>>(endpoint, { query: { page: 1, size: 200 } });
      return page.items.map(map);
    },
    enabled,
    staleTime: 60_000,
  });
}

/** Multi-select checkbox grid storing `number[]`. */
function CheckboxListField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  description,
  required,
  className,
  options,
  loading,
  emptyLabel,
}: BaseFieldProps<T, N> & {
  options: Option[] | undefined;
  loading: boolean;
  emptyLabel: string;
}) {
  return (
    <FormField
      control={control}
      name={name}
      render={({ field }) => {
        const value = (field.value as number[] | undefined) ?? [];
        return (
          <FieldShell
            label={label}
            description={description}
            required={required}
            className={className}
          >
            {loading ? (
              <Skeleton className="h-20 w-full" />
            ) : !options || options.length === 0 ? (
              <p className="text-sm text-muted-foreground">{emptyLabel}</p>
            ) : (
              <div className="grid max-h-48 gap-2 overflow-y-auto rounded-md border p-3 sm:grid-cols-2">
                {options.map((option) => {
                  const id = `${String(name)}-${option.id}`;
                  return (
                    <div key={option.id} className="flex items-center gap-2">
                      <Checkbox
                        id={id}
                        checked={value.includes(option.id)}
                        onCheckedChange={(checked) =>
                          field.onChange(
                            checked === true
                              ? [...value, option.id]
                              : value.filter((v) => v !== option.id),
                          )
                        }
                      />
                      <Label htmlFor={id} className="font-normal">
                        {option.label}
                      </Label>
                    </div>
                  );
                })}
              </div>
            )}
          </FieldShell>
        );
      }}
    />
  );
}

export function ClassSectionsField<T extends FieldValues, N extends FieldPath<T>>(
  props: BaseFieldProps<T, N> & { enabled?: boolean },
) {
  const t = useTranslations("calendar");
  const query = useAllOptions<ClassSectionRef>(
    "/calendar/options/class-sections",
    (cs) => ({ id: cs.id, label: cs.label }),
    props.enabled ?? true,
  );
  return (
    <CheckboxListField
      {...props}
      options={query.data}
      loading={query.isPending}
      emptyLabel={t("no_class_sections")}
    />
  );
}

export function RolesField<T extends FieldValues, N extends FieldPath<T>>(
  props: BaseFieldProps<T, N> & { enabled?: boolean },
) {
  const t = useTranslations("calendar");
  const query = useAllOptions<CalendarRef>(
    "/calendar/options/roles",
    (role) => ({ id: role.id, label: role.name }),
    props.enabled ?? true,
  );
  return (
    <CheckboxListField
      {...props}
      options={query.data}
      loading={query.isPending}
      emptyLabel={t("no_roles")}
    />
  );
}
