"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";

import { EntityFormDialog, NumberField, TextField, applyServerErrors } from "@/components/form";

import { renameFormSchema, type RenameFormValues } from "../schemas";

/** Rename / reorder a lesson or a topic. */
export function RenameDialog({
  open,
  title,
  initial,
  pending,
  onOpenChange,
  onSubmit,
}: {
  open: boolean;
  title: string;
  initial: { name: string; sort_order: number } | null;
  pending: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (values: RenameFormValues, onError: (error: unknown) => void) => void;
}) {
  const t = useTranslations("lessonPlan");
  const form = useForm<RenameFormValues>({
    resolver: zodResolver(renameFormSchema),
    defaultValues: { name: "", sort_order: null },
  });
  useEffect(() => {
    if (open && initial) form.reset({ name: initial.name, sort_order: initial.sort_order });
  }, [open, initial, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={title}
      form={form}
      pending={pending}
      onSubmit={(values) =>
        onSubmit(values, (error) => applyServerErrors(error, form.setError, ["name"]))
      }
    >
      <TextField control={form.control} name="name" label={t("name")} required />
      <NumberField
        control={form.control}
        name="sort_order"
        label={t("sort_order")}
        description={t("sort_order_hint")}
        min={0}
      />
    </EntityFormDialog>
  );
}
