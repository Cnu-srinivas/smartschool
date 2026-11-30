"use client";

import { ArrowLeft, Info, Loader2, Pencil, Save, Search } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { InputGroup, InputGroupAddon, InputGroupInput } from "@/components/ui/input-group";
import { Skeleton } from "@/components/ui/skeleton";
import { useAuth } from "@/lib/auth/auth-provider";
import { usePermission } from "@/lib/permissions";

import { usePermissionCatalog, useRole, useSetRolePermissions } from "../api";
import { allCatalogKeys } from "../permission-matrix-utils";
import type { CatalogModule, Role } from "../schemas";
import { PermissionMatrix } from "./permission-matrix";
import { RoleFormDialog } from "./role-form-dialog";
import { RoleTypeBadge } from "./roles-page";

function sameSet(a: ReadonlySet<string>, b: ReadonlySet<string>): boolean {
  if (a.size !== b.size) return false;
  for (const item of a) if (!b.has(item)) return false;
  return true;
}

function Editor({ role, catalog }: { role: Role; catalog: CatalogModule[] }) {
  const t = useTranslations("roles");
  const { me, reloadMe } = useAuth();
  const canEdit = usePermission("role", "edit");
  const save = useSetRolePermissions(role.id);
  const initialSet = useMemo(() => new Set(role.permissions), [role.permissions]);
  const everything = useMemo(() => new Set(allCatalogKeys(catalog)), [catalog]);
  const [selected, setSelected] = useState<Set<string>>(() => new Set(role.permissions));
  const [filter, setFilter] = useState("");

  useEffect(() => setSelected(new Set(role.permissions)), [role.permissions]);

  const readOnly = role.is_superadmin || !canEdit;
  const dirty = !sameSet(selected, initialSet);
  const shown = role.is_superadmin ? everything : selected;

  return (
    <div className="space-y-4">
      {role.is_superadmin ? (
        <Alert>
          <Info aria-hidden />
          <AlertDescription>{t("superadmin_readonly")}</AlertDescription>
        </Alert>
      ) : (
        <p className="text-sm text-muted-foreground">{t("matrix_hint")}</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <InputGroup className="w-full sm:max-w-xs">
          <InputGroupAddon>
            <Search aria-hidden />
          </InputGroupAddon>
          <InputGroupInput
            type="search"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            placeholder={t("filter_permissions")}
            aria-label={t("filter_permissions")}
          />
        </InputGroup>
        <span className="ms-auto text-sm text-muted-foreground" aria-live="polite">
          {t("selected_count", { count: shown.size })}
        </span>
      </div>
      <PermissionMatrix
        catalog={catalog}
        value={shown}
        onChange={setSelected}
        readOnly={readOnly}
        filter={filter}
      />
      {!readOnly ? (
        <div className="sticky bottom-0 flex justify-end gap-2 border-t bg-background/95 py-3 backdrop-blur">
          <Button
            variant="outline"
            disabled={!dirty || save.isPending}
            onClick={() => setSelected(new Set(role.permissions))}
          >
            {t("discard")}
          </Button>
          <Button
            disabled={!dirty || save.isPending}
            onClick={() =>
              save.mutate([...selected].sort(), {
                onSuccess: () => {
                  toast.success(t("permissions_saved"));
                  if (me?.role?.id === role.id) void reloadMe();
                },
              })
            }
          >
            {save.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : (
              <Save data-icon="inline-start" aria-hidden />
            )}
            {t("save_permissions")}
          </Button>
        </div>
      ) : null}
    </div>
  );
}

export function RolePermissionsPage({ roleId }: { roleId: number }) {
  const t = useTranslations("roles");
  const tCommon = useTranslations("common");
  const canEdit = usePermission("role", "edit");
  const role = useRole(roleId);
  const catalog = usePermissionCatalog();
  const [editing, setEditing] = useState(false);

  const error = role.error ?? catalog.error;
  const loading = role.isPending || catalog.isPending;

  return (
    <RequirePermission perm="role:view">
      <PageHeader
        title={role.data ? t("permissions_for", { name: role.data.name }) : t("permissions")}
        description={role.data?.description ?? undefined}
        actions={
          <>
            {role.data ? <RoleTypeBadge role={role.data} /> : null}
            {role.data && canEdit && !role.data.is_superadmin ? (
              <Button variant="outline" onClick={() => setEditing(true)}>
                <Pencil data-icon="inline-start" aria-hidden />
                {tCommon("edit")}
              </Button>
            ) : null}
            <Button variant="ghost" asChild>
              <Link href="/admin/settings/roles">
                <ArrowLeft className="rtl:rotate-180" data-icon="inline-start" aria-hidden />
                {t("back_to_roles")}
              </Link>
            </Button>
          </>
        }
      />
      {error ? (
        <ErrorState
          error={error}
          onRetry={() => {
            void role.refetch();
            void catalog.refetch();
          }}
        />
      ) : loading ? (
        <div className="space-y-2" aria-busy>
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      ) : role.data && catalog.data ? (
        <Editor role={role.data} catalog={catalog.data} />
      ) : null}
      <RoleFormDialog open={editing} onOpenChange={setEditing} role={role.data ?? null} />
    </RequirePermission>
  );
}
