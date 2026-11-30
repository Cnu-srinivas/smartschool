"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { format } from "date-fns";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import {
  AsyncSelectField,
  CheckboxField,
  DateField,
  EntityFormDialog,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import type { Role } from "@/features/roles/schemas";

import { hrApi, useStaffMutation } from "../api";
import {
  accountFormSchema,
  disableFormSchema,
  type AccountFormValues,
  type DisableFormValues,
  type Staff,
} from "../schemas";

interface DialogProps {
  staff: Staff;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function DisableStaffDialog({ staff, open, onOpenChange }: DialogProps) {
  const t = useTranslations("hr");
  const mutation = useStaffMutation((body: DisableFormValues) =>
    hrApi.disableStaff(staff.id, body),
  );
  const form = useForm<DisableFormValues>({
    resolver: zodResolver(disableFormSchema),
    defaultValues: { reason: "", effective_date: "" },
  });
  useEffect(() => {
    if (open) form.reset({ reason: "", effective_date: format(new Date(), "yyyy-MM-dd") });
  }, [open, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("disable_title", { name: staff.full_name })}
      description={t("disable_description")}
      form={form}
      pending={mutation.isPending}
      submitLabel={t("disable")}
      onSubmit={(values) =>
        mutation.mutate(values, {
          onSuccess: () => {
            toast.success(t("disabled"));
            onOpenChange(false);
          },
          onError: (error) => applyServerErrors(error, form.setError, ["reason", "effective_date"]),
        })
      }
    >
      <DateField
        control={form.control}
        name="effective_date"
        label={t("effective_date")}
        required
      />
      <TextareaField control={form.control} name="reason" label={t("reason")} required />
    </EntityFormDialog>
  );
}

export function LoginAccountDialog({ staff, open, onOpenChange }: DialogProps) {
  const t = useTranslations("hr");
  const mutation = useStaffMutation((values: AccountFormValues) =>
    hrApi.createAccount(staff.id, {
      username: values.username,
      password: values.password,
      role_id: values.role_id ?? 0,
      must_change_password: values.must_change_password,
    }),
  );
  const form = useForm<AccountFormValues>({
    resolver: zodResolver(accountFormSchema),
    defaultValues: { username: "", password: "", role_id: null, must_change_password: true },
  });
  useEffect(() => {
    if (open) {
      form.reset({
        username: staff.email ?? staff.employee_id.toLowerCase(),
        password: "",
        role_id: null,
        must_change_password: true,
      });
    }
  }, [open, staff, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("create_login")}
      description={t("create_login_description")}
      form={form}
      pending={mutation.isPending}
      onSubmit={(values) =>
        mutation.mutate(values, {
          onSuccess: () => {
            toast.success(t("login_created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, ["username", "password", "role_id"]),
        })
      }
    >
      <TextField
        control={form.control}
        name="username"
        label={t("username")}
        required
        dir="ltr"
        autoComplete="off"
      />
      <TextField
        control={form.control}
        name="password"
        label={t("password")}
        type="password"
        required
        autoComplete="new-password"
      />
      <AsyncSelectField<AccountFormValues, "role_id", Role>
        control={form.control}
        name="role_id"
        label={t("role")}
        description={t("role_hint")}
        required
        endpoint="/roles"
        toOption={(role) => ({ value: role.id, label: role.name })}
        placeholder={t("choose_role")}
      />
      <CheckboxField
        control={form.control}
        name="must_change_password"
        label={t("must_change_password")}
      />
    </EntityFormDialog>
  );
}
