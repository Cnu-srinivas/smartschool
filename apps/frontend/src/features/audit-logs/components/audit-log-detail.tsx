"use client";

import { useTranslations } from "next-intl";

import { DateText } from "@/components/date-text";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";

import type { AuditLog } from "../schemas";

function isDiff(value: unknown): value is { old: unknown; new: unknown } {
  return typeof value === "object" && value !== null && "old" in value && "new" in value;
}

function show(value: unknown): string {
  if (value === null || value === undefined) return "—";
  return typeof value === "string" ? value : JSON.stringify(value);
}

export function AuditLogDetail({ log, onClose }: { log: AuditLog | null; onClose: () => void }) {
  const t = useTranslations("auditLogs");
  const entries = log?.changes ? Object.entries(log.changes) : [];
  const diffs = entries.every(([, v]) => isDiff(v));

  return (
    <Sheet open={log !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full sm:max-w-lg">
        {log ? (
          <>
            <SheetHeader>
              <SheetTitle>
                {t.has(`action_${log.action}`) ? t(`action_${log.action}`) : log.action} ·{" "}
                {log.entity_type}
                {log.entity_id ? ` #${log.entity_id}` : ""}
              </SheetTitle>
              <SheetDescription>
                <DateText value={log.created_at} withTime />
              </SheetDescription>
            </SheetHeader>
            <div className="space-y-4 overflow-y-auto px-4 pb-4 text-sm">
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
                <dt className="text-muted-foreground">{t("actor")}</dt>
                <dd>{log.actor_label ?? t("system_actor")}</dd>
                <dt className="text-muted-foreground">{t("ip_address")}</dt>
                <dd dir="ltr" className="text-start">
                  {log.ip_address ?? "—"}
                </dd>
                <dt className="text-muted-foreground">{t("user_agent")}</dt>
                <dd className="break-all">{log.user_agent ?? "—"}</dd>
                <dt className="text-muted-foreground">{t("request_id")}</dt>
                <dd dir="ltr" className="text-start font-mono text-xs break-all">
                  {log.request_id ?? "—"}
                </dd>
              </dl>
              <div>
                <h3 className="mb-2 font-medium">{t("changes")}</h3>
                {entries.length === 0 ? (
                  <p className="text-muted-foreground">{t("no_changes")}</p>
                ) : diffs ? (
                  <table className="w-full border text-start text-xs">
                    <thead className="bg-muted/50">
                      <tr>
                        <th className="p-2 text-start">{t("field")}</th>
                        <th className="p-2 text-start">{t("old_value")}</th>
                        <th className="p-2 text-start">{t("new_value")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {entries.map(([field, value]) =>
                        isDiff(value) ? (
                          <tr key={field} className="border-t">
                            <td className="p-2 font-mono">{field}</td>
                            <td className="p-2 break-all text-destructive">{show(value.old)}</td>
                            <td className="p-2 break-all text-emerald-700 dark:text-emerald-400">
                              {show(value.new)}
                            </td>
                          </tr>
                        ) : null,
                      )}
                    </tbody>
                  </table>
                ) : (
                  <pre dir="ltr" className="overflow-x-auto rounded-md bg-muted p-3 text-xs">
                    {JSON.stringify(log.changes, null, 2)}
                  </pre>
                )}
              </div>
            </div>
          </>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}
