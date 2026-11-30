"use client";

import { CreditCard, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Money } from "@/components/money";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { isPositive } from "@/features/fees/money";
import { isApiError } from "@/lib/api-client";

import { useStartCheckout } from "../api";
import { safeRedirectUrl, selectionTotal } from "../fees";
import type { Checkout, GatewayProvider, InvoiceLine, PortalGateway } from "../schemas";
import { newIdempotencyKey } from "../utils";

interface RazorpayWindow {
  Razorpay?: new (options: Record<string, unknown>) => { open: () => void };
}

const RAZORPAY_SCRIPT = "https://checkout.razorpay.com/v1/checkout.js";

function loadRazorpay(): Promise<void> {
  const w = window as unknown as RazorpayWindow;
  if (w.Razorpay) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = RAZORPAY_SCRIPT;
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("razorpay_load_failed"));
    document.body.appendChild(script);
  });
}

function returnPath(ref: string, extra: Record<string, string> = {}) {
  const query = new URLSearchParams({ ref, ...extra });
  return `/portal/fees/payment-return?${query.toString()}`;
}

export function PayOnlineDialog({
  open,
  onOpenChange,
  studentId,
  lines,
  selected,
  gateways,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  studentId: number;
  lines: InvoiceLine[];
  selected: ReadonlySet<number>;
  gateways: PortalGateway[];
}) {
  const t = useTranslations("portal.fees");
  const tErrors = useTranslations("errors");
  const router = useRouter();
  const start = useStartCheckout();
  const [provider, setProvider] = useState<GatewayProvider | null>(null);
  const [includeFines, setIncludeFines] = useState(true);
  const [redirecting, setRedirecting] = useState(false);
  // One idempotency key per dialog opening: double clicks and retries reuse the same checkout.
  const keyRef = useRef<string>("");

  useEffect(() => {
    if (open) {
      keyRef.current = newIdempotencyKey();
      setProvider(gateways[0]?.provider ?? null);
      setIncludeFines(true);
      setRedirecting(false);
    }
  }, [open, gateways]);

  const hasFines = lines.some((l) => selected.has(l.id) && isPositive(l.accrued_fine));
  const total = selectionTotal(lines, selected, includeFines);
  const busy = start.isPending || redirecting;

  const openRazorpay = async (checkout: Checkout) => {
    await loadRazorpay();
    const Razorpay = (window as unknown as RazorpayWindow).Razorpay;
    if (!Razorpay) throw new Error("razorpay_load_failed");
    const { callback_url: _ignored, ...params } = checkout.client_params;
    const widget = new Razorpay({
      ...params,
      handler: (response: Record<string, string>) => {
        router.push(
          returnPath(checkout.public_ref, {
            razorpay_order_id: response.razorpay_order_id ?? "",
            razorpay_payment_id: response.razorpay_payment_id ?? "",
            razorpay_signature: response.razorpay_signature ?? "",
          }),
        );
      },
      modal: { ondismiss: () => setRedirecting(false) },
    });
    onOpenChange(false);
    widget.open();
  };

  const onPay = () => {
    if (!provider) return;
    start.mutate(
      {
        student_id: studentId,
        provider,
        line_ids: [...selected],
        include_fines: includeFines,
        idempotency_key: keyRef.current,
      },
      {
        onSuccess: (checkout) => {
          if (checkout.status === "succeeded") {
            router.push(returnPath(checkout.public_ref));
            return;
          }
          const url = safeRedirectUrl(checkout.redirect_url);
          setRedirecting(true);
          if (url) {
            // Leave the app for the provider's hosted checkout; it returns to payment-return.
            window.location.assign(url);
          } else if (checkout.provider === "razorpay") {
            openRazorpay(checkout).catch(() => {
              setRedirecting(false);
              toast.error(t("checkout_unavailable"));
            });
          } else {
            setRedirecting(false);
            toast.error(t("checkout_unavailable"));
          }
        },
        onError: (error) => toast.error(isApiError(error) ? error.message : tErrors("generic")),
      },
    );
  };

  return (
    <Dialog open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("pay_online")}</DialogTitle>
          <DialogDescription>{t("pay_online_description")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <div className="rounded-md bg-muted p-3 text-sm">
            <p className="text-muted-foreground">{t("selected_lines", { count: selected.size })}</p>
            <p className="text-xl font-semibold">
              <Money value={total} />
            </p>
            <p className="text-xs text-muted-foreground">{t("amount_confirmed_by_server")}</p>
          </div>
          {gateways.length > 1 ? (
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">{t("payment_method")}</legend>
              <RadioGroup
                value={provider ?? undefined}
                onValueChange={(v) => setProvider(v as GatewayProvider)}
              >
                {gateways.map((g) => (
                  <div key={g.provider} className="flex items-center gap-2">
                    <RadioGroupItem value={g.provider} id={`gw-${g.provider}`} />
                    <Label htmlFor={`gw-${g.provider}`}>{g.display_name}</Label>
                  </div>
                ))}
              </RadioGroup>
            </fieldset>
          ) : gateways[0] ? (
            <p className="text-sm">
              {t("payment_method")}: <span className="font-medium">{gateways[0].display_name}</span>
            </p>
          ) : null}
          {hasFines ? (
            <div className="flex items-center gap-2">
              <Checkbox
                id="include-fines"
                checked={includeFines}
                onCheckedChange={(v) => setIncludeFines(v === true)}
              />
              <Label htmlFor="include-fines">{t("include_fines")}</Label>
            </div>
          ) : null}
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)} disabled={busy}>
            {t("close")}
          </Button>
          <Button onClick={onPay} disabled={busy || !provider || selected.size === 0}>
            {busy ? <Loader2 className="animate-spin" aria-hidden /> : <CreditCard aria-hidden />}
            {redirecting ? t("redirecting") : t("continue_to_payment")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
