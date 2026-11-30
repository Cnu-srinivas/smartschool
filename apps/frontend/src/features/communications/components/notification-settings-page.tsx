"use client";

import { useTranslations } from "next-intl";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { usePermission } from "@/lib/permissions";

import { useNotificationEvents, useUpdateEventSettings } from "../api";
import type { EventSettings, NotificationEvent } from "../schemas";

const CHANNEL_FIELDS = ["email_enabled", "sms_enabled", "in_app_enabled"] as const;
const RECIPIENT_FIELDS = ["send_to_student", "send_to_guardian", "send_to_staff"] as const;
type ToggleField = (typeof CHANNEL_FIELDS)[number] | (typeof RECIPIENT_FIELDS)[number];

/** Event × channel toggles plus per-event recipient kinds. */
export function NotificationSettingsPage() {
  const t = useTranslations("communications");
  const query = useNotificationEvents();
  const update = useUpdateEventSettings();
  const canEdit = usePermission("notification_setting", "edit");

  const toggle = (event: NotificationEvent, field: ToggleField, value: boolean) => {
    const body: Partial<EventSettings> = { [field]: value };
    update.mutate(
      { key: event.key, body },
      { onSuccess: () => toast.success(t("settings_saved", { event: event.label })) },
    );
  };

  const cell = (event: NotificationEvent, field: ToggleField, relevant = true) => (
    <TableCell key={field} className="text-center">
      {relevant ? (
        <Switch
          checked={event.settings[field]}
          disabled={!canEdit || update.isPending}
          onCheckedChange={(value) => toggle(event, field, value)}
          aria-label={t("toggle_label", { event: event.label, setting: t(`setting_${field}`) })}
        />
      ) : (
        <span className="text-muted-foreground" aria-hidden>
          —
        </span>
      )}
    </TableCell>
  );

  return (
    <RequirePermission perm="notification_setting:view">
      <PageHeader
        title={t("notification_settings")}
        description={t("notification_settings_description")}
      />
      {query.isPending ? (
        <Skeleton className="h-96 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <div className="overflow-x-auto rounded-md border">
          <Table aria-label={t("notification_settings")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("event")}</TableHead>
                {CHANNEL_FIELDS.map((f) => (
                  <TableHead key={f} className="text-center">
                    {t(`setting_${f}`)}
                  </TableHead>
                ))}
                {RECIPIENT_FIELDS.map((f) => (
                  <TableHead key={f} className="text-center">
                    {t(`setting_${f}`)}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {query.data.map((event) => (
                <TableRow key={event.key}>
                  <TableCell>
                    <p className="font-medium">{event.label}</p>
                    <p className="text-xs text-muted-foreground">{event.description}</p>
                  </TableCell>
                  {CHANNEL_FIELDS.map((f) => cell(event, f))}
                  {cell(event, "send_to_student", event.audiences.includes("student"))}
                  {cell(event, "send_to_guardian", event.audiences.includes("guardian"))}
                  {cell(event, "send_to_staff", event.audiences.includes("staff"))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </RequirePermission>
  );
}
