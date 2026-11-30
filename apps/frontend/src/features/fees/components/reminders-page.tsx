"use client";

import { Plus, Send, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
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

import { feesApi, useFeesMutation, useReminderRules } from "../api";
import type { ReminderRule } from "../schemas";

export function RemindersPage() {
  const t = useTranslations("fees");
  const query = useReminderRules();
  const canEdit = usePermission("fees_reminder", "edit");
  const [rules, setRules] = useState<ReminderRule[]>([]);
  const save = useFeesMutation(feesApi.saveReminderRules);
  const run = useFeesMutation(feesApi.runReminders);
  useEffect(() => {
    if (query.data) setRules(query.data);
  }, [query.data]);

  const update = (index: number, patch: Partial<ReminderRule>) =>
    setRules((rs) => rs.map((r, i) => (i === index ? { ...r, ...patch } : r)));

  return (
    <RequirePermission perm="fees_reminder:view">
      <PageHeader
        title={t("reminders.title")}
        description={t("reminders.description")}
        actions={
          canEdit ? (
            <Button
              variant="outline"
              disabled={run.isPending}
              onClick={() =>
                run.mutate(undefined, {
                  onSuccess: (r) => toast.success(t("reminders.run_done", { ...r })),
                })
              }
            >
              <Send data-icon="inline-start" aria-hidden />
              {t("reminders.run_now")}
            </Button>
          ) : null
        }
      />
      <Card>
        <CardHeader>
          <CardTitle>{t("reminders.rules")}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {query.isPending ? (
            <Skeleton className="h-32 w-full" />
          ) : query.error ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : (
            <>
              {rules.length === 0 ? (
                <p className="text-sm text-muted-foreground">{t("reminders.empty")}</p>
              ) : (
                <Table aria-label={t("reminders.rules")}>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{t("reminders.when")}</TableHead>
                      <TableHead>{t("reminders.days")}</TableHead>
                      <TableHead>{t("reminders.email")}</TableHead>
                      <TableHead>{t("reminders.sms")}</TableHead>
                      <TableHead>{t("active")}</TableHead>
                      <TableHead />
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {rules.map((r, i) => (
                      <TableRow key={`${r.kind}-${i}`}>
                        <TableCell>
                          <Select
                            value={r.kind}
                            disabled={!canEdit}
                            onValueChange={(v) => update(i, { kind: v as ReminderRule["kind"] })}
                          >
                            <SelectTrigger className="w-40" aria-label={t("reminders.when")}>
                              <SelectValue />
                            </SelectTrigger>
                            <SelectContent>
                              <SelectItem value="before">{t("reminders.before")}</SelectItem>
                              <SelectItem value="after">{t("reminders.after")}</SelectItem>
                            </SelectContent>
                          </Select>
                        </TableCell>
                        <TableCell>
                          <Input
                            type="number"
                            min={0}
                            max={365}
                            className="w-24"
                            dir="ltr"
                            disabled={!canEdit}
                            aria-label={t("reminders.days")}
                            value={r.days}
                            onChange={(e) => update(i, { days: Number(e.target.value || 0) })}
                          />
                        </TableCell>
                        <TableCell>
                          <Checkbox
                            aria-label={t("reminders.email")}
                            disabled={!canEdit}
                            checked={r.send_email}
                            onCheckedChange={(on) => update(i, { send_email: on === true })}
                          />
                        </TableCell>
                        <TableCell>
                          <Checkbox
                            aria-label={t("reminders.sms")}
                            disabled={!canEdit}
                            checked={r.send_sms}
                            onCheckedChange={(on) => update(i, { send_sms: on === true })}
                          />
                        </TableCell>
                        <TableCell>
                          <Switch
                            aria-label={t("active")}
                            disabled={!canEdit}
                            checked={r.is_active}
                            onCheckedChange={(on) => update(i, { is_active: on })}
                          />
                        </TableCell>
                        <TableCell>
                          {canEdit ? (
                            <Button
                              variant="ghost"
                              size="icon"
                              aria-label={t("remove")}
                              onClick={() => setRules((rs) => rs.filter((_, j) => j !== i))}
                            >
                              <Trash2 aria-hidden />
                            </Button>
                          ) : null}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
              {canEdit ? (
                <div className="flex flex-wrap justify-between gap-2">
                  <Button
                    variant="outline"
                    onClick={() =>
                      setRules((rs) => [
                        ...rs,
                        {
                          kind: "before",
                          days: 7,
                          is_active: true,
                          send_email: true,
                          send_sms: false,
                        },
                      ])
                    }
                  >
                    <Plus data-icon="inline-start" aria-hidden />
                    {t("reminders.add")}
                  </Button>
                  <Button
                    disabled={save.isPending}
                    onClick={() =>
                      save.mutate(
                        rules.map(({ kind, days, is_active, send_email, send_sms }) => ({
                          kind,
                          days,
                          is_active,
                          send_email,
                          send_sms,
                        })),
                        { onSuccess: () => toast.success(t("saved")) },
                      )
                    }
                  >
                    {t("save")}
                  </Button>
                </div>
              ) : null}
              <p className="text-xs text-muted-foreground">{t("reminders.hint")}</p>
            </>
          )}
        </CardContent>
      </Card>
    </RequirePermission>
  );
}
