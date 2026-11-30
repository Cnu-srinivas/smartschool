"use client";

import { useTranslations } from "next-intl";

import { EmptyState } from "@/components/empty-state";
import { Money } from "@/components/money";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

import type { PayrollPreview, PayrollPreviewItem } from "../schemas";

/** A row can be (re)generated unless a finalized/paid payslip exists or the net is negative. */
export function isSelectable(item: PayrollPreviewItem, regenerateDrafts: boolean): boolean {
  if (item.warnings.includes("negative_net")) return false;
  if (item.existing_status === null) return true;
  return item.existing_status === "draft" && regenerateDrafts;
}

/**
 * Server-computed payslips for the month. Nothing here is calculated in the browser:
 * every amount (and the totals) comes from POST /payroll/preview.
 */
export function PayrollPreviewTable({
  preview,
  selected,
  onSelectedChange,
  regenerateDrafts,
}: {
  preview: PayrollPreview;
  selected: ReadonlySet<number>;
  onSelectedChange: (next: Set<number>) => void;
  regenerateDrafts: boolean;
}) {
  const t = useTranslations("hr");
  const selectable = preview.items.filter((i) => isSelectable(i, regenerateDrafts));
  const allSelected = selectable.length > 0 && selectable.every((i) => selected.has(i.staff_id));

  if (preview.items.length === 0) return <EmptyState title={t("no_staff_for_payroll")} />;

  const toggle = (staffId: number, on: boolean) => {
    const next = new Set(selected);
    if (on) next.add(staffId);
    else next.delete(staffId);
    onSelectedChange(next);
  };

  return (
    <div className="overflow-x-auto rounded-md border">
      <Table aria-label={t("payroll_preview")}>
        <TableHeader>
          <TableRow>
            <TableHead className="w-10">
              <Checkbox
                aria-label={t("select_all")}
                checked={allSelected}
                disabled={selectable.length === 0}
                onCheckedChange={(v) =>
                  onSelectedChange(
                    v === true ? new Set(selectable.map((i) => i.staff_id)) : new Set(),
                  )
                }
              />
            </TableHead>
            <TableHead>{t("staff")}</TableHead>
            <TableHead className="text-end">{t("basic")}</TableHead>
            <TableHead className="text-end">{t("earnings")}</TableHead>
            <TableHead className="text-end">{t("gross")}</TableHead>
            <TableHead className="text-end">{t("lwp")}</TableHead>
            <TableHead className="text-end">{t("tax")}</TableHead>
            <TableHead className="text-end">{t("total_deductions")}</TableHead>
            <TableHead className="text-end">{t("net")}</TableHead>
            <TableHead>{t("status")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {preview.items.map((item) => {
            const enabled = isSelectable(item, regenerateDrafts);
            return (
              <TableRow key={item.staff_id} data-testid={`preview-row-${item.staff_id}`}>
                <TableCell>
                  <Checkbox
                    aria-label={t("select_staff", { name: item.staff_name })}
                    checked={selected.has(item.staff_id)}
                    disabled={!enabled}
                    onCheckedChange={(v) => toggle(item.staff_id, v === true)}
                  />
                </TableCell>
                <TableCell>
                  <span className="font-medium">{item.staff_name}</span>
                  <span className="block text-xs text-muted-foreground">
                    {item.employee_id}
                    {item.department ? ` · ${item.department}` : ""}
                  </span>
                </TableCell>
                <TableCell className="text-end">
                  <Money value={item.basic} />
                </TableCell>
                <TableCell className="text-end">
                  <Money value={item.total_earnings} />
                </TableCell>
                <TableCell className="text-end">
                  <Money value={item.gross} />
                </TableCell>
                <TableCell className="text-end">
                  <Money value={item.lwp_deduction} />
                  {Number(item.lwp_days) > 0 ? (
                    <span className="block text-xs text-muted-foreground">
                      {t("lwp_days", { days: item.lwp_days })}
                    </span>
                  ) : null}
                </TableCell>
                <TableCell className="text-end">
                  <Money value={item.tax} />
                </TableCell>
                <TableCell className="text-end">
                  <Money value={item.total_deductions} />
                </TableCell>
                <TableCell className="text-end font-semibold">
                  <Money value={item.net} />
                </TableCell>
                <TableCell className="space-y-1 space-x-1">
                  {item.existing_status ? (
                    <StatusBadge
                      status={item.existing_status}
                      label={t(`payslip_${item.existing_status}`)}
                    />
                  ) : (
                    <StatusBadge status="planned" label={t("not_generated")} />
                  )}
                  {item.warnings.map((w) => (
                    <Badge key={w} variant="destructive">
                      {t(`warning_${w}`)}
                    </Badge>
                  ))}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
        <TableFooter>
          <TableRow>
            <TableCell colSpan={4} className="font-medium">
              {t("totals")}
            </TableCell>
            <TableCell className="text-end" data-testid="total-gross">
              <Money value={preview.total_gross} />
            </TableCell>
            <TableCell colSpan={2} />
            <TableCell className="text-end" data-testid="total-deductions">
              <Money value={preview.total_deductions} />
            </TableCell>
            <TableCell className="text-end font-semibold" data-testid="total-net">
              <Money value={preview.total_net} />
            </TableCell>
            <TableCell />
          </TableRow>
        </TableFooter>
      </Table>
    </div>
  );
}
