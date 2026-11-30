"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { KeyRound, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { TextField } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { useChangePassword } from "@/features/auth/api";
import { changePasswordSchema, type ChangePasswordInput } from "@/features/auth/schemas";
import { isApiError } from "@/lib/api-client";
import { useAuth, useMe } from "@/lib/auth/auth-provider";

const EMPTY: ChangePasswordInput = { current_password: "", new_password: "", confirm_password: "" };

function ChangePasswordCard() {
  const t = useTranslations("auth");
  const tPortal = useTranslations("portal.account");
  const tErrors = useTranslations("errors");
  const { applySession } = useAuth();
  const mutation = useChangePassword();
  const form = useForm<ChangePasswordInput>({
    resolver: zodResolver(changePasswordSchema),
    defaultValues: EMPTY,
  });

  const onSubmit = (values: ChangePasswordInput) =>
    mutation.mutate(values, {
      onSuccess: (session) => {
        // The backend rotates the session (other sessions are revoked): adopt the new one.
        applySession(session);
        form.reset(EMPTY);
        toast.success(t("password_changed"));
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
    <Card className="max-w-xl">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <KeyRound className="size-4" aria-hidden />
          {t("change_password")}
        </CardTitle>
        <CardDescription>{tPortal("password_description")}</CardDescription>
      </CardHeader>
      <CardContent>
        <Form {...form}>
          <form
            noValidate
            aria-label={t("change_password")}
            onSubmit={form.handleSubmit(onSubmit)}
            className="space-y-4"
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
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending ? <Loader2 className="animate-spin" aria-hidden /> : null}
              {t("change_password")}
            </Button>
          </form>
        </Form>
      </CardContent>
    </Card>
  );
}

export function PortalAccountPage() {
  const t = useTranslations("portal");
  const tShell = useTranslations("shell");
  const me = useMe();
  return (
    <div className="space-y-4">
      <PageHeader title={t("nav.account")} description={t("account.description")} />
      <Card className="max-w-xl">
        <CardContent>
          <dl className="grid gap-3 sm:grid-cols-2">
            <div>
              <dt className="text-xs text-muted-foreground">{t("account.username")}</dt>
              <dd className="text-sm font-medium">{me.username}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">{t("account.email")}</dt>
              <dd className="text-sm">{me.email ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">{t("account.name")}</dt>
              <dd className="text-sm">{me.full_name}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">{t("account.type")}</dt>
              <dd className="text-sm">{tShell(`user_type_${me.user_type}`)}</dd>
            </div>
          </dl>
        </CardContent>
      </Card>
      <ChangePasswordCard />
    </div>
  );
}
