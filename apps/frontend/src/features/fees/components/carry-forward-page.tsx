"use client";

import { ArrowRight } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useAcademicYearOptions } from "@/features/academic-years/api";
import { usePermission } from "@/lib/permissions";

import { feesApi, useFeesMutation } from "../api";
import type { CarryForwardPreview, CarryForwardRequest } from "../schemas";
import { ClassSectionFilter, FilterSelect } from "./filters";

export function CarryForwardPage() {
  const t = useTranslations("fees");
  const years = useAcademicYearOptions();
  const canCarry = usePermission("fees_carry_forward", "edit");
  const [fromYear, setFromYear] = useState<number | undefined>();
  const [toYear, setToYear] = useState<number | undefined>();
  const [classSectionId, setClassSectionId] = useState<number | undefined>();
  const [dueDate, setDueDate] = useState<string | null>(null);
  const [preview, setPreview] = useState<CarryForwardPreview | null>(null);
  const previewMutation = useFeesMutation(feesApi.previewCarryForward);
  const carry = useFeesMutation(feesApi.carryForward);

  const request = (): CarryForwardRequest | null =>
    fromYear && toYear
      ? {
          from_academic_year_id: fromYear,
          to_academic_year_id: toYear,
          class_section_id: classSectionId ?? null,
          due_date: dueDate,
        }
      : null;
  const yearOptions = (years.data ?? []).map((y) => ({ value: String(y.id), label: y.name }));
  const reset = () => setPreview(null);

  return (
    <RequirePermission perm="fees_carry_forward:view">
      <PageHeader title={t("carry.title")} description={t("carry.description")} />
      <Card className="mb-4">
        <CardContent className="flex flex-wrap items-end gap-3 pt-6">
          <div className="space-y-2">
            <Label>{t("carry.from_year")}</Label>
            <FilterSelect
              label={t("carry.from_year")}
              allLabel={t("carry.choose_year")}
              value={fromYear ? String(fromYear) : undefined}
              onChange={(v) => {
                setFromYear(v ? Number(v) : undefined);
                reset();
              }}
              options={yearOptions}
            />
          </div>
          <ArrowRight className="mb-2 size-4 rtl:rotate-180" aria-hidden />
          <div className="space-y-2">
            <Label>{t("carry.to_year")}</Label>
            <FilterSelect
              label={t("carry.to_year")}
              allLabel={t("carry.choose_year")}
              value={toYear ? String(toYear) : undefined}
              onChange={(v) => {
                setToYear(v ? Number(v) : undefined);
                reset();
              }}
              options={yearOptions}
            />
          </div>
          <div className="space-y-2">
            <Label>{t("class_section")}</Label>
            <ClassSectionFilter
              value={classSectionId}
              onChange={(v) => {
                setClassSectionId(v);
                reset();
              }}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="carry-due">{t("due_date")}</Label>
            <DatePicker id="carry-due" value={dueDate} onChange={setDueDate} />
          </div>
          <Button
            variant="outline"
            disabled={!request() || previewMutation.isPending}
            onClick={() => {
              const body = request();
              if (body) previewMutation.mutate(body, { onSuccess: setPreview });
            }}
          >
            {t("carry.preview")}
          </Button>
        </CardContent>
      </Card>
      {previewMutation.error ? <ErrorState error={previewMutation.error} /> : null}
      {preview ? (
        preview.rows.length === 0 ? (
          <EmptyState title={t("carry.no_students")} />
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm">
                {t("carry.summary", { count: preview.carriable })}{" "}
                <Money value={preview.total_balance} className="font-semibold" />
              </p>
              <Button
                disabled={!canCarry || preview.carriable === 0 || carry.isPending}
                onClick={() => {
                  const body = request();
                  if (!body) return;
                  carry.mutate(body, {
                    onSuccess: (r) => {
                      toast.success(t("carry.done", { created: r.created, skipped: r.skipped }));
                      previewMutation.mutate(body, { onSuccess: setPreview });
                    },
                  });
                }}
              >
                {t("carry.submit", { count: preview.carriable })}
              </Button>
            </div>
            <Table aria-label={t("carry.title")}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("student")}</TableHead>
                  <TableHead>{t("carry.from_class")}</TableHead>
                  <TableHead>{t("carry.to_class")}</TableHead>
                  <TableHead className="text-end">{t("balance")}</TableHead>
                  <TableHead>{t("status")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {preview.rows.map((r) => (
                  <TableRow key={r.student_id}>
                    <TableCell>
                      {r.full_name}{" "}
                      <span className="text-muted-foreground">({r.admission_no})</span>
                    </TableCell>
                    <TableCell>{r.from_class_section_label ?? "—"}</TableCell>
                    <TableCell>{r.to_class_section_label ?? "—"}</TableCell>
                    <TableCell className="text-end">
                      <Money value={r.balance} />
                    </TableCell>
                    <TableCell>
                      {r.can_carry ? (
                        <StatusBadge status="ready" label={t("carry.ready")} />
                      ) : (
                        <StatusBadge
                          status="skipped"
                          label={t(`carry.reasons.${r.reason ?? "no_balance"}`)}
                        />
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )
      ) : null}
    </RequirePermission>
  );
}
