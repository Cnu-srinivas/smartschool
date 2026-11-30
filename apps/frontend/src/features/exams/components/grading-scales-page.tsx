"use client";

import { Pencil, Plus, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { isApiError } from "@/lib/api-client";
import { Can, usePermission } from "@/lib/permissions";

import { useGradingScales, useScaleMutations } from "../api";
import { nextMin, validateBands } from "../bands";
import type { Band, GradingScale } from "../schemas";

interface Draft {
  id: number | null;
  name: string;
  description: string;
  bands: Band[];
}

const TEMPLATE: Band[] = [
  { min_percent: "0", max_percent: "32.99", grade: "F", grade_point: "0", remark: null },
  { min_percent: "33", max_percent: "59.99", grade: "C", grade_point: "2", remark: null },
  { min_percent: "60", max_percent: "79.99", grade: "B", grade_point: "3", remark: null },
  { min_percent: "80", max_percent: "100", grade: "A", grade_point: "4", remark: null },
];

export function GradingScalesPage() {
  const t = useTranslations("exams");
  const tCommon = useTranslations("common");
  const query = useGradingScales();
  const { save, remove } = useScaleMutations();
  const canEdit = usePermission("marks_grade", "edit");
  const canDelete = usePermission("marks_grade", "delete");
  const [draft, setDraft] = useState<Draft | null>(null);
  const [deleting, setDeleting] = useState<GradingScale | null>(null);
  const [serverProblems, setServerProblems] = useState<string[]>([]);

  const problems = draft ? validateBands(draft.bands) : [];
  const setBand = (index: number, patch: Partial<Band>) =>
    setDraft((d) =>
      d ? { ...d, bands: d.bands.map((b, i) => (i === index ? { ...b, ...patch } : b)) } : d,
    );

  const submit = () => {
    if (!draft || problems.length > 0 || !draft.name.trim()) return;
    setServerProblems([]);
    save.mutate(
      {
        id: draft.id,
        body: {
          name: draft.name.trim(),
          description: draft.description.trim() || null,
          is_active: true,
          bands: draft.bands.map((b) => ({
            min_percent: b.min_percent.trim(),
            max_percent: b.max_percent.trim(),
            grade: b.grade.trim(),
            grade_point: b.grade_point?.trim() ? b.grade_point.trim() : null,
            remark: b.remark?.trim() ? b.remark.trim() : null,
          })),
        },
      },
      {
        onSuccess: () => {
          toast.success(t("scale_saved"));
          setDraft(null);
        },
        onError: (error) => {
          const details = isApiError(error) ? error.details : null;
          const bands =
            typeof details === "object" && details && "bands" in details
              ? (details as { bands: unknown }).bands
              : null;
          setServerProblems(
            Array.isArray(bands)
              ? bands.map(String)
              : [isApiError(error) ? error.message : String(error)],
          );
        },
      },
    );
  };

  return (
    <RequirePermission perm="marks_grade:view">
      <PageHeader
        title={t("grades_title")}
        description={t("grades_description")}
        actions={
          <Can perm="marks_grade:add">
            <Button
              onClick={() => setDraft({ id: null, name: "", description: "", bands: TEMPLATE })}
            >
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_scale")}
            </Button>
          </Can>
        }
      />
      {query.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState title={t("no_scales")} description={t("no_scales_hint")} />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {query.data.items.map((scale) => (
            <Card key={scale.id}>
              <CardHeader>
                <CardTitle className="flex items-center gap-2">
                  {scale.name}
                  {scale.in_use ? <StatusBadge status="active" label={t("in_use")} /> : null}
                </CardTitle>
                <CardAction className="flex gap-1">
                  {canEdit ? (
                    <Button
                      size="icon-sm"
                      variant="ghost"
                      aria-label={tCommon("edit")}
                      onClick={() =>
                        setDraft({
                          id: scale.id,
                          name: scale.name,
                          description: scale.description ?? "",
                          bands: scale.bands,
                        })
                      }
                    >
                      <Pencil aria-hidden />
                    </Button>
                  ) : null}
                  {canDelete ? (
                    <Button
                      size="icon-sm"
                      variant="ghost"
                      aria-label={tCommon("delete")}
                      disabled={scale.in_use}
                      onClick={() => setDeleting(scale)}
                    >
                      <Trash2 aria-hidden />
                    </Button>
                  ) : null}
                </CardAction>
              </CardHeader>
              <CardContent>
                <Table aria-label={scale.name}>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t("grade")}</TableHead>
                      <TableHead>{t("range")}</TableHead>
                      <TableHead>{t("grade_point")}</TableHead>
                      <TableHead>{t("remark")}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {[...scale.bands].reverse().map((b) => (
                      <TableRow key={b.id ?? b.grade}>
                        <TableCell className="font-medium">{b.grade}</TableCell>
                        <TableCell>
                          {b.min_percent} – {b.max_percent}%
                        </TableCell>
                        <TableCell>{b.grade_point ?? "-"}</TableCell>
                        <TableCell>{b.remark ?? ""}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
      <Dialog open={draft !== null} onOpenChange={(open) => !open && setDraft(null)}>
        <DialogContent className="sm:max-w-3xl">
          <DialogHeader>
            <DialogTitle>{draft?.id ? t("edit_scale") : t("add_scale")}</DialogTitle>
          </DialogHeader>
          {draft ? (
            <div className="flex flex-col gap-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="grid gap-1">
                  <Label htmlFor="scale-name">{t("name")}</Label>
                  <Input
                    id="scale-name"
                    value={draft.name}
                    maxLength={100}
                    onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                  />
                </div>
                <div className="grid gap-1">
                  <Label htmlFor="scale-desc">{t("description_label")}</Label>
                  <Input
                    id="scale-desc"
                    value={draft.description}
                    maxLength={1000}
                    onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                  />
                </div>
              </div>
              <p className="text-xs text-muted-foreground">{t("bands_hint")}</p>
              <div className="overflow-x-auto">
                <Table aria-label={t("bands")}>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t("min_percent")}</TableHead>
                      <TableHead>{t("max_percent")}</TableHead>
                      <TableHead>{t("grade")}</TableHead>
                      <TableHead>{t("grade_point")}</TableHead>
                      <TableHead>{t("remark")}</TableHead>
                      <TableHead className="w-10" />
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {draft.bands.map((b, i) => (
                      <TableRow key={i}>
                        <TableCell>
                          <Input
                            inputMode="decimal"
                            className="w-24"
                            aria-label={t("min_percent")}
                            value={b.min_percent}
                            onChange={(e) => setBand(i, { min_percent: e.target.value })}
                          />
                        </TableCell>
                        <TableCell>
                          <Input
                            inputMode="decimal"
                            className="w-24"
                            aria-label={t("max_percent")}
                            value={b.max_percent}
                            onChange={(e) => setBand(i, { max_percent: e.target.value })}
                          />
                        </TableCell>
                        <TableCell>
                          <Input
                            className="w-20"
                            maxLength={10}
                            aria-label={t("grade")}
                            value={b.grade}
                            onChange={(e) => setBand(i, { grade: e.target.value })}
                          />
                        </TableCell>
                        <TableCell>
                          <Input
                            inputMode="decimal"
                            className="w-20"
                            aria-label={t("grade_point")}
                            value={b.grade_point ?? ""}
                            onChange={(e) => setBand(i, { grade_point: e.target.value })}
                          />
                        </TableCell>
                        <TableCell>
                          <Input
                            maxLength={100}
                            aria-label={t("remark")}
                            value={b.remark ?? ""}
                            onChange={(e) => setBand(i, { remark: e.target.value })}
                          />
                        </TableCell>
                        <TableCell>
                          <Button
                            size="icon-sm"
                            variant="ghost"
                            aria-label={t("remove_band")}
                            onClick={() =>
                              setDraft({ ...draft, bands: draft.bands.filter((_, j) => j !== i) })
                            }
                          >
                            <X aria-hidden />
                          </Button>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
              <div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setDraft({
                      ...draft,
                      bands: [
                        ...draft.bands,
                        {
                          min_percent: nextMin(draft.bands),
                          max_percent: "100",
                          grade: "",
                          grade_point: null,
                          remark: null,
                        },
                      ],
                    })
                  }
                >
                  <Plus data-icon="inline-start" aria-hidden />
                  {t("add_band")}
                </Button>
              </div>
              {problems.length > 0 || serverProblems.length > 0 ? (
                <Alert variant="destructive">
                  <AlertDescription>
                    <ul className="list-disc ps-4" aria-live="polite">
                      {problems.map((p, i) => (
                        <li key={`c${i}`}>{t(p.key, p.values ?? {})}</li>
                      ))}
                      {serverProblems.map((p, i) => (
                        <li key={`s${i}`}>{p}</li>
                      ))}
                    </ul>
                  </AlertDescription>
                </Alert>
              ) : null}
            </div>
          ) : null}
          <DialogFooter>
            <Button variant="outline" onClick={() => setDraft(null)}>
              {tCommon("cancel")}
            </Button>
            <Button
              onClick={submit}
              disabled={save.isPending || problems.length > 0 || !draft?.name.trim()}
            >
              {tCommon("save")}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_scale_title", { name: deleting.name })}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("scale_deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
