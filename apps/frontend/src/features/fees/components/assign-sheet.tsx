"use client";

import { useQuery } from "@tanstack/react-query";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Money } from "@/components/money";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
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

import { feesApi, feesKeys, useFeeDiscounts, useFeesMutation } from "../api";
import type { FeeStructure } from "../schemas";

/** Preview which enrolled students get the structure, choose some, optionally add discounts. */
export function AssignSheet({
  structure,
  onOpenChange,
}: {
  structure: FeeStructure | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("fees");
  const canAssign = usePermission("fees_group_assign", "edit");
  const canDiscount = usePermission("fees_discount_assign", "edit");
  const preview = useQuery({
    queryKey: [...feesKeys.all, "assign-preview", structure?.id],
    queryFn: () => feesApi.previewAssignment({ fee_structure_id: structure?.id ?? 0 }),
    enabled: structure !== null,
  });
  const discounts = useFeeDiscounts({ size: 100, is_active: true }, structure !== null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [discountIds, setDiscountIds] = useState<Set<number>>(new Set());
  const assign = useFeesMutation(feesApi.assign);

  const pending = useMemo(
    () => (preview.data?.candidates ?? []).filter((c) => !c.already_assigned),
    [preview.data],
  );
  useEffect(() => {
    setSelected(new Set(pending.map((c) => c.student_id)));
    setDiscountIds(new Set());
  }, [pending]);

  const toggle = (set: Set<number>, id: number, on: boolean) => {
    const next = new Set(set);
    if (on) next.add(id);
    else next.delete(id);
    return next;
  };

  return (
    <Sheet open={structure !== null} onOpenChange={onOpenChange}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle>{t("assign.title", { name: structure?.fee_group_name ?? "" })}</SheetTitle>
          <SheetDescription>
            {structure?.target_label} ·{" "}
            {preview.data ? <Money value={preview.data.total_per_student} /> : null}{" "}
            {t("assign.per_student")}
          </SheetDescription>
        </SheetHeader>
        <div className="space-y-4 px-4">
          {preview.isPending ? (
            <Skeleton className="h-40 w-full" />
          ) : preview.error ? (
            <ErrorState error={preview.error} onRetry={() => void preview.refetch()} />
          ) : preview.data.candidates.length === 0 ? (
            <EmptyState title={t("assign.no_students")} />
          ) : (
            <>
              <p className="text-sm text-muted-foreground">
                {t("assign.summary", {
                  toCreate: preview.data.to_create,
                  assigned: preview.data.already_assigned,
                })}
              </p>
              <Table aria-label={t("assign.students")}>
                <TableHeader>
                  <TableRow>
                    <TableHead className="w-10">
                      <Checkbox
                        aria-label={t("assign.select_all")}
                        checked={pending.length > 0 && selected.size === pending.length}
                        onCheckedChange={(on) =>
                          setSelected(
                            on === true ? new Set(pending.map((c) => c.student_id)) : new Set(),
                          )
                        }
                      />
                    </TableHead>
                    <TableHead>{t("student")}</TableHead>
                    <TableHead>{t("class_section")}</TableHead>
                    <TableHead>{t("status")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {preview.data.candidates.map((c) => (
                    <TableRow key={c.student_id}>
                      <TableCell>
                        <Checkbox
                          aria-label={c.full_name}
                          disabled={c.already_assigned}
                          checked={c.already_assigned || selected.has(c.student_id)}
                          onCheckedChange={(on) =>
                            setSelected((s) => toggle(s, c.student_id, on === true))
                          }
                        />
                      </TableCell>
                      <TableCell>
                        {c.full_name}{" "}
                        <span className="text-muted-foreground">({c.admission_no})</span>
                      </TableCell>
                      <TableCell>{c.class_section_label}</TableCell>
                      <TableCell>
                        {c.already_assigned ? (
                          <StatusBadge status="assigned" label={t("assign.assigned")} tone="info" />
                        ) : null}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              {canDiscount && (discounts.data?.items.length ?? 0) > 0 ? (
                <fieldset className="space-y-2">
                  <legend className="text-sm font-medium">{t("assign.discounts")}</legend>
                  {discounts.data?.items.map((d) => (
                    <label key={d.id} className="flex items-center gap-2 text-sm">
                      <Checkbox
                        checked={discountIds.has(d.id)}
                        onCheckedChange={(on) =>
                          setDiscountIds((s) => toggle(s, d.id, on === true))
                        }
                      />
                      {d.name} ({d.kind === "percentage" ? `${d.value}%` : d.value})
                    </label>
                  ))}
                </fieldset>
              ) : null}
            </>
          )}
        </div>
        <SheetFooter>
          <Button
            disabled={!structure || !canAssign || selected.size === 0 || assign.isPending}
            onClick={() =>
              structure &&
              assign.mutate(
                {
                  fee_structure_id: structure.id,
                  student_ids: [...selected],
                  fee_discount_ids: [...discountIds],
                },
                {
                  onSuccess: (r) => {
                    toast.success(t("assign.done", { created: r.created, skipped: r.skipped }));
                    onOpenChange(false);
                  },
                },
              )
            }
          >
            {t("assign.submit", { count: selected.size })}
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  );
}
