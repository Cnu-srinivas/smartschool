"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileBadge, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";

import { certificateKeys, certificatesApi, useCertificateTemplates } from "../api";
import { StudentSelector } from "./student-selector";

export function GenerateCertificatePage() {
  const t = useTranslations("certificates");
  const qc = useQueryClient();
  const templates = useCertificateTemplates({ is_active: true, size: 200, sort: "name" });
  const [templateId, setTemplateId] = useState<number | null>(null);
  const [issuedOn, setIssuedOn] = useState<string | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const generate = useMutation({
    mutationFn: () =>
      certificatesApi.generate({
        template_id: templateId ?? 0,
        student_ids: selected,
        issued_on: issuedOn,
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: certificateKeys.all }),
  });

  return (
    <RequirePermission perm="generate_certificate:view">
      <PageHeader title={t("generate_title")} description={t("generate_description")} />
      {templates.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : templates.error ? (
        <ErrorState error={templates.error} onRetry={() => void templates.refetch()} />
      ) : templates.data.items.length === 0 ? (
        <EmptyState icon={FileBadge} title={t("no_active_templates")} />
      ) : (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">{t("certificate_options")}</CardTitle>
            </CardHeader>
            <CardContent className="grid gap-4 sm:grid-cols-2">
              <div className="space-y-1">
                <Label htmlFor="gen-template">{t("template")}</Label>
                <Select
                  value={templateId ? String(templateId) : ""}
                  onValueChange={(value) => setTemplateId(Number(value))}
                >
                  <SelectTrigger id="gen-template" className="w-full">
                    <SelectValue placeholder={t("choose_template")} />
                  </SelectTrigger>
                  <SelectContent>
                    {templates.data.items.map((tpl) => (
                      <SelectItem key={tpl.id} value={String(tpl.id)}>
                        {tpl.name} ({tpl.serial_prefix})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div className="space-y-1">
                <Label>{t("issue_date")}</Label>
                <DatePicker value={issuedOn} onChange={setIssuedOn} clearable />
                <p className="text-xs text-muted-foreground">{t("issue_date_hint")}</p>
              </div>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">{t("students")}</CardTitle>
            </CardHeader>
            <CardContent>
              <StudentSelector selected={selected} onChange={setSelected} />
            </CardContent>
          </Card>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              disabled={!templateId || selected.length === 0 || generate.isPending}
              onClick={() =>
                generate.mutate(undefined, {
                  onSuccess: () => {
                    toast.success(t("certificates_generated", { count: selected.length }));
                    setSelected([]);
                  },
                })
              }
            >
              {generate.isPending ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <FileBadge aria-hidden />
              )}
              {t("generate_count", { count: selected.length })}
            </Button>
            <p className="text-sm text-muted-foreground">{t("generate_records_hint")}</p>
          </div>
        </div>
      )}
    </RequirePermission>
  );
}
