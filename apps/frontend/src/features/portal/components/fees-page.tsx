"use client";

import { CreditCard, Download, Info, Landmark, Receipt, Wallet } from "lucide-react";
import { useTranslations } from "next-intl";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { Money } from "@/components/money";
import { StatCard } from "@/components/stat-card";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { isPositive } from "@/features/fees/money";

import {
  portalApi,
  usePortalFeeAccount,
  usePortalFeePayments,
  usePortalGateways,
  usePortalOfflinePayments,
} from "../api";
import { lineStatus, overdueTotal, payableLines, selectionTotal } from "../fees";
import type { Invoice, StudentFeeAccount } from "../schemas";
import { OfflinePaymentDialog } from "./offline-payment-dialog";
import { PayOnlineDialog } from "./pay-online-dialog";
import { useDownloadToast } from "./profile-page";
import { PortalErrorState, PortalSection, SectionSkeleton } from "./portal-section";
import { SimplePager } from "./shared";

const TABS = ["invoices", "payments", "slips"] as const;
type Tab = (typeof TABS)[number];
const PAGE_SIZE = 10;

function InvoiceCard({
  invoice,
  selected,
  toggle,
}: {
  invoice: Invoice;
  selected: ReadonlySet<number>;
  toggle: (lineId: number, on: boolean) => void;
}) {
  const t = useTranslations("portal.fees");
  return (
    <Card className="gap-3">
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <div>
          <CardTitle className="text-base">{invoice.title}</CardTitle>
          <p className="text-xs text-muted-foreground">
            {t("invoice_no", { no: invoice.invoice_no })}
          </p>
        </div>
        <div className="text-end text-sm">
          <p className="text-xs text-muted-foreground">{t("balance")}</p>
          <p className="font-semibold">
            <Money value={invoice.total_balance} />
          </p>
        </div>
      </CardHeader>
      <CardContent className="overflow-x-auto">
        <Table aria-label={invoice.title}>
          <TableHeader>
            <TableRow>
              <TableHead className="w-10">
                <span className="sr-only">{t("select")}</span>
              </TableHead>
              <TableHead>{t("item")}</TableHead>
              <TableHead>{t("due_date")}</TableHead>
              <TableHead className="text-end">{t("amount")}</TableHead>
              <TableHead className="hidden text-end md:table-cell">{t("discount")}</TableHead>
              <TableHead className="hidden text-end md:table-cell">{t("paid")}</TableHead>
              <TableHead className="text-end">{t("fine")}</TableHead>
              <TableHead className="text-end">{t("balance")}</TableHead>
              <TableHead>{t("status")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {invoice.lines.map((line) => {
              const payable = isPositive(line.balance) || isPositive(line.accrued_fine);
              const status = lineStatus(line);
              return (
                <TableRow key={line.id} data-state={selected.has(line.id) ? "selected" : undefined}>
                  <TableCell>
                    {payable && invoice.status === "active" ? (
                      <Checkbox
                        checked={selected.has(line.id)}
                        onCheckedChange={(v) => toggle(line.id, v === true)}
                        aria-label={t("select_line", { name: line.description })}
                      />
                    ) : null}
                  </TableCell>
                  <TableCell className="font-medium">{line.description}</TableCell>
                  <TableCell>
                    <DateText value={line.due_date} />
                  </TableCell>
                  <TableCell className="text-end">
                    <Money value={line.amount} />
                  </TableCell>
                  <TableCell className="hidden text-end md:table-cell">
                    <Money value={line.discount_amount} />
                  </TableCell>
                  <TableCell className="hidden text-end md:table-cell">
                    <Money value={line.paid_amount} />
                  </TableCell>
                  <TableCell className="text-end">
                    <Money value={line.accrued_fine} />
                  </TableCell>
                  <TableCell className="text-end font-medium">
                    <Money value={line.balance} />
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={status} />
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function InvoicesTab({ studentId, account }: { studentId: number; account: StudentFeeAccount }) {
  const t = useTranslations("portal.fees");
  const gateways = usePortalGateways();
  const payable = useMemo(() => payableLines(account), [account]);
  const [selected, setSelected] = useState<Set<number>>(() => new Set());
  const [payOpen, setPayOpen] = useState(false);
  const [slipOpen, setSlipOpen] = useState(false);
  const overdue = overdueTotal(account);
  const active = account.invoices.filter((invoice) => invoice.status === "active");

  // Drop selections that are no longer payable after a refetch (e.g. paid meanwhile).
  useEffect(() => {
    setSelected((prev) => new Set([...prev].filter((id) => payable.some((l) => l.id === id))));
  }, [payable]);

  const toggle = (lineId: number, on: boolean) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (on) next.add(lineId);
      else next.delete(lineId);
      return next;
    });
  const canPayOnline = (gateways.data?.length ?? 0) > 0;
  const slipLines = payable.filter((l) => isPositive(l.balance));

  return (
    <div className="space-y-4 pb-20">
      <section aria-label={t("summary")} className="grid gap-4 sm:grid-cols-3">
        <StatCard
          label={t("total_balance")}
          icon={Wallet}
          value={<Money value={account.total_balance} />}
        />
        <StatCard label={t("accrued_fines")} value={<Money value={account.total_accrued_fine} />} />
        <StatCard
          label={t("overdue")}
          value={
            <Money value={overdue} className={isPositive(overdue) ? "text-destructive" : ""} />
          }
        />
      </section>

      {active.length === 0 ? (
        <EmptyState icon={Receipt} title={t("no_invoices")} description={t("no_invoices_hint")} />
      ) : (
        <>
          {payable.length > 0 ? (
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setSelected(new Set(payable.map((l) => l.id)))}
              >
                {t("select_all_due")}
              </Button>
              {selected.size > 0 ? (
                <Button variant="ghost" size="sm" onClick={() => setSelected(new Set())}>
                  {t("clear_selection")}
                </Button>
              ) : null}
            </div>
          ) : null}
          {active.map((invoice) => (
            <InvoiceCard key={invoice.id} invoice={invoice} selected={selected} toggle={toggle} />
          ))}
        </>
      )}

      {selected.size > 0 ? (
        <div
          role="region"
          aria-label={t("selection")}
          className="fixed inset-x-0 bottom-0 z-30 border-t bg-background/95 p-3 backdrop-blur"
        >
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-2">
            <p className="text-sm">
              {t("selected_lines", { count: selected.size })}:{" "}
              <span className="font-semibold">
                <Money value={selectionTotal(payable, selected, true)} />
              </span>
            </p>
            <div className="flex gap-2">
              <Button
                variant="outline"
                onClick={() => setSlipOpen(true)}
                disabled={!slipLines.some((l) => selected.has(l.id))}
              >
                <Landmark aria-hidden />
                {t("upload_slip")}
              </Button>
              {canPayOnline ? (
                <Button onClick={() => setPayOpen(true)}>
                  <CreditCard aria-hidden />
                  {t("pay_online")}
                </Button>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}

      <PayOnlineDialog
        open={payOpen}
        onOpenChange={setPayOpen}
        studentId={studentId}
        lines={payable}
        selected={selected}
        gateways={gateways.data ?? []}
      />
      <OfflinePaymentDialog
        open={slipOpen}
        onOpenChange={setSlipOpen}
        studentId={studentId}
        lines={slipLines}
        selected={selected}
      />
    </div>
  );
}

function PaymentsTab({ studentId }: { studentId: number }) {
  const t = useTranslations("portal.fees");
  const [page, setPage] = useState(1);
  const query = usePortalFeePayments(studentId, { page, size: PAGE_SIZE, sort: "-paid_at" });
  const run = useDownloadToast();
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.items.length === 0) return <EmptyState icon={Receipt} title={t("no_payments")} />;
  return (
    <div className="space-y-3">
      <ul className="space-y-3">
        {query.data.items.map((payment) => (
          <li key={payment.id}>
            <Card className="py-4">
              <CardContent className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="space-y-1">
                  <p className="font-medium">
                    <Money value={payment.amount} />
                    <span className="ms-2 text-xs text-muted-foreground">
                      {t("receipt_no", { no: payment.receipt_no })}
                    </span>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    <DateText value={payment.paid_at} withTime /> · {t(`methods.${payment.method}`)}
                    {payment.reference ? ` · ${payment.reference}` : ""}
                  </p>
                  {payment.allocations.length > 0 ? (
                    <p className="text-xs text-muted-foreground">
                      {payment.allocations
                        .map((a) => a.description)
                        .filter(Boolean)
                        .join(", ")}
                    </p>
                  ) : null}
                </div>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    void run(portalApi.downloadReceipt(payment.id, payment.receipt_no))
                  }
                >
                  <Download aria-hidden />
                  {t("receipt")}
                </Button>
              </CardContent>
            </Card>
          </li>
        ))}
      </ul>
      <SimplePager page={page} size={PAGE_SIZE} total={query.data.total} onPageChange={setPage} />
    </div>
  );
}

function SlipsTab({ studentId }: { studentId: number }) {
  const t = useTranslations("portal.fees");
  const [page, setPage] = useState(1);
  const query = usePortalOfflinePayments(studentId, { page, size: PAGE_SIZE });
  const run = useDownloadToast();
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.items.length === 0)
    return <EmptyState icon={Landmark} title={t("no_slips")} description={t("no_slips_hint")} />;
  return (
    <div className="space-y-3">
      <ul className="space-y-3">
        {query.data.items.map((slip) => (
          <li key={slip.id}>
            <Card className="py-4">
              <CardContent className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                <div className="space-y-1">
                  <p className="flex items-center gap-2 font-medium">
                    <Money value={slip.amount} />
                    <StatusBadge status={slip.status} />
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {t("paid_on")}: <DateText value={slip.paid_on} /> · {t("reference")}:{" "}
                    {slip.reference}
                  </p>
                  {slip.review_note ? (
                    <p className="text-xs">
                      <span className="font-medium">{t("review_note")}:</span> {slip.review_note}
                    </p>
                  ) : null}
                  {slip.receipt_no ? (
                    <p className="text-xs text-muted-foreground">
                      {t("receipt_no", { no: slip.receipt_no })}
                    </p>
                  ) : null}
                </div>
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void run(portalApi.downloadSlip(slip.id))}
                  >
                    <Download aria-hidden />
                    {t("slip")}
                  </Button>
                  {slip.payment_id !== null && slip.receipt_no !== null ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => {
                        const { payment_id: paymentId, receipt_no: receiptNo } = slip;
                        if (paymentId !== null && receiptNo !== null)
                          void run(portalApi.downloadReceipt(paymentId, receiptNo));
                      }}
                    >
                      <Receipt aria-hidden />
                      {t("receipt")}
                    </Button>
                  ) : null}
                </div>
              </CardContent>
            </Card>
          </li>
        ))}
      </ul>
      <SimplePager page={page} size={PAGE_SIZE} total={query.data.total} onPageChange={setPage} />
    </div>
  );
}

function FeesTabs({ studentId }: { studentId: number }) {
  const t = useTranslations("portal.fees");
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const raw = params.get("tab");
  const tab: Tab = TABS.includes(raw as Tab) ? (raw as Tab) : "invoices";
  const cancelled = params.get("cancelled");
  const account = usePortalFeeAccount(studentId);

  return (
    <div className="space-y-4">
      {cancelled ? (
        <Alert>
          <Info aria-hidden />
          <AlertTitle>{t("payment_cancelled_title")}</AlertTitle>
          <AlertDescription>{t("payment_cancelled_description")}</AlertDescription>
        </Alert>
      ) : null}
      <Tabs
        value={tab}
        onValueChange={(value) => router.replace(`${pathname}?tab=${value}`, { scroll: false })}
      >
        <TabsList className="w-full sm:w-fit">
          <TabsTrigger value="invoices">{t("tab_invoices")}</TabsTrigger>
          <TabsTrigger value="payments">{t("tab_payments")}</TabsTrigger>
          <TabsTrigger value="slips">{t("tab_slips")}</TabsTrigger>
        </TabsList>
        <TabsContent value="invoices">
          {account.isPending ? (
            <SectionSkeleton />
          ) : account.isError ? (
            <PortalErrorState error={account.error} onRetry={() => void account.refetch()} />
          ) : (
            <InvoicesTab studentId={studentId} account={account.data} />
          )}
        </TabsContent>
        <TabsContent value="payments">
          <PaymentsTab studentId={studentId} />
        </TabsContent>
        <TabsContent value="slips">
          <SlipsTab studentId={studentId} />
        </TabsContent>
      </Tabs>
    </div>
  );
}

export function PortalFeesPage() {
  const t = useTranslations("portal");
  return (
    <PortalSection title={t("nav.fees")} feature="fees" module="fees_collection">
      {(studentId) => (
        <Suspense fallback={<SectionSkeleton />}>
          <FeesTabs studentId={studentId} />
        </Suspense>
      )}
    </PortalSection>
  );
}
