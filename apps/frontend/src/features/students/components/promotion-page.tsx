"use client";

import { ArrowRight, Loader2, Search } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useAcademicYearOptions } from "@/features/academic-years/api";
import { ClassSectionPicker } from "@/features/academics/components/pickers";
import { isApiError } from "@/lib/api-client";
import { usePermission } from "@/lib/permissions";

import { studentsApi, useStudentMutation } from "../api";
import type {
  PromotionAction,
  PromotionPreview,
  PromotionResult,
  PromotionScope,
} from "../schemas";

interface Choice {
  action: PromotionAction;
  roll_no: string;
  include: boolean;
}

function YearSelect({
  value,
  onChange,
  label,
}: {
  value: number | null;
  onChange: (id: number) => void;
  label: string;
}) {
  const years = useAcademicYearOptions();
  return (
    <div className="grid gap-1">
      <Label>{label}</Label>
      <Select value={value ? String(value) : ""} onValueChange={(v) => onChange(Number(v))}>
        <SelectTrigger className="w-full" aria-label={label}>
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {(years.data ?? []).map((y) => (
            <SelectItem key={y.id} value={String(y.id)}>
              {y.name}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

export function PromotionPage() {
  const t = useTranslations("students");
  const canPromote = usePermission("promote_student", "edit");
  const [fromYear, setFromYear] = useState<number | null>(null);
  const [toYear, setToYear] = useState<number | null>(null);
  const [fromCs, setFromCs] = useState<number | null>(null);
  const [toCs, setToCs] = useState<number | null>(null);
  const [preview, setPreview] = useState<PromotionPreview | null>(null);
  const [choices, setChoices] = useState<Record<number, Choice>>({});
  const [result, setResult] = useState<PromotionResult | null>(null);
  const [problems, setProblems] = useState<{ student_id: number; message: string }[]>([]);
  const scope: PromotionScope | null =
    fromYear && toYear && fromCs && toCs
      ? {
          from_academic_year_id: fromYear,
          to_academic_year_id: toYear,
          from_class_section_id: fromCs,
          to_class_section_id: toCs,
        }
      : null;
  const load = useStudentMutation(studentsApi.promotionPreview);
  const apply = useStudentMutation(studentsApi.promote);

  const runPreview = () => {
    if (!scope) return;
    setResult(null);
    setProblems([]);
    load.mutate(scope, {
      onSuccess: (p) => {
        setPreview(p);
        setChoices(
          Object.fromEntries(
            p.candidates.map((c) => [
              c.student_id,
              {
                action: c.suggested_action,
                roll_no: c.target_enrollment?.roll_no ?? "",
                include: !c.already_processed,
              },
            ]),
          ),
        );
      },
    });
  };

  const setChoice = (id: number, patch: Partial<Choice>) =>
    setChoices((prev) => {
      const current = prev[id] ?? { action: "promote", roll_no: "", include: false };
      return { ...prev, [id]: { ...current, ...patch } };
    });

  const selected = preview?.candidates.filter((c) => choices[c.student_id]?.include) ?? [];

  const runPromote = () => {
    if (!scope || selected.length === 0) return;
    setProblems([]);
    apply.mutate(
      {
        ...scope,
        students: selected.map((c) => {
          const choice = choices[c.student_id];
          return {
            student_id: c.student_id,
            action: choice?.action ?? c.suggested_action,
            roll_no: choice?.roll_no.trim() || null,
          };
        }),
      },
      {
        onSuccess: (r) => {
          setResult(r);
          toast.success(t("promotion_done", { applied: r.applied, unchanged: r.unchanged }));
          runPreview();
        },
        onError: (error) => {
          if (isApiError(error) && error.code === "promotion_conflict") {
            const details = error.details as {
              students?: { student_id: number; message: string }[];
            } | null;
            setProblems(details?.students ?? []);
          }
        },
      },
    );
  };

  const nameOf = (id: number) =>
    preview?.candidates.find((c) => c.student_id === id)?.full_name ?? String(id);

  return (
    <RequirePermission perm="promote_student:view">
      <PageHeader title={t("promote_title")} description={t("promote_description")} />
      <Card className="mb-4">
        <CardContent className="grid gap-4 md:grid-cols-[1fr_auto_1fr]">
          <div className="grid gap-3">
            <p className="text-sm font-semibold">{t("promote_from")}</p>
            <YearSelect value={fromYear} onChange={setFromYear} label={t("academic_year")} />
            <div className="grid gap-1">
              <Label>{t("class_section")}</Label>
              <ClassSectionPicker value={fromCs} onChange={setFromCs} />
            </div>
          </div>
          <ArrowRight
            className="hidden self-center text-muted-foreground md:block rtl:rotate-180"
            aria-hidden
          />
          <div className="grid gap-3">
            <p className="text-sm font-semibold">{t("promote_to")}</p>
            <YearSelect value={toYear} onChange={setToYear} label={t("academic_year")} />
            <div className="grid gap-1">
              <Label>{t("class_section")}</Label>
              <ClassSectionPicker value={toCs} onChange={setToCs} />
            </div>
          </div>
          <div className="md:col-span-3">
            <Button onClick={runPreview} disabled={!scope || fromYear === toYear || load.isPending}>
              {load.isPending ? (
                <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
              ) : (
                <Search data-icon="inline-start" aria-hidden />
              )}
              {t("preview")}
            </Button>
            {fromYear && fromYear === toYear ? (
              <p className="mt-2 text-sm text-destructive">{t("years_must_differ")}</p>
            ) : null}
          </div>
        </CardContent>
      </Card>

      {problems.length > 0 ? (
        <Alert variant="destructive" className="mb-4">
          <AlertTitle>{t("promotion_refused")}</AlertTitle>
          <AlertDescription>
            <ul className="list-disc ps-5">
              {problems.map((p) => (
                <li key={p.student_id}>
                  {nameOf(p.student_id)}: {p.message}
                </li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}
      {result ? (
        <Alert className="mb-4">
          <AlertTitle>
            {t("promotion_done", { applied: result.applied, unchanged: result.unchanged })}
          </AlertTitle>
        </Alert>
      ) : null}

      {preview ? (
        preview.candidates.length === 0 ? (
          <EmptyState title={t("no_candidates")} />
        ) : (
          <div className="space-y-3">
            <p className="text-sm text-muted-foreground">
              {preview.from_class_section} → {preview.to_class_section}
            </p>
            <Table aria-label={t("promote_title")}>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-10">
                    <span className="sr-only">{t("include")}</span>
                  </TableHead>
                  <TableHead>{t("admission_no")}</TableHead>
                  <TableHead>{t("name")}</TableHead>
                  <TableHead>{t("roll_no")}</TableHead>
                  <TableHead>{t("result")}</TableHead>
                  <TableHead>{t("new_roll_no")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {preview.candidates.map((c) => {
                  const choice = choices[c.student_id];
                  return (
                    <TableRow key={c.student_id}>
                      <TableCell>
                        <input
                          type="checkbox"
                          aria-label={t("select_student", { name: c.full_name })}
                          checked={choice?.include ?? false}
                          onChange={(e) => setChoice(c.student_id, { include: e.target.checked })}
                        />
                      </TableCell>
                      <TableCell>{c.admission_no}</TableCell>
                      <TableCell>
                        {c.full_name}{" "}
                        {c.already_processed ? (
                          <Badge variant="outline">
                            {c.target_enrollment
                              ? t("already_in", { label: c.target_enrollment.class_section_label })
                              : t(`enrollment_${c.enrollment_status}`)}
                          </Badge>
                        ) : null}
                      </TableCell>
                      <TableCell>{c.roll_no ?? "—"}</TableCell>
                      <TableCell>
                        <Select
                          value={choice?.action}
                          onValueChange={(v) =>
                            setChoice(c.student_id, { action: v as PromotionAction })
                          }
                        >
                          <SelectTrigger className="w-36" aria-label={t("result")}>
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="promote">{t("action_promote")}</SelectItem>
                            <SelectItem value="repeat">{t("action_repeat")}</SelectItem>
                            <SelectItem value="leave">{t("action_leave")}</SelectItem>
                          </SelectContent>
                        </Select>
                      </TableCell>
                      <TableCell>
                        <Input
                          className="w-24"
                          aria-label={t("new_roll_no")}
                          value={choice?.roll_no ?? ""}
                          disabled={choice?.action === "leave"}
                          maxLength={20}
                          onChange={(e) => setChoice(c.student_id, { roll_no: e.target.value })}
                        />
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
            {canPromote ? (
              <Button onClick={runPromote} disabled={selected.length === 0 || apply.isPending}>
                {apply.isPending ? (
                  <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
                ) : null}
                {t("apply_promotion", { count: selected.length })}
              </Button>
            ) : null}
          </div>
        )
      ) : null}
    </RequirePermission>
  );
}
