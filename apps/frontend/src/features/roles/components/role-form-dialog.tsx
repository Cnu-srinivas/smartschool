"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import {
  EntityFormDialog,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";

import { useCreateRole, useUpdateRole } from "../api";
import { roleFormSchema, type Role, type RoleFormValues } from "../schemas";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  role: Role | null;
  onCreated?: (role: Role) => void;
}

export function RoleFormDialog({ open, onOpenChange, role, onCreated }: Props) {
  const t = useTranslations("roles");
  const create = useCreateRole();
  const update = useUpdateRole();
  const form = useForm<RoleFormValues>({
    resolver: zodResolver(roleFormSchema),
    defaultValues: { name: "", description: "", is_active: true },
  });

  useEffect(() => {
    if (open) {
      form.reset({
        name: role?.name ?? "",
        description: role?.description ?? "",
        is_active: role?.is_active ?? true,
      });
    }
  }, [open, role, form]);

  const onError = (error: unknown) => {
    applyServerErrors(error, form.setError, ["name", "description"]);
  };

  const onSubmit = (values: RoleFormValues) => {
    const description = values.description || null;
    if (role) {
      update.mutate(
        {
          id: role.id,
          body: role.is_system
            ? { description, is_active: values.is_active }
            : { name: values.name, description, is_active: values.is_active },
        },
        {
          onSuccess: () => {
            toast.success(t("updated"));
            onOpenChange(false);
          },
          onError,
        },
      );
    } else {
      create.mutate(
        { name: values.name, description },
        {
          onSuccess: (created) => {
            toast.success(t("created"));
            onOpenChange(false);
            onCreated?.(created);
          },
          onError,
        },
      );
    }
  };

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={role ? t("edit_title") : t("create_title")}
      description={role ? undefined : t("create_description")}
      form={form}
      onSubmit={onSubmit}
      pending={create.isPending || update.isPending}
    >
      <TextField
        control={form.control}
        name="name"
        label={t("name")}
        required
        disabled={role?.is_system}
      />
      <TextareaField control={form.control} name="description" label={t("role_description")} />
      {role ? (
        <SwitchField
          control={form.control}
          name="is_active"
          label={t("active")}
          description={t("active_hint")}
        />
      ) : null}
    </EntityFormDialog>
  );
}
