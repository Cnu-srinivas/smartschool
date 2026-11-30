"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";

import { TextField } from "@/components/form";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Form } from "@/components/ui/form";
import { isApiError } from "@/lib/api-client";
import { safeNextPath, useAuth } from "@/lib/auth/auth-provider";

import { loginSchema, type LoginInput } from "../schemas";

export function LoginForm() {
  const t = useTranslations("auth");
  const tErrors = useTranslations("errors");
  const router = useRouter();
  const searchParams = useSearchParams();
  const { login, status, me } = useAuth();
  const [formError, setFormError] = useState<string | null>(null);
  // Set once the form itself navigates, so the "already signed in" effect does not
  // start a second, competing navigation.
  const redirecting = useRef(false);

  const form = useForm<LoginInput>({
    resolver: zodResolver(loginSchema),
    defaultValues: { username: "", password: "" },
  });

  // Already signed in (e.g. back button): go home.
  useEffect(() => {
    if (status === "authenticated" && me && !redirecting.current) {
      redirecting.current = true;
      router.replace(safeNextPath(searchParams.get("next"), me.user_type));
    }
  }, [status, me, router, searchParams]);

  const onSubmit = async (values: LoginInput) => {
    setFormError(null);
    try {
      redirecting.current = true;
      const user = await login(values);
      router.replace(safeNextPath(searchParams.get("next"), user.user_type));
    } catch (error) {
      redirecting.current = false;
      if (isApiError(error)) {
        if (error.status === 401 || error.code === "invalid_credentials")
          setFormError(t("invalid_credentials"));
        else if (error.status === 429 || error.code === "rate_limited")
          setFormError(t("too_many_attempts"));
        else if (error.code === "account_disabled") setFormError(t("account_disabled"));
        else if (error.code === "portal_disabled") setFormError(t("portal_disabled"));
        else if (error.code === "network_error") setFormError(tErrors("network"));
        else setFormError(error.message);
      } else {
        setFormError(tErrors("generic"));
      }
    }
  };

  const pending = form.formState.isSubmitting;

  return (
    <Form {...form}>
      <form
        onSubmit={form.handleSubmit(onSubmit)}
        noValidate
        className="grid gap-4"
        aria-label={t("login_title")}
      >
        {formError ? (
          <Alert variant="destructive" role="alert">
            <AlertCircle aria-hidden />
            <AlertDescription>{formError}</AlertDescription>
          </Alert>
        ) : null}
        <TextField
          control={form.control}
          name="username"
          label={t("username")}
          autoComplete="username"
          required
        />
        <TextField
          control={form.control}
          name="password"
          type="password"
          label={t("password")}
          autoComplete="current-password"
          required
        />
        <div className="flex justify-end">
          <Link
            href="/forgot-password"
            className="text-sm text-primary underline-offset-4 hover:underline"
          >
            {t("forgot_password_link")}
          </Link>
        </div>
        <Button type="submit" className="w-full" size="lg" disabled={pending}>
          {pending ? (
            <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
          ) : null}
          {t("sign_in")}
        </Button>
      </form>
    </Form>
  );
}
