"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { EntityFormDialog, SwitchField, TextField, applyServerErrors } from "@/components/form";
import { isApiError } from "@/lib/api-client";

import { useResetUserPassword } from "../api";
import {
  resetPasswordFormSchema,
  type ResetPasswordFormValues,
  type UserAccount,
} from "../schemas";

const EMPTY: ResetPasswordFormValues = {
  new_password: "",
  confirm_password: "",
  must_change_password: true,
};

export function ResetPasswordDialog({
  user,
  onClose,
}: {
  user: UserAccount | null;
  onClose: () => void;
}) {
  const t = useTranslations("users");
  const tAuth = useTranslations("auth");
  const mutation = useResetUserPassword();
  const form = useForm<ResetPasswordFormValues>({
    resolver: zodResolver(resetPasswordFormSchema),
    defaultValues: EMPTY,
  });

  useEffect(() => {
    if (user) form.reset(EMPTY);
  }, [user, form]);

  return (
    <EntityFormDialog
      open={user !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("reset_password_title", { name: user?.full_name ?? "" })}
      description={t("reset_password_description")}
      form={form}
      pending={mutation.isPending}
      submitLabel={t("reset_password")}
      onSubmit={(values) =>
        user &&
        mutation.mutate(
          {
            id: user.id,
            body: {
              new_password: values.new_password,
              must_change_password: values.must_change_password,
            },
          },
          {
            onSuccess: () => {
              toast.success(t("password_reset_done"));
              onClose();
            },
            onError: (error) => {
              // weak_password → details.password: [problems]
              if (isApiError(error) && error.code === "weak_password") {
                form.setError("new_password", { type: "server", message: error.message });
                return;
              }
              applyServerErrors(error, form.setError, ["new_password"]);
            },
          },
        )
      }
    >
      <TextField
        control={form.control}
        name="new_password"
        type="password"
        label={tAuth("new_password")}
        description={tAuth("password_hint")}
        autoComplete="new-password"
        required
      />
      <TextField
        control={form.control}
        name="confirm_password"
        type="password"
        label={tAuth("confirm_password")}
        autoComplete="new-password"
        required
      />
      <SwitchField
        control={form.control}
        name="must_change_password"
        label={t("must_change_password")}
        description={t("must_change_password_hint")}
      />
    </EntityFormDialog>
  );
}
