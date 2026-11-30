"use client";

import { Gavel, Percent, Printer, Receipt } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { AsyncCombobox, DatePicker } from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Can } from "@/lib/permissions";

import { feesApi, openReceipt, useFeeDiscounts, useFeesMutation, useStudentAccount } from "../api";
import type { Invoice, Payment, StudentFeeSearchRow } from "../schemas";
import { AllocationForm, type AllocationLine } from "./allocation-form";

export function CollectFeesPage() {
  const t = useTranslations("fees");
  const [studentId, setStudentId] = useState<number | null>(null);
  const [asOf, setAsOf] = useState<string | null>(null);
  const [lastPayment, setLastPayment] = useState<Payment | null>(null);
  const account = useStudentAccount(studentId, asOf ?? undefined);
  const collect = useFeesMutation(feesApi.collect);
  const [discountFor, setDiscountFor] = useState<Invoice | null>(null);
  const postFines = useFeesMutation((invoice: Invoice) =>
    feesApi.postFines(invoice.id, { as_of: asOf }),
  );

  const lines = useMemo<AllocationLine[]>(
    () =>
      (account.data?.invoices ?? []).flatMap((inv) =>
        inv.lines.map((l) => ({ ...l, invoice_title: `${inv.invoice_no} · ${inv.title}` })),
      ),
    [account.data],
  );

  return (
    <RequirePermission perm="collect_fees:view">
      <PageHeader title={t("collect.title")} description={t("collect.description")} />
      <div className="flex flex-col gap-3 pb-4 sm:flex-row sm:items-end">
        <div className="w-full space-y-2 sm:w-96">
          <Label htmlFor="collect-student">{t("collect.find_student")}</Label>
          <AsyncCombobox<StudentFeeSearchRow>
            id="collect-student"
            endpoint="/fee-collection/students"
            toOption={(s) => ({
              value: s.student_id,
              label: `${s.full_name} (${s.admission_no})`,
              description: s.class_section_label ?? undefined,
            })}
            value={studentId}
            onChange={(value) => {
              setStudentId(typeof value === "number" ? value : null);
              setLastPayment(null);
            }}
            placeholder={t("collect.search_placeholder")}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="collect-as-of">{t("as_of")}</Label>
          <DatePicker id="collect-as-of" value={asOf} onChange={setAsOf} />
        </div>
      </div>

      {lastPayment ? (
        <Card className="mb-4 border-emerald-500/40">
          <CardContent className="flex flex-wrap items-center justify-between gap-3 pt-6">
            <div>
              <p className="font-medium">
                {t("collect.done", { receipt: lastPayment.receipt_no })}
              </p>
              <p className="text-sm text-muted-foreground">
                <Money value={lastPayment.amount} /> · {t(`methods.${lastPayment.method}`)}
              </p>
            </div>
            <Button variant="outline" onClick={() => void openReceipt(lastPayment.id)}>
              <Printer data-icon="inline-start" aria-hidden />
              {t("print_receipt")}
            </Button>
          </CardContent>
        </Card>
      ) : null}

      {studentId === null ? (
        <EmptyState icon={Receipt} title={t("collect.pick_student")} />
      ) : account.isPending ? (
        <div className="space-y-3">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-64 w-full" />
        </div>
      ) : account.error ? (
        <ErrorState error={account.error} onRetry={() => void account.refetch()} />
      ) : (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <StatCard
              label={t("student")}
              value={account.data.full_name}
              hint={`${account.data.admission_no} · ${account.data.class_section_label ?? "—"}`}
            />
            <StatCard label={t("balance")} value={<Money value={account.data.total_balance} />} />
            <StatCard
              label={t("collect.accrued_fine")}
              value={<Money value={account.data.total_accrued_fine} />}
              hint={t("as_of_date", { date: account.data.as_of })}
            />
          </div>
          {account.data.invoices.length === 0 ? (
            <EmptyState title={t("collect.no_invoices")} />
          ) : (
            <Card>
              <CardHeader>
                <CardTitle>{t("collect.invoices")}</CardTitle>
              </CardHeader>
              <CardContent>
                <Table aria-label={t("collect.invoices")}>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t("invoice")}</TableHead>
                      <TableHead className="text-end">{t("total")}</TableHead>
                      <TableHead className="text-end">{t("discount")}</TableHead>
                      <TableHead className="text-end">{t("paid")}</TableHead>
                      <TableHead className="text-end">{t("balance")}</TableHead>
                      <TableHead />
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {account.data.invoices.map((inv) => (
                      <TableRow key={inv.id}>
                        <TableCell>
                          <div className="font-medium">{inv.title}</div>
                          <div className="text-xs text-muted-foreground">{inv.invoice_no}</div>
                        </TableCell>
                        <TableCell className="text-end">
                          <Money value={inv.total_amount} />
                        </TableCell>
                        <TableCell className="text-end">
                          <Money value={inv.total_discount} />
                        </TableCell>
                        <TableCell className="text-end">
                          <Money value={inv.total_paid} />
                        </TableCell>
                        <TableCell className="text-end">
                          {inv.total_balance === "0.00" ? (
                            <StatusBadge status="paid" />
                          ) : (
                            <Money value={inv.total_balance} />
                          )}
                        </TableCell>
                        <TableCell className="text-end">
                          <div className="flex justify-end gap-1">
                            <Can perm="fees_discount_assign:edit">
                              <Button variant="ghost" size="sm" onClick={() => setDiscountFor(inv)}>
                                <Percent data-icon="inline-start" aria-hidden />
                                {t("collect.discount")}
                              </Button>
                            </Can>
                            <Can perm="collect_fees:add">
                              <Button
                                variant="ghost"
                                size="sm"
                                disabled={inv.total_accrued_fine === "0.00" || postFines.isPending}
                                onClick={() =>
                                  postFines.mutate(inv, {
                                    onSuccess: () => toast.success(t("collect.fines_posted")),
                                  })
                                }
                              >
                                <Gavel data-icon="inline-start" aria-hidden />
                                {t("collect.post_fines")}
                              </Button>
                            </Can>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          )}
          <Can perm="collect_fees:add">
            <Card>
              <CardHeader>
                <CardTitle>{t("collect.allocate")}</CardTitle>
              </CardHeader>
              <CardContent>
                <AllocationForm
                  key={`${studentId}-${account.dataUpdatedAt}`}
                  studentId={studentId}
                  lines={lines}
                  pending={collect.isPending}
                  onSubmit={(body) =>
                    collect.mutate(body, {
                      onSuccess: (payment) => {
                        toast.success(t("collect.done", { receipt: payment.receipt_no }));
                        setLastPayment(payment);
                      },
                    })
                  }
                />
              </CardContent>
            </Card>
          </Can>
        </div>
      )}
      <ApplyDiscountDialog invoice={discountFor} onClose={() => setDiscountFor(null)} />
    </RequirePermission>
  );
}

function ApplyDiscountDialog({
  invoice,
  onClose,
}: {
  invoice: Invoice | null;
  onClose: () => void;
}) {
  const t = useTranslations("fees");
  const discounts = useFeeDiscounts({ size: 100, is_active: true }, invoice !== null);
  const [discountId, setDiscountId] = useState<string>("");
  const invoiceId = invoice?.id ?? 0;
  const apply = useFeesMutation((id: number) =>
    feesApi.applyDiscount(invoiceId, { fee_discount_id: id }),
  );
  const removeApp = useFeesMutation((appId: number) => feesApi.removeDiscount(invoiceId, appId));
  return (
    <Dialog open={invoice !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("collect.discount_title", { name: invoice?.title ?? "" })}</DialogTitle>
        </DialogHeader>
        {invoice && invoice.discounts.length > 0 ? (
          <ul className="space-y-1 text-sm">
            {invoice.discounts.map((d) => (
              <li key={d.id} className="flex items-center justify-between gap-2">
                <span>
                  {d.discount_name} · <Money value={d.amount} />
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={removeApp.isPending}
                  onClick={() =>
                    removeApp.mutate(d.id, {
                      onSuccess: () => {
                        toast.success(t("collect.discount_removed"));
                        onClose();
                      },
                    })
                  }
                >
                  {t("remove")}
                </Button>
              </li>
            ))}
          </ul>
        ) : null}
        <div className="space-y-2">
          <Label htmlFor="apply-discount">{t("discount")}</Label>
          <Select value={discountId} onValueChange={setDiscountId}>
            <SelectTrigger id="apply-discount" className="w-full">
              <SelectValue placeholder={t("collect.choose_discount")} />
            </SelectTrigger>
            <SelectContent>
              {(discounts.data?.items ?? []).map((d) => (
                <SelectItem key={d.id} value={String(d.id)}>
                  {d.name} ({d.kind === "percentage" ? `${d.value}%` : d.value})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <p className="text-xs text-muted-foreground">{t("collect.discount_hint")}</p>
        </div>
        <DialogFooter>
          <Button
            disabled={!discountId || apply.isPending}
            onClick={() =>
              apply.mutate(Number(discountId), {
                onSuccess: () => {
                  toast.success(t("collect.discount_applied"));
                  setDiscountId("");
                  onClose();
                },
              })
            }
          >
            {t("collect.apply_discount")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
