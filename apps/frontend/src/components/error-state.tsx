"use client";

import { AlertTriangle, RotateCw } from "lucide-react";
import { useTranslations } from "next-intl";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { PermissionDenied } from "@/components/permission-denied";
import { isApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

interface ErrorStateProps {
  error: unknown;
  onRetry?: () => void;
  title?: string;
  className?: string;
}

/** Error block for failed queries. 403s render the PermissionDenied view. */
export function ErrorState({ error, onRetry, title, className }: ErrorStateProps) {
  const t = useTranslations("errors");
  if (isApiError(error) && error.isForbidden) return <PermissionDenied className={className} />;

  const message = isApiError(error)
    ? error.code === "network_error"
      ? t("network")
      : error.message
    : t("generic");

  return (
    <Alert variant="destructive" className={cn("my-2", className)}>
      <AlertTriangle aria-hidden />
      <AlertTitle>{title ?? t("load_failed")}</AlertTitle>
      <AlertDescription>
        <p>{message}</p>
        {onRetry ? (
          <Button variant="outline" size="sm" className="mt-2" onClick={onRetry}>
            <RotateCw data-icon="inline-start" aria-hidden />
            {t("retry")}
          </Button>
        ) : null}
      </AlertDescription>
    </Alert>
  );
}
