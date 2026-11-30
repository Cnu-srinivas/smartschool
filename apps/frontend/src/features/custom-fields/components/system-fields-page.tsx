"use client";

import { Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Switch } from "@/components/ui/switch";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { usePermission } from "@/lib/permissions";

import { customFieldsApi, useCustomFieldMutation, useSystemFields } from "../api";
import { CUSTOM_FIELD_ENTITIES, type CustomFieldEntity, type SystemField } from "../schemas";

export function SystemFieldsPage() {
  const t = useTranslations("customFields");
  const [entity, setEntity] = useState<CustomFieldEntity>("student");
  return (
    <RequirePermission perm="system_field:view">
      <PageHeader title={t("system_title")} description={t("system_description")} />
      <Tabs value={entity} onValueChange={(v) => setEntity(v as CustomFieldEntity)}>
        <TabsList>
          {CUSTOM_FIELD_ENTITIES.map((e) => (
            <TabsTrigger key={e} value={e}>
              {t(`entities.${e}`)}
            </TabsTrigger>
          ))}
        </TabsList>
        {CUSTOM_FIELD_ENTITIES.map((e) => (
          <TabsContent key={e} value={e} className="pt-4">
            <SystemFieldsEditor entity={e} />
          </TabsContent>
        ))}
      </Tabs>
    </RequirePermission>
  );
}

export function SystemFieldsEditor({ entity }: { entity: CustomFieldEntity }) {
  const t = useTranslations("customFields");
  const query = useSystemFields(entity);
  const canEdit = usePermission("system_field", "edit");
  const [draft, setDraft] = useState<SystemField[]>([]);
  const save = useCustomFieldMutation((fields: SystemField[]) =>
    customFieldsApi.updateSystemFields(
      entity,
      fields.map((f) => ({ key: f.key, is_enabled: f.is_enabled, is_required: f.is_required })),
    ),
  );
  useEffect(() => {
    if (query.data) setDraft(query.data.fields);
  }, [query.data]);

  const groups = useMemo(() => {
    const out = new Map<string, SystemField[]>();
    for (const field of draft) out.set(field.group, [...(out.get(field.group) ?? []), field]);
    return [...out.entries()];
  }, [draft]);
  const dirty = JSON.stringify(draft) !== JSON.stringify(query.data?.fields ?? []);

  if (query.isPending) return <Skeleton className="h-64 w-full" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;

  const update = (key: string, patch: Partial<SystemField>) =>
    setDraft((fields) =>
      fields.map((f) => {
        if (f.key !== key) return f;
        const next = { ...f, ...patch };
        if (!next.is_enabled) next.is_required = false;
        return next;
      }),
    );

  return (
    <div className="space-y-4">
      {groups.map(([group, fields]) => (
        <Card key={group}>
          <CardHeader>
            <CardTitle className="text-base">{t(`groups.${group}`)}</CardTitle>
          </CardHeader>
          <CardContent>
            <table className="w-full text-sm">
              <caption className="sr-only">{t(`groups.${group}`)}</caption>
              <thead>
                <tr className="text-muted-foreground">
                  <th scope="col" className="py-2 text-start font-medium">
                    {t("field")}
                  </th>
                  <th scope="col" className="w-24 py-2 text-center font-medium">
                    {t("shown")}
                  </th>
                  <th scope="col" className="w-24 py-2 text-center font-medium">
                    {t("required")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {fields.map((f) => {
                  const label = t(`system_keys.${f.key}`);
                  return (
                    <tr key={f.key}>
                      <th scope="row" className="py-2 text-start font-normal">
                        {label}
                      </th>
                      <td className="py-2 text-center">
                        <Switch
                          checked={f.is_enabled}
                          disabled={!canEdit}
                          aria-label={t("shown_named", { field: label })}
                          onCheckedChange={(checked) => update(f.key, { is_enabled: checked })}
                        />
                      </td>
                      <td className="py-2 text-center">
                        {f.can_require ? (
                          <Switch
                            checked={f.is_required}
                            disabled={!canEdit || !f.is_enabled}
                            aria-label={t("required_named", { field: label })}
                            onCheckedChange={(checked) => update(f.key, { is_required: checked })}
                          />
                        ) : (
                          <span className="text-muted-foreground" aria-label={t("not_applicable")}>
                            —
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </CardContent>
        </Card>
      ))}
      {canEdit ? (
        <div className="flex justify-end gap-2">
          <Button
            variant="outline"
            disabled={!dirty || save.isPending}
            onClick={() => setDraft(query.data.fields)}
          >
            {t("reset")}
          </Button>
          <Button
            disabled={!dirty || save.isPending}
            onClick={() => save.mutate(draft, { onSuccess: () => toast.success(t("saved")) })}
          >
            {save.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : null}
            {t("save")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}
