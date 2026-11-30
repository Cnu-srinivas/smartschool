"use client";

import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { usePermission } from "@/lib/permissions";

import { useDivisionMutations, useDivisions } from "../api";
import type { DivisionInput } from "../schemas";

const PERCENT_RE = /^\d{1,3}(\.\d{1,2})?$/;
const EMPTY: DivisionInput = { name: "", min_percent: "", max_percent: "" };

export function MarkDivisionsPage() {
  const t = useTranslations("exams");
  const tCommon = useTranslations("common");
  const query = useDivisions();
  const { save, remove } = useDivisionMutations();
  const canAdd = usePermission("marks_division", "add");
  const canEdit = usePermission("marks_division", "edit");
  const canDelete = usePermission("marks_division", "delete");
  const [editingId, setEditingId] = useState<number | null>(null);
  const [form, setForm] = useState<DivisionInput>(EMPTY);

  const valid =
    form.name.trim() !== "" &&
    PERCENT_RE.test(form.min_percent) &&
    PERCENT_RE.test(form.max_percent) &&
    Number(form.min_percent) <= Number(form.max_percent) &&
    Number(form.max_percent) <= 100;

  const submit = () =>
    save.mutate(
      { id: editingId, body: { ...form, name: form.name.trim() } },
      {
        onSuccess: () => {
          toast.success(t("division_saved"));
          setEditingId(null);
          setForm(EMPTY);
        },
      },
    );

  return (
    <RequirePermission perm="marks_division:view">
      <PageHeader title={t("divisions_title")} description={t("divisions_description")} />
      <Card>
        <CardContent className="flex flex-col gap-4 pt-6">
          {canAdd || (canEdit && editingId !== null) ? (
            <div className="flex flex-wrap items-end gap-2">
              <Input
                className="w-full sm:w-48"
                placeholder={t("name")}
                aria-label={t("name")}
                value={form.name}
                maxLength={50}
                onChange={(e) => setForm({ ...form, name: e.target.value })}
              />
              <Input
                className="w-28"
                inputMode="decimal"
                placeholder={t("min_percent")}
                aria-label={t("min_percent")}
                value={form.min_percent}
                onChange={(e) => setForm({ ...form, min_percent: e.target.value })}
              />
              <Input
                className="w-28"
                inputMode="decimal"
                placeholder={t("max_percent")}
                aria-label={t("max_percent")}
                value={form.max_percent}
                onChange={(e) => setForm({ ...form, max_percent: e.target.value })}
              />
              <Button disabled={!valid || save.isPending} onClick={submit}>
                {editingId === null ? <Plus data-icon="inline-start" aria-hidden /> : null}
                {editingId === null ? t("add_division") : tCommon("save")}
              </Button>
              {editingId !== null ? (
                <Button
                  variant="outline"
                  onClick={() => {
                    setEditingId(null);
                    setForm(EMPTY);
                  }}
                >
                  {tCommon("cancel")}
                </Button>
              ) : null}
            </div>
          ) : null}
          {query.isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : query.error ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : query.data.length === 0 ? (
            <EmptyState title={t("no_divisions")} />
          ) : (
            <Table aria-label={t("divisions_title")}>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("name")}</TableHead>
                  <TableHead>{t("range")}</TableHead>
                  <TableHead className="w-24" />
                </TableRow>
              </TableHeader>
              <TableBody>
                {query.data.map((d) => (
                  <TableRow key={d.id}>
                    <TableCell className="font-medium">{d.name}</TableCell>
                    <TableCell>
                      {d.min_percent} – {d.max_percent}%
                    </TableCell>
                    <TableCell>
                      <div className="flex justify-end gap-1">
                        {canEdit ? (
                          <Button
                            size="icon-sm"
                            variant="ghost"
                            aria-label={tCommon("edit")}
                            onClick={() => {
                              setEditingId(d.id);
                              setForm({
                                name: d.name,
                                min_percent: d.min_percent,
                                max_percent: d.max_percent,
                              });
                            }}
                          >
                            <Pencil aria-hidden />
                          </Button>
                        ) : null}
                        {canDelete ? (
                          <Button
                            size="icon-sm"
                            variant="ghost"
                            aria-label={tCommon("delete")}
                            onClick={() =>
                              remove.mutate(d.id, {
                                onSuccess: () => toast.success(t("division_deleted")),
                              })
                            }
                          >
                            <Trash2 aria-hidden />
                          </Button>
                        ) : null}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </RequirePermission>
  );
}
