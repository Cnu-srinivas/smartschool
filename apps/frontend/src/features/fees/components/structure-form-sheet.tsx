"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo } from "react";
import { useFieldArray, useForm, useWatch, type Control } from "react-hook-form";
import { toast } from "sonner";

import {
  DateField,
  EntityFormSheet,
  MoneyField,
  NumberField,
  SelectField,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { Money } from "@/components/money";
import { Button } from "@/components/ui/button";

import {
  feesApi,
  useClassSectionOptions,
  useFeeGroupOptions,
  useFeeTypeOptions,
  useFeesMutation,
} from "../api";
import { addMoney } from "../money";
import {
  fineFromForm,
  fineToForm,
  structureFormSchema,
  type FeeStructure,
  type StructureFormValues,
} from "../schemas";

const EMPTY_FINE = fineToForm({ kind: "none" });
const EMPTY: StructureFormValues = {
  fee_group_id: 0,
  target: "class_section",
  class_id: null,
  class_section_id: null,
  is_active: true,
  lines: [{ fee_type_id: 0, amount: "", due_date: "", fine: EMPTY_FINE }],
};

function toForm(s: FeeStructure): StructureFormValues {
  return {
    fee_group_id: s.fee_group_id,
    target: s.class_id ? "class" : "class_section",
    class_id: s.class_id,
    class_section_id: s.class_section_id,
    is_active: s.is_active,
    lines: s.lines.map((l) => ({
      fee_type_id: l.fee_type_id,
      amount: l.amount,
      due_date: l.due_date,
      fine: fineToForm(l.fine_rule),
    })),
  };
}

export function StructureFormSheet({
  open,
  onOpenChange,
  structure,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  structure: FeeStructure | null;
}) {
  const t = useTranslations("fees");
  const groups = useFeeGroupOptions();
  const types = useFeeTypeOptions();
  const sections = useClassSectionOptions();
  const form = useForm<StructureFormValues>({
    resolver: zodResolver(structureFormSchema),
    defaultValues: EMPTY,
  });
  const lines = useFieldArray({ control: form.control, name: "lines" });
  const target = useWatch({ control: form.control, name: "target" });
  const watchedLines = useWatch({ control: form.control, name: "lines" });
  const save = useFeesMutation((values: StructureFormValues) => {
    const body = {
      is_active: values.is_active,
      lines: values.lines.map((l) => ({
        fee_type_id: l.fee_type_id,
        amount: l.amount,
        due_date: l.due_date,
        fine_rule: fineFromForm(l.fine),
      })),
    };
    return structure
      ? feesApi.updateStructure(structure.id, body)
      : feesApi.createStructure({
          ...body,
          fee_group_id: values.fee_group_id,
          class_id: values.target === "class" ? values.class_id : null,
          class_section_id: values.target === "class_section" ? values.class_section_id : null,
        });
  });

  useEffect(() => {
    if (open) form.reset(structure ? toForm(structure) : EMPTY);
  }, [open, structure, form]);

  const classOptions = useMemo(() => {
    const seen = new Map<number, string>();
    for (const cs of sections.data ?? []) seen.set(cs.class_id, cs.class_name);
    return [...seen].map(([id, name]) => ({ value: String(id), label: name }));
  }, [sections.data]);
  const total = addMoney(...(watchedLines ?? []).map((l) => l.amount));

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={structure ? t("structures.edit_title") : t("structures.create_title")}
      description={structure ? t("structures.edit_hint") : undefined}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(structure ? t("saved") : t("created"));
            onOpenChange(false);
          },
          onError: (error) => applyServerErrors(error, form.setError, ["fee_group_id", "lines"]),
        })
      }
    >
      <SelectField
        control={form.control}
        name="fee_group_id"
        label={t("fee_group")}
        numeric
        required
        disabled={Boolean(structure)}
        options={(groups.data?.items ?? []).map((g) => ({ value: String(g.id), label: g.name }))}
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="target"
          label={t("structures.applies_to")}
          disabled={Boolean(structure)}
          options={[
            { value: "class_section", label: t("class_section") },
            { value: "class", label: t("structures.whole_class") },
          ]}
        />
        {target === "class" ? (
          <SelectField
            control={form.control}
            name="class_id"
            label={t("class")}
            numeric
            required
            disabled={Boolean(structure)}
            options={classOptions}
          />
        ) : (
          <SelectField
            control={form.control}
            name="class_section_id"
            label={t("class_section")}
            numeric
            required
            disabled={Boolean(structure)}
            options={(sections.data ?? []).map((cs) => ({ value: String(cs.id), label: cs.label }))}
          />
        )}
      </div>
      <SwitchField control={form.control} name="is_active" label={t("active")} />
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="font-medium">{t("structures.lines")}</h3>
          <span className="text-sm text-muted-foreground">
            {t("total")}: <Money value={total} />
          </span>
        </div>
        {lines.fields.map((field, index) => (
          <div key={field.id} className="space-y-3 rounded-lg border p-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <SelectField
                control={form.control}
                name={`lines.${index}.fee_type_id`}
                label={t("fee_type")}
                numeric
                required
                options={(types.data?.items ?? []).map((ft) => ({
                  value: String(ft.id),
                  label: `${ft.name} (${ft.code})`,
                }))}
              />
              <MoneyField
                control={form.control}
                name={`lines.${index}.amount`}
                label={t("amount")}
                required
              />
              <DateField
                control={form.control}
                name={`lines.${index}.due_date`}
                label={t("due_date")}
                required
              />
            </div>
            <FineRuleEditor control={form.control} index={index} />
            <div className="flex justify-end">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => lines.remove(index)}
                disabled={lines.fields.length === 1}
              >
                <Trash2 data-icon="inline-start" aria-hidden />
                {t("structures.remove_line")}
              </Button>
            </div>
          </div>
        ))}
        <Button
          type="button"
          variant="outline"
          onClick={() =>
            lines.append({ fee_type_id: 0, amount: "", due_date: "", fine: EMPTY_FINE })
          }
        >
          <Plus data-icon="inline-start" aria-hidden />
          {t("structures.add_line")}
        </Button>
      </div>
    </EntityFormSheet>
  );
}

function FineRuleEditor({
  control,
  index,
}: {
  control: Control<StructureFormValues>;
  index: number;
}) {
  const t = useTranslations("fees");
  const kind = useWatch({ control, name: `lines.${index}.fine.kind` });
  return (
    <div className="grid gap-3 sm:grid-cols-4">
      <SelectField
        control={control}
        name={`lines.${index}.fine.kind`}
        label={t("fine.rule")}
        options={(["none", "fixed", "percentage", "per_day"] as const).map((k) => ({
          value: k,
          label: t(`fine.${k}`),
        }))}
      />
      {kind === "fixed" || kind === "per_day" ? (
        <MoneyField
          control={control}
          name={`lines.${index}.fine.amount`}
          label={kind === "per_day" ? t("fine.per_day_amount") : t("fine.amount")}
          required
        />
      ) : null}
      {kind === "percentage" ? (
        <TextField
          control={control}
          name={`lines.${index}.fine.percent`}
          label={t("fine.percent")}
          inputMode="decimal"
          dir="ltr"
          required
        />
      ) : null}
      {kind === "per_day" ? (
        <MoneyField control={control} name={`lines.${index}.fine.cap`} label={t("fine.cap")} />
      ) : null}
      {kind !== "none" ? (
        <NumberField
          control={control}
          name={`lines.${index}.fine.grace_days`}
          label={t("fine.grace_days")}
          min={0}
          max={365}
        />
      ) : null}
    </div>
  );
}
