"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useFieldArray, useForm } from "react-hook-form";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { MoneyField, SelectField, TextField, applyServerErrors } from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermission } from "@/lib/permissions";

import { hrApi, usePayrollMutation, useSalaryStructure } from "../api";
import { salaryStructureFormSchema, type SalaryStructureFormValues } from "../schemas";

/** Basic salary + earning/deduction lines. Amounts are computed by the server at payroll time. */
export function SalaryStructureEditor({ staffId }: { staffId: number }) {
  const t = useTranslations("hr");
  const query = useSalaryStructure(staffId);
  const canEdit = usePermission("staff_payroll", "edit");
  const save = usePayrollMutation((body: SalaryStructureFormValues) =>
    hrApi.setStructure(staffId, body),
  );
  const form = useForm<SalaryStructureFormValues>({
    resolver: zodResolver(salaryStructureFormSchema),
    defaultValues: { basic_salary: "0.00", components: [] },
  });
  const lines = useFieldArray({ control: form.control, name: "components" });

  useEffect(() => {
    if (query.data) {
      form.reset({
        basic_salary: query.data.basic_salary,
        components: query.data.components.map((c) => ({
          name: c.name,
          kind: c.kind,
          calc_type: c.calc_type,
          value: c.value,
        })),
      });
    }
  }, [query.data, form]);

  if (query.isPending) return <Skeleton className="h-40 w-full" />;
  if (query.error) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;

  const kindOptions = [
    { value: "earning", label: t("earning") },
    { value: "deduction", label: t("deduction") },
  ];
  const calcOptions = [
    { value: "fixed", label: t("calc_fixed") },
    { value: "percent_of_basic", label: t("calc_percent_of_basic") },
  ];

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{t("salary_structure")}</CardTitle>
      </CardHeader>
      <CardContent>
        <Form {...form}>
          <form
            className="space-y-4"
            noValidate
            onSubmit={form.handleSubmit((values) =>
              save.mutate(values, {
                onSuccess: () => toast.success(t("saved")),
                onError: (error) => applyServerErrors(error, form.setError, ["basic_salary"]),
              }),
            )}
          >
            <fieldset disabled={!canEdit} className="space-y-4">
              <MoneyField
                control={form.control}
                name="basic_salary"
                label={t("basic_salary")}
                required
                className="max-w-xs"
              />
              {lines.fields.map((field, index) => (
                <div
                  key={field.id}
                  className="grid items-end gap-2 sm:grid-cols-[2fr_1fr_1.5fr_1fr_auto]"
                >
                  <TextField
                    control={form.control}
                    name={`components.${index}.name`}
                    label={t("component_name")}
                    required
                  />
                  <SelectField
                    control={form.control}
                    name={`components.${index}.kind`}
                    label={t("kind")}
                    options={kindOptions}
                  />
                  <SelectField
                    control={form.control}
                    name={`components.${index}.calc_type`}
                    label={t("calculation")}
                    options={calcOptions}
                  />
                  <TextField
                    control={form.control}
                    name={`components.${index}.value`}
                    label={t("value")}
                    inputMode="decimal"
                    dir="ltr"
                  />
                  {canEdit ? (
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      aria-label={t("remove")}
                      onClick={() => lines.remove(index)}
                    >
                      <Trash2 className="size-4" aria-hidden />
                    </Button>
                  ) : null}
                </div>
              ))}
            </fieldset>
            {canEdit ? (
              <div className="flex flex-wrap justify-between gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    lines.append({ name: "", kind: "earning", calc_type: "fixed", value: "0.00" })
                  }
                >
                  <Plus className="size-4" aria-hidden />
                  {t("add_component")}
                </Button>
                <Button type="submit" disabled={save.isPending}>
                  {t("save")}
                </Button>
              </div>
            ) : null}
          </form>
        </Form>
      </CardContent>
    </Card>
  );
}
