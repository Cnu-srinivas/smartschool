"use client";

import { CheckCircle2, Clock, Download, Loader2, XCircle } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";

import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { useQueryClient } from "@tanstack/react-query";

import { portalApi, portalKeys, useCheckoutStatus, useVerifyCheckout } from "../api";
import { TERMINAL_STATUSES, verifyParams } from "../fees";
import type { Checkout } from "../schemas";
import { useDownloadToast } from "./profile-page";
import { PortalErrorState, SectionSkeleton } from "./portal-section";

/** Stop polling after this long; the webhook / reconciliation job still completes the payment. */
const MAX_POLL_MS = 3 * 60_000;

function StatusView({ checkout, timedOut }: { checkout: Checkout; timedOut: boolean }) {
  const t = useTranslations("portal.payment");
  const run = useDownloadToast();
  const { status, fee_payment_id: paymentId, receipt_no: receiptNo } = checkout;

  if (status === "succeeded") {
    return (
      <div className="flex flex-col items-center gap-3 text-center">
        <CheckCircle2 className="size-12 text-emerald-600" aria-hidden />
        <h2 className="text-xl font-semibold">{t("succeeded_title")}</h2>
        <p className="text-sm text-muted-foreground">
          {t("succeeded_description")} <Money value={checkout.amount} />
        </p>
        {checkout.receipt_no ? (
          <p className="text-sm">{t("receipt_no", { no: checkout.receipt_no })}</p>
        ) : null}
        <div className="flex flex-wrap justify-center gap-2">
          {paymentId !== null && receiptNo !== null ? (
            <Button onClick={() => void run(portalApi.downloadReceipt(paymentId, receiptNo))}>
              <Download aria-hidden />
              {t("download_receipt")}
            </Button>
          ) : null}
          <Button asChild variant="outline">
            <Link href="/portal/fees">{t("back_to_fees")}</Link>
          </Button>
        </div>
      </div>
    );
  }

  if (status === "failed" || status === "expired") {
    return (
      <div className="flex flex-col items-center gap-3 text-center">
        <XCircle className="size-12 text-destructive" aria-hidden />
        <h2 className="text-xl font-semibold">
          {status === "expired" ? t("expired_title") : t("failed_title")}
        </h2>
        <p className="text-sm text-muted-foreground">{t("failed_description")}</p>
        <Button asChild>
          <Link href="/portal/fees">{t("try_again")}</Link>
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col items-center gap-3 text-center" aria-busy={!timedOut}>
      {timedOut ? (
        <Clock className="size-12 text-muted-foreground" aria-hidden />
      ) : (
        <Loader2 className="size-12 animate-spin text-muted-foreground" aria-hidden />
      )}
      <h2 className="text-xl font-semibold">{t("pending_title")}</h2>
      <p className="max-w-md text-sm text-muted-foreground">
        {timedOut ? t("pending_timeout") : t("pending_description")}
      </p>
      <Button asChild variant="outline">
        <Link href="/portal/fees">{t("back_to_fees")}</Link>
      </Button>
    </div>
  );
}

function PaymentReturn() {
  const t = useTranslations("portal.payment");
  const params = useSearchParams();
  const ref = params.get("ref");
  const verify = useVerifyCheckout();
  const qc = useQueryClient();
  const [verified, setVerified] = useState(false);
  const [timedOut, setTimedOut] = useState(false);
  const started = useRef(false);

  // Forward the provider's return parameters once; the server verifies them with the provider.
  // Whatever happens, the outcome shown is the server's intent status (polled below).
  useEffect(() => {
    if (!ref || started.current) return;
    started.current = true;
    const body = verifyParams(params);
    if (Object.keys(body).length === 0) {
      setVerified(true);
      return;
    }
    verify.mutate({ ref, body }, { onSettled: () => setVerified(true) });
  }, [ref, params, verify]);

  const status = useCheckoutStatus(ref, verified && !timedOut);
  const terminal = status.data ? TERMINAL_STATUSES.has(status.data.status) : false;

  useEffect(() => {
    if (!verified || terminal) return;
    const timer = setTimeout(() => setTimedOut(true), MAX_POLL_MS);
    return () => clearTimeout(timer);
  }, [verified, terminal]);

  useEffect(() => {
    if (status.data?.status === "succeeded") {
      void qc.invalidateQueries({ queryKey: portalKeys.all });
    }
  }, [status.data?.status, qc]);

  let body;
  if (!ref) {
    body = <p className="text-center text-sm text-muted-foreground">{t("missing_reference")}</p>;
  } else if (!verified || status.isPending) {
    body = <SectionSkeleton rows={2} />;
  } else if (status.isError) {
    body = <PortalErrorState error={status.error} onRetry={() => void status.refetch()} />;
  } else {
    body = <StatusView checkout={status.data} timedOut={timedOut} />;
  }

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <PageHeader title={t("title")} />
      <Card>
        <CardContent className="py-6" aria-live="polite">
          {body}
        </CardContent>
      </Card>
    </div>
  );
}

export function PaymentReturnPage() {
  return (
    <Suspense fallback={<SectionSkeleton rows={2} />}>
      <PaymentReturn />
    </Suspense>
  );
}
