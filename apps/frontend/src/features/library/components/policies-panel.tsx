"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { MoneyField, NumberField, TextField, applyServerErrors } from "@/components/form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermission } from "@/lib/permissions";

import { libraryApi, useLibraryMutation, usePolicies } from "../api";
import { policyFormSchema, type Policy, type PolicyFormValues } from "../schemas";

export function policyToForm(policy: Policy): PolicyFormValues {
  return {
    max_books: policy.max_books,
    loan_days: policy.loan_days,
    max_renewals: policy.max_renewals,
    fine_per_day: policy.fine_per_day,
    max_fine: policy.max_fine ?? "",
    card_prefix: policy.card_prefix,
  };
}

export function policyBody(values: PolicyFormValues): Record<string, unknown> {
  return {
    ...values,
    card_prefix: values.card_prefix.trim(),
    max_fine: values.max_fine === "" ? null : values.max_fine,
  };
}

/** Borrowing rules per member type: limits, loan period, renewals and fines. */
export function PoliciesPanel() {
  const t = useTranslations("library");
  const query = usePolicies();
  if (query.isPending)
    return (
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-80 w-full" />
        <Skeleton className="h-80 w-full" />
      </div>
    );
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">{t("policies.description")}</p>
      <div className="grid gap-4 lg:grid-cols-2">
        {query.data.map((policy) => (
          <PolicyForm key={policy.member_type} policy={policy} />
        ))}
      </div>
    </div>
  );
}

export function PolicyForm({ policy }: { policy: Policy }) {
  const t = useTranslations("library");
  const canEdit = usePermission("book_issue_return", "edit");
  const form = useForm<PolicyFormValues>({
    resolver: zodResolver(policyFormSchema),
    defaultValues: policyToForm(policy),
  });
  useEffect(() => {
    form.reset(policyToForm(policy));
  }, [policy, form]);
  const save = useLibraryMutation((body: Record<string, unknown>) =>
    libraryApi.updatePolicy(policy.member_type, body),
  );
  const disabled = !canEdit || save.isPending;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          {t(`policies.title_${policy.member_type}`)}
          {policy.is_default ? <Badge variant="secondary">{t("policies.defaults")}</Badge> : null}
        </CardTitle>
        <CardDescription>{t(`policies.hint_${policy.member_type}`)}</CardDescription>
      </CardHeader>
      <CardContent>
        <Form {...form}>
          <form
            noValidate
            className="grid gap-4 sm:grid-cols-2"
            onSubmit={form.handleSubmit((values) =>
              save.mutate(policyBody(values), {
                onSuccess: () => toast.success(t("policies.saved")),
                onError: (error) =>
                  applyServerErrors(error, form.setError, [
                    "max_books",
                    "loan_days",
                    "max_renewals",
                    "fine_per_day",
                    "max_fine",
                    "card_prefix",
                  ]),
              }),
            )}
          >
            <NumberField
              control={form.control}
              name="max_books"
              label={t("policies.max_books")}
              disabled={disabled}
              min={0}
              required
            />
            <NumberField
              control={form.control}
              name="loan_days"
              label={t("policies.loan_days")}
              disabled={disabled}
              min={1}
              required
            />
            <NumberField
              control={form.control}
              name="max_renewals"
              label={t("policies.max_renewals")}
              disabled={disabled}
              min={0}
              required
            />
            <TextField
              control={form.control}
              name="card_prefix"
              label={t("policies.card_prefix")}
              disabled={disabled}
              required
              dir="ltr"
            />
            <MoneyField
              control={form.control}
              name="fine_per_day"
              label={t("policies.fine_per_day")}
              description={t("policies.fine_per_day_hint")}
              disabled={disabled}
              required
            />
            <MoneyField
              control={form.control}
              name="max_fine"
              label={t("policies.max_fine")}
              description={t("policies.max_fine_hint")}
              disabled={disabled}
            />
            {canEdit ? (
              <div className="flex justify-end sm:col-span-2">
                <Button type="submit" disabled={save.isPending}>
                  {save.isPending ? (
                    <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
                  ) : null}
                  {t("policies.save")}
                </Button>
              </div>
            ) : null}
          </form>
        </Form>
      </CardContent>
    </Card>
  );
}
