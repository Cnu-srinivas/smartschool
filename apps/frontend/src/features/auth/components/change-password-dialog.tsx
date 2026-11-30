"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { EntityFormDialog, TextField } from "@/components/form";
import { isApiError } from "@/lib/api-client";
import { useAuth } from "@/lib/auth/auth-provider";

import { useChangePassword } from "../api";
import { changePasswordSchema, type ChangePasswordInput } from "../schemas";

const EMPTY: ChangePasswordInput = { current_password: "", new_password: "", confirm_password: "" };

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Forced after an admin reset (me.must_change_password): cannot be dismissed. */
  forced?: boolean;
}

export function ChangePasswordDialog({ open, onOpenChange, forced = false }: Props) {
  const t = useTranslations("auth");
  const tErrors = useTranslations("errors");
  const { applySession } = useAuth();
  const mutation = useChangePassword();
  const form = useForm<ChangePasswordInput>({
    resolver: zodResolver(changePasswordSchema),
    defaultValues: EMPTY,
  });

  useEffect(() => {
    if (open) form.reset(EMPTY);
  }, [open, form]);

  const onSubmit = (values: ChangePasswordInput) =>
    mutation.mutate(values, {
      onSuccess: (session) => {
        // The backend rotates the session: adopt the new access token + user.
        applySession(session);
        toast.success(t("password_changed"));
        onOpenChange(false);
      },
      onError: (error) => {
        if (!isApiError(error)) return void toast.error(tErrors("generic"));
        if (error.code === "invalid_password") {
          form.setError("current_password", {
            type: "server",
            message: t("current_password_wrong"),
          });
        } else if (error.code === "weak_password" || error.status === 422) {
          form.setError("new_password", { type: "server", message: error.message });
        } else {
          toast.error(error.message);
        }
      },
    });

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("change_password")}
      description={
        forced ? t("must_change_password_description") : t("change_password_description")
      }
      form={form}
      onSubmit={onSubmit}
      pending={mutation.isPending}
      submitLabel={t("change_password")}
      dismissible={!forced}
    >
      <TextField
        control={form.control}
        name="current_password"
        type="password"
        label={t("current_password")}
        autoComplete="current-password"
        required
      />
      <TextField
        control={form.control}
        name="new_password"
        type="password"
        label={t("new_password")}
        description={t("password_hint")}
        autoComplete="new-password"
        required
      />
      <TextField
        control={form.control}
        name="confirm_password"
        type="password"
        label={t("confirm_password")}
        autoComplete="new-password"
        required
      />
    </EntityFormDialog>
  );
}

/** Rendered by the admin and portal shells: blocks the UI until a flagged password is changed. */
export function ForcedPasswordChange() {
  const { me } = useAuth();
  const mustChange = Boolean(me?.must_change_password);
  return <ChangePasswordDialog open={mustChange} onOpenChange={() => undefined} forced />;
}
