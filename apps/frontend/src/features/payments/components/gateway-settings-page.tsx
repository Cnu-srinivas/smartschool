"use client";

import { CreditCard } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { usePermission } from "@/lib/permissions";

import { paymentsApi, useGateways, usePaymentsMutation } from "../api";
import type { Gateway } from "../schemas";

export function GatewaySettingsPage() {
  const t = useTranslations("payments");
  const query = useGateways();
  return (
    <RequirePermission perm="payment_method:view">
      <PageHeader title={t("gateways.title")} description={t("gateways.description")} />
      {query.isPending ? (
        <div className="grid gap-4 md:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-56" />
          ))}
        </div>
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="grid gap-4 md:grid-cols-3">
          {query.data.map((g) => (
            <GatewayCard key={g.provider} gateway={g} />
          ))}
        </div>
      )}
      <p className="mt-4 text-sm text-muted-foreground">{t("gateways.secrets_hint")}</p>
    </RequirePermission>
  );
}

function GatewayCard({ gateway }: { gateway: Gateway }) {
  const t = useTranslations("payments");
  const canEdit = usePermission("payment_method", "edit");
  const [name, setName] = useState(gateway.display_name);
  const update = usePaymentsMutation((body: { is_enabled?: boolean; display_name?: string }) =>
    paymentsApi.updateGateway(gateway.provider, body),
  );
  const nameId = `gw-name-${gateway.provider}`;
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <CreditCard className="size-4" aria-hidden />
          {gateway.provider}
        </CardTitle>
        <CardDescription className="flex flex-wrap gap-1">
          <StatusBadge
            status={gateway.is_configured ? "ready" : "disabled"}
            label={gateway.is_configured ? t("gateways.configured") : t("gateways.not_configured")}
          />
          <StatusBadge
            status={gateway.webhook_configured ? "ready" : "pending"}
            label={
              gateway.webhook_configured ? t("gateways.webhook_ok") : t("gateways.webhook_missing")
            }
          />
          <StatusBadge status="info" tone="info" label={gateway.mode} />
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor={`gw-enabled-${gateway.provider}`}>{t("gateways.enabled")}</Label>
          <Switch
            id={`gw-enabled-${gateway.provider}`}
            checked={gateway.is_enabled}
            disabled={
              !canEdit || update.isPending || (!gateway.is_configured && !gateway.is_enabled)
            }
            onCheckedChange={(on) =>
              update.mutate(
                { is_enabled: on },
                { onSuccess: () => toast.success(t("gateways.saved")) },
              )
            }
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor={nameId}>{t("gateways.display_name")}</Label>
          <div className="flex gap-2">
            <Input
              id={nameId}
              value={name}
              maxLength={100}
              disabled={!canEdit}
              onChange={(e) => setName(e.target.value)}
            />
            <Button
              variant="outline"
              disabled={!canEdit || update.isPending || name === gateway.display_name}
              onClick={() =>
                update.mutate(
                  { display_name: name },
                  { onSuccess: () => toast.success(t("gateways.saved")) },
                )
              }
            >
              {t("gateways.save")}
            </Button>
          </div>
        </div>
        <div className="space-y-1">
          <p className="text-sm font-medium">{t("gateways.webhook_url")}</p>
          <code className="block rounded bg-muted p-2 text-xs break-all" dir="ltr">
            {gateway.webhook_url}
          </code>
        </div>
        {gateway.public_key ? (
          <p className="text-xs break-all text-muted-foreground" dir="ltr">
            {t("gateways.public_key")}: {gateway.public_key}
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
