"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useForm } from "react-hook-form";

import { TextField } from "@/components/form";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Form } from "@/components/ui/form";
import { isApiError } from "@/lib/api-client";

import { useResetPassword } from "../api";
import { resetPasswordSchema, type ResetPasswordInput } from "../schemas";

export function ResetPasswordForm() {
  const t = useTranslations("auth");
  const tErrors = useTranslations("errors");
  const token = useSearchParams().get("token") ?? "";
  const mutation = useResetPassword();
  const form = useForm<ResetPasswordInput>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: { token, new_password: "", confirm_password: "" },
  });

  if (!token) {
    return (
      <div className="grid gap-4">
        <Alert variant="destructive" role="alert">
          <AlertDescription>{t("reset_token_missing")}</AlertDescription>
        </Alert>
        <Button asChild variant="outline">
          <Link href="/forgot-password">{t("request_new_link")}</Link>
        </Button>
      </div>
    );
  }

  if (mutation.isSuccess) {
    return (
      <div className="grid gap-4">
        <Alert role="status">
          <CheckCircle2 aria-hidden />
          <AlertDescription>{t("password_reset_done")}</AlertDescription>
        </Alert>
        <Button asChild>
          <Link href="/login">{t("sign_in")}</Link>
        </Button>
      </div>
    );
  }

  return (
    <Form {...form}>
      <form
        onSubmit={form.handleSubmit((values) => mutation.mutate(values))}
        noValidate
        className="grid gap-4"
      >
        {mutation.isError ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>
              {isApiError(mutation.error) && mutation.error.code === "invalid_reset_token"
                ? t("reset_token_invalid")
                : isApiError(mutation.error)
                  ? mutation.error.message
                  : tErrors("generic")}
            </AlertDescription>
          </Alert>
        ) : null}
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
        <Button type="submit" disabled={mutation.isPending}>
          {mutation.isPending ? (
            <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
          ) : null}
          {t("reset_password")}
        </Button>
      </form>
    </Form>
  );
}
