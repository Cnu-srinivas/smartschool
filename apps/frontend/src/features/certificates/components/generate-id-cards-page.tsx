"use client";

import { useMutation } from "@tanstack/react-query";
import { IdCard, Loader2, Search } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { useDebouncedValue } from "@/lib/use-debounced-value";

import { idCardsApi, useIdCardTemplates, useStaffCardOptions } from "../api";
import type { IdCardKind, StaffCardOption } from "../schemas";
import {
  MAX_SELECTION,
  SelectionSummary,
  SelectionTable,
  StudentSelector,
} from "./student-selector";

export function StaffSelector({
  selected,
  onChange,
}: {
  selected: number[];
  onChange: (ids: number[]) => void;
}) {
  const t = useTranslations("certificates");
  const [search, setSearch] = useState("");
  const q = useDebouncedValue(search.trim(), 300);
  const query = useStaffCardOptions({ q: q || undefined, size: MAX_SELECTION });
  return (
    <div className="space-y-3">
      <InputGroup className="sm:w-72">
        <InputGroupAddon>
          <Search aria-hidden />
        </InputGroupAddon>
        <InputGroupInput
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t("search_staff")}
          aria-label={t("search_staff")}
        />
      </InputGroup>
      <SelectionSummary count={selected.length} onClear={() => onChange([])} />
      {query.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState title={t("no_staff")} />
      ) : (
        <SelectionTable<StaffCardOption>
          rows={query.data.items}
          selected={selected}
          onChange={onChange}
          label={t("staff")}
          columns={[
            { header: t("employee_id"), cell: (s) => s.employee_id },
            {
              header: t("name"),
              cell: (s) => (
                <span className="flex items-center gap-2">
                  {s.full_name}
                  {s.is_active ? null : <StatusBadge status="inactive" />}
                </span>
              ),
            },
            { header: t("designation"), cell: (s) => s.designation ?? "-" },
            { header: t("department"), cell: (s) => s.department ?? "-" },
          ]}
        />
      )}
    </div>
  );
}

export function GenerateIdCardsPage({ kind }: { kind: IdCardKind }) {
  const t = useTranslations("certificates");
  const templates = useIdCardTemplates(kind, { is_active: true, size: 200, sort: "name" });
  const [templateId, setTemplateId] = useState<number | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const generate = useMutation({
    mutationFn: () =>
      kind === "student"
        ? idCardsApi.generateStudents(templateId ?? 0, selected)
        : idCardsApi.generateStaff(templateId ?? 0, selected),
  });

  return (
    <RequirePermission
      perm={kind === "student" ? "generate_id_card:view" : "generate_staff_id_card:view"}
    >
      <PageHeader
        title={t(kind === "student" ? "generate_student_cards" : "generate_staff_cards")}
        description={t("generate_cards_description")}
      />
      {templates.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : templates.error ? (
        <ErrorState error={templates.error} onRetry={() => void templates.refetch()} />
      ) : templates.data.items.length === 0 ? (
        <EmptyState icon={IdCard} title={t("no_active_card_templates")} />
      ) : (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-base">{t("card_options")}</CardTitle>
            </CardHeader>
            <CardContent className="max-w-sm space-y-1">
              <Label htmlFor="card-template">{t("template")}</Label>
              <Select
                value={templateId ? String(templateId) : ""}
                onValueChange={(value) => setTemplateId(Number(value))}
              >
                <SelectTrigger id="card-template" className="w-full">
                  <SelectValue placeholder={t("choose_template")} />
                </SelectTrigger>
                <SelectContent>
                  {templates.data.items.map((tpl) => (
                    <SelectItem key={tpl.id} value={String(tpl.id)}>
                      {tpl.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">
                {kind === "student" ? t("students") : t("staff")}
              </CardTitle>
            </CardHeader>
            <CardContent>
              {kind === "student" ? (
                <StudentSelector selected={selected} onChange={setSelected} />
              ) : (
                <StaffSelector selected={selected} onChange={setSelected} />
              )}
            </CardContent>
          </Card>
          <Button
            disabled={!templateId || selected.length === 0 || generate.isPending}
            onClick={() =>
              generate.mutate(undefined, {
                onSuccess: () => toast.success(t("cards_generated", { count: selected.length })),
              })
            }
          >
            {generate.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <IdCard aria-hidden />
            )}
            {t("print_cards", { count: selected.length })}
          </Button>
        </div>
      )}
    </RequirePermission>
  );
}
