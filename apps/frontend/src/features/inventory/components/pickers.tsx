"use client";

import { useTranslations } from "next-intl";
import type { FieldPath, FieldValues, Control } from "react-hook-form";

import { AsyncSelectField, SelectField, type AsyncOption } from "@/components/form";

import type { ItemOption, LookupOption, RecipientOption, RecipientType } from "../schemas";

export function itemOption(item: ItemOption): AsyncOption {
  return {
    value: item.id,
    label: item.name,
    description: `${item.category_name} · ${item.available} ${item.unit}`,
  };
}

/** Searchable item picker; with `storeId` the description shows that store's stock. */
export function ItemPickerField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  storeId,
  inStockOnly,
  disabled,
}: {
  control: Control<T>;
  name: N;
  storeId?: number | null;
  inStockOnly?: boolean;
  disabled?: boolean;
}) {
  const t = useTranslations("inventory");
  return (
    <AsyncSelectField<T, N, ItemOption>
      control={control}
      name={name}
      label={t("fields.item")}
      required
      disabled={disabled}
      endpoint="/inventory/item-options"
      params={{ store_id: storeId ?? undefined, in_stock_only: inStockOnly || undefined }}
      toOption={itemOption}
      placeholder={t("pickers.item_placeholder")}
    />
  );
}

export function LookupSelectField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  label,
  options,
  required,
  disabled,
  description,
}: {
  control: Control<T>;
  name: N;
  label: string;
  options: LookupOption[];
  required?: boolean;
  disabled?: boolean;
  description?: string;
}) {
  return (
    <SelectField
      control={control}
      name={name}
      label={label}
      required={required}
      disabled={disabled}
      description={description}
      numeric
      options={options.map((o) => ({
        value: String(o.id),
        label: o.code ? `${o.name} (${o.code})` : o.name,
      }))}
    />
  );
}

export function RecipientPickerField<T extends FieldValues, N extends FieldPath<T>>({
  control,
  name,
  kind,
}: {
  control: Control<T>;
  name: N;
  kind: RecipientType;
}) {
  const t = useTranslations("inventory");
  return (
    <AsyncSelectField<T, N, RecipientOption>
      key={kind}
      control={control}
      name={name}
      label={t(`recipient_types.${kind}`)}
      required
      endpoint="/inventory/recipients"
      params={{ kind }}
      toOption={(o) => ({ value: o.id, label: o.label, description: o.description ?? undefined })}
      placeholder={t("pickers.recipient_placeholder")}
    />
  );
}
