"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useForm } from "react-hook-form";

import { TextField } from "@/components/form";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Form } from "@/components/ui/form";
import { isApiError } from "@/lib/api-client";

import { useForgotPassword } from "../api";
import { forgotPasswordSchema, type ForgotPasswordInput } from "../schemas";

export function ForgotPasswordForm() {
  const t = useTranslations("auth");
  const tErrors = useTranslations("errors");
  const mutation = useForgotPassword();
  const form = useForm<ForgotPasswordInput>({
    resolver: zodResolver(forgotPasswordSchema),
    defaultValues: { email_or_username: "" },
  });

  if (mutation.isSuccess) {
    // Same message whether or not the account exists (no user enumeration).
    return (
      <div className="grid gap-4">
        <Alert role="status">
          <CheckCircle2 aria-hidden />
          <AlertDescription>{t("reset_link_sent")}</AlertDescription>
        </Alert>
        <Button asChild variant="outline">
          <Link href="/login">{t("back_to_login")}</Link>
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
              {isApiError(mutation.error) && mutation.error.code === "rate_limited"
                ? t("too_many_attempts")
                : tErrors("generic")}
            </AlertDescription>
          </Alert>
        ) : null}
        <TextField
          control={form.control}
          name="email_or_username"
          label={t("email_or_username")}
          autoComplete="username"
          required
        />
        <Button type="submit" disabled={mutation.isPending}>
          {mutation.isPending ? (
            <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
          ) : null}
          {t("send_reset_link")}
        </Button>
        <Link
          href="/login"
          className="text-center text-sm text-primary underline-offset-4 hover:underline"
        >
          {t("back_to_login")}
        </Link>
      </form>
    </Form>
  );
}
