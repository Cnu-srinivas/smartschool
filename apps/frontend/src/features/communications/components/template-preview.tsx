"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Skeleton } from "@/components/ui/skeleton";
import { isApiError } from "@/lib/api-client";
import { useDebouncedValue } from "@/lib/use-debounced-value";

import { commsApi } from "../api";
import type { TemplateChannel } from "../schemas";

interface TemplatePreviewProps {
  channel: TemplateChannel;
  eventKey?: string | null;
  subject?: string | null;
  body: string;
  delayMs?: number;
}

function unknownVariables(error: unknown): string[] {
  if (!isApiError(error) || error.code !== "unknown_template_variables") return [];
  const details = error.details as { unknown?: unknown } | null;
  return Array.isArray(details?.unknown) ? details.unknown.map(String) : [];
}

/** Server-rendered preview with the event's sample data (sandboxed iframe for HTML). */
export function TemplatePreview({
  channel,
  eventKey = null,
  subject = null,
  body,
  delayMs = 400,
}: TemplatePreviewProps) {
  const t = useTranslations("communications");
  const raw = useMemo(
    () => ({ channel, eventKey, subject, body }),
    [channel, eventKey, subject, body],
  );
  const input = useDebouncedValue(raw, delayMs);
  const query = useQuery({
    queryKey: ["communications", "preview", input],
    queryFn: ({ signal }) =>
      commsApi.preview(
        {
          channel: input.channel,
          event_key: input.eventKey,
          subject: input.channel === "email" ? (input.subject ?? "") : null,
          body: input.body,
        },
        signal,
      ),
    enabled: input.body.trim().length > 0,
    retry: false,
    placeholderData: (previous) => previous,
  });

  if (!body.trim()) {
    return <p className="text-sm text-muted-foreground">{t("preview_empty")}</p>;
  }
  if (query.isError) {
    const unknown = unknownVariables(query.error);
    return (
      <Alert variant="destructive" role="alert">
        <AlertTriangle aria-hidden />
        <AlertDescription>
          {unknown.length > 0
            ? t("preview_unknown_variables", { names: unknown.join(", ") })
            : isApiError(query.error)
              ? query.error.message
              : t("preview_failed")}
        </AlertDescription>
      </Alert>
    );
  }
  if (!query.data) {
    return <Skeleton className="h-40 w-full" aria-label={t("preview_loading")} />;
  }
  const preview = query.data;
  return (
    <div className="space-y-2" aria-live="polite" data-testid="template-preview">
      {query.isFetching ? (
        <span className="flex items-center gap-1 text-xs text-muted-foreground">
          <Loader2 className="size-3 animate-spin" aria-hidden />
          {t("preview_loading")}
        </span>
      ) : null}
      {channel === "email" ? (
        <>
          <p className="text-sm">
            <span className="text-muted-foreground">{t("subject")}: </span>
            <span className="font-medium" data-testid="preview-subject">
              {preview.subject}
            </span>
          </p>
          <iframe
            title={t("preview")}
            sandbox=""
            srcDoc={`<!doctype html><meta charset="utf-8"><body style="font-family:system-ui,sans-serif;font-size:14px;margin:12px">${preview.html ?? ""}</body>`}
            className="h-64 w-full rounded-md border bg-white"
          />
        </>
      ) : (
        <>
          <p
            className="rounded-md border bg-muted/40 p-3 text-sm whitespace-pre-wrap"
            data-testid="preview-text"
          >
            {preview.text}
          </p>
          <p className="text-xs text-muted-foreground">
            {t("sms_counter", {
              characters: preview.characters,
              segments: preview.sms_segments ?? 0,
            })}
          </p>
        </>
      )}
    </div>
  );
}
