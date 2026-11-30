"use client";

import { Loader2, Save } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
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
import {
  CORE_MODULES,
  MODULES,
  MODULE_LABELS,
  PORTAL_FEATURES,
  type ModuleKey,
  type PortalFeatureKey,
} from "@/config/resources";
import { usePermission } from "@/lib/permissions";

import { useModuleSettings, useUpdateModules } from "../api";
import type { ModuleSettings } from "../schemas";

type Toggles<K extends string> = Record<K, boolean>;

function fill<K extends string>(
  keys: readonly K[],
  source: Partial<Record<K, boolean>>,
): Toggles<K> {
  return Object.fromEntries(keys.map((k) => [k, source[k] !== false])) as Toggles<K>;
}

const FEATURE_KEYS = PORTAL_FEATURES.map((f) => f.key);

function ModulesEditor({ settings }: { settings: ModuleSettings }) {
  const t = useTranslations("settings");
  const tModules = useTranslations("modules");
  const canEdit = usePermission("module_setting", "edit");
  const mutation = useUpdateModules();
  const initial = useMemo(
    () => ({
      modules: fill<ModuleKey>(MODULES, settings.modules),
      student: fill<PortalFeatureKey>(FEATURE_KEYS, settings.student_portal),
      parent: fill<PortalFeatureKey>(FEATURE_KEYS, settings.parent_portal),
    }),
    [settings],
  );
  const [state, setState] = useState(initial);
  useEffect(() => setState(initial), [initial]);
  const dirty = JSON.stringify(state) !== JSON.stringify(initial);
  const label = (key: ModuleKey) => (tModules.has(key) ? tModules(key) : MODULE_LABELS[key]);

  const save = () =>
    mutation.mutate(
      { modules: state.modules, student_portal: state.student, parent_portal: state.parent },
      { onSuccess: () => toast.success(t("modules_saved")) },
    );

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{t("modules")}</CardTitle>
          <CardDescription>{t("modules_description")}</CardDescription>
        </CardHeader>
        <CardContent className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          {MODULES.map((key) => {
            const core = CORE_MODULES.includes(key);
            const id = `module-${key}`;
            return (
              <div
                key={key}
                className="flex items-center justify-between gap-4 rounded-lg border p-3"
              >
                <div className="space-y-0.5">
                  <Label htmlFor={id}>{label(key)}</Label>
                  {core ? (
                    <p className="text-xs text-muted-foreground">{t("core_module")}</p>
                  ) : null}
                </div>
                <Switch
                  id={id}
                  checked={core || state.modules[key]}
                  disabled={!canEdit || core}
                  onCheckedChange={(on) =>
                    setState((s) => ({ ...s, modules: { ...s.modules, [key]: on } }))
                  }
                />
              </div>
            );
          })}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t("portal_features")}</CardTitle>
          <CardDescription>{t("portal_features_description")}</CardDescription>
        </CardHeader>
        <CardContent>
          <div className="overflow-x-auto rounded-lg border">
            <Table aria-label={t("portal_features")}>
              <TableHeader className="bg-muted/50">
                <TableRow>
                  <TableHead>{t("feature")}</TableHead>
                  <TableHead className="w-28 text-center">{t("student_panel")}</TableHead>
                  <TableHead className="w-28 text-center">{t("parent_panel")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {PORTAL_FEATURES.map((feature) => {
                  const moduleOff = feature.module !== null && !state.modules[feature.module];
                  const name = t.has(`feature_${feature.key}`)
                    ? t(`feature_${feature.key}`)
                    : feature.label;
                  return (
                    <TableRow key={feature.key}>
                      <TableCell>
                        {name}
                        {moduleOff ? (
                          <span className="ms-2 text-xs text-muted-foreground">
                            ({t("module_off")})
                          </span>
                        ) : null}
                      </TableCell>
                      {(["student", "parent"] as const).map((panel) => (
                        <TableCell key={panel} className="text-center">
                          <Switch
                            checked={state[panel][feature.key]}
                            disabled={!canEdit}
                            aria-label={t("feature_toggle", {
                              feature: name,
                              panel: t(`${panel}_panel`),
                            })}
                            onCheckedChange={(on) =>
                              setState((s) => ({
                                ...s,
                                [panel]: { ...s[panel], [feature.key]: on },
                              }))
                            }
                          />
                        </TableCell>
                      ))}
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </div>
        </CardContent>
      </Card>

      {canEdit ? (
        <div className="sticky bottom-0 flex justify-end gap-2 border-t bg-background/95 py-3 backdrop-blur">
          <Button
            variant="outline"
            disabled={!dirty || mutation.isPending}
            onClick={() => setState(initial)}
          >
            {t("discard")}
          </Button>
          <Button disabled={!dirty || mutation.isPending} onClick={save}>
            {mutation.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : (
              <Save data-icon="inline-start" aria-hidden />
            )}
            {t("save")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

export function ModulesPage() {
  const t = useTranslations("settings");
  const query = useModuleSettings();
  return (
    <RequirePermission perm="module_setting:view">
      <PageHeader title={t("modules_title")} description={t("modules_page_description")} />
      {query.isPending ? (
        <Skeleton className="h-96 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <ModulesEditor settings={query.data} />
      )}
    </RequirePermission>
  );
}
