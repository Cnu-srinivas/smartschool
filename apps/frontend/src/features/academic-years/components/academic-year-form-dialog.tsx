"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import {
  DateField,
  EntityFormDialog,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";

import { useCreateAcademicYear, useUpdateAcademicYear } from "../api";
import { academicYearFormSchema, type AcademicYear, type AcademicYearFormValues } from "../schemas";

const EMPTY: AcademicYearFormValues = { name: "", start_date: "", end_date: "", is_active: true };

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** null = create. */
  year: AcademicYear | null;
}

export function AcademicYearFormDialog({ open, onOpenChange, year }: Props) {
  const t = useTranslations("academicYears");
  const create = useCreateAcademicYear();
  const update = useUpdateAcademicYear();
  const form = useForm<AcademicYearFormValues>({
    resolver: zodResolver(academicYearFormSchema),
    defaultValues: EMPTY,
  });

  useEffect(() => {
    if (open) {
      form.reset(
        year
          ? {
              name: year.name,
              start_date: year.start_date,
              end_date: year.end_date,
              is_active: year.is_active,
            }
          : EMPTY,
      );
    }
  }, [open, year, form]);

  const handlers = {
    onSuccess: () => {
      toast.success(year ? t("updated") : t("created"));
      onOpenChange(false);
    },
    onError: (error: unknown) => {
      applyServerErrors(error, form.setError, ["name", "start_date", "end_date", "is_active"]);
    },
  };

  const onSubmit = (values: AcademicYearFormValues) => {
    if (year) update.mutate({ id: year.id, body: values }, handlers);
    else create.mutate(values, handlers);
  };

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={year ? t("edit_title") : t("create_title")}
      form={form}
      onSubmit={onSubmit}
      pending={create.isPending || update.isPending}
    >
      <TextField
        control={form.control}
        name="name"
        label={t("name")}
        description={t("name_hint")}
        required
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="start_date" label={t("start_date")} required />
        <DateField control={form.control} name="end_date" label={t("end_date")} required />
      </div>
      <SwitchField
        control={form.control}
        name="is_active"
        label={t("active")}
        description={t("active_hint")}
        disabled={year?.is_current}
      />
    </EntityFormDialog>
  );
}
