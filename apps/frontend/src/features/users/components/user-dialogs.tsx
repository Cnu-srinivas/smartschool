"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import {
  AsyncSelectField,
  EntityFormDialog,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";

import { useCreateUser, useUpdateUser } from "../api";
import {
  changeRoleFormSchema,
  createUserFormSchema,
  type ChangeRoleFormValues,
  type CreateUserFormValues,
  type RoleOptionItem,
  type UserAccount,
} from "../schemas";

const ROLE_ENDPOINT = "/roles/options";
const toRoleOption = (role: RoleOptionItem) => ({ value: role.id, label: role.name });

const EMPTY: CreateUserFormValues = {
  username: "",
  email: "",
  password: "",
  confirm_password: "",
  role_id: null,
  must_change_password: true,
};

/** Create a staff login account (POST /users, user_account:add). */
export function CreateUserDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("users");
  const mutation = useCreateUser();
  const form = useForm<CreateUserFormValues>({
    resolver: zodResolver(createUserFormSchema),
    defaultValues: EMPTY,
  });
  useEffect(() => {
    if (open) form.reset(EMPTY);
  }, [open, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("create_title")}
      description={t("create_description")}
      form={form}
      pending={mutation.isPending}
      submitLabel={t("create")}
      onSubmit={(values) => {
        if (values.role_id === null) {
          form.setError("role_id", { message: "required" });
          return;
        }
        mutation.mutate(
          {
            username: values.username,
            email: values.email.trim() || null,
            password: values.password,
            role_id: values.role_id,
            must_change_password: values.must_change_password,
          },
          {
            onSuccess: () => {
              toast.success(t("created"));
              onOpenChange(false);
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, ["username", "email", "password", "role_id"]),
          },
        );
      }}
    >
      <TextField
        control={form.control}
        name="username"
        label={t("username")}
        autoComplete="off"
        required
      />
      <TextField control={form.control} name="email" label={t("email")} type="email" />
      <AsyncSelectField<CreateUserFormValues, "role_id", RoleOptionItem>
        control={form.control}
        name="role_id"
        label={t("role")}
        endpoint={ROLE_ENDPOINT}
        params={{ active_only: true }}
        toOption={toRoleOption}
        required
      />
      <TextField
        control={form.control}
        name="password"
        label={t("password")}
        type="password"
        autoComplete="new-password"
        required
      />
      <TextField
        control={form.control}
        name="confirm_password"
        label={t("confirm_password")}
        type="password"
        autoComplete="new-password"
        required
      />
      <SwitchField
        control={form.control}
        name="must_change_password"
        label={t("must_change_password")}
      />
    </EntityFormDialog>
  );
}

/** Change a staff account's role (PATCH /users/{id}, user_account:edit). */
export function ChangeRoleDialog({
  user,
  onClose,
}: {
  user: UserAccount | null;
  onClose: () => void;
}) {
  const t = useTranslations("users");
  const mutation = useUpdateUser();
  const form = useForm<ChangeRoleFormValues>({
    resolver: zodResolver(changeRoleFormSchema),
    defaultValues: { role_id: null },
  });
  useEffect(() => {
    if (user) form.reset({ role_id: user.role?.id ?? null });
  }, [user, form]);

  return (
    <EntityFormDialog
      open={user !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("change_role_title", { name: user?.full_name ?? "" })}
      form={form}
      pending={mutation.isPending}
      onSubmit={(values) => {
        if (!user) return;
        if (values.role_id === null) {
          form.setError("role_id", { message: "required" });
          return;
        }
        mutation.mutate(
          { id: user.id, body: { role_id: values.role_id } },
          {
            onSuccess: () => {
              toast.success(t("role_changed"));
              onClose();
            },
            onError: (error) => applyServerErrors(error, form.setError, ["role_id"]),
          },
        );
      }}
    >
      <AsyncSelectField<ChangeRoleFormValues, "role_id", RoleOptionItem>
        control={form.control}
        name="role_id"
        label={t("role")}
        endpoint={ROLE_ENDPOINT}
        params={{ active_only: true }}
        toOption={toRoleOption}
        initialOption={user?.role ? { value: user.role.id, label: user.role.name } : null}
        required
      />
    </EntityFormDialog>
  );
}
