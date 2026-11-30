"use client";

import { useTranslations } from "next-intl";
import { Fragment, useMemo } from "react";

import { Checkbox } from "@/components/ui/checkbox";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

import {
  MATRIX_ACTIONS,
  checkState,
  filterCatalog,
  key,
  moduleKeys,
  resourceKeys,
  setKeys,
  togglePermission,
} from "../permission-matrix-utils";
import type { CatalogModule } from "../schemas";

interface PermissionMatrixProps {
  catalog: readonly CatalogModule[];
  value: ReadonlySet<string>;
  onChange: (next: Set<string>) => void;
  readOnly?: boolean;
  filter?: string;
}

/** Module-grouped view/add/edit/delete checkbox grid with row and module "select all". */
export function PermissionMatrix({
  catalog,
  value,
  onChange,
  readOnly = false,
  filter = "",
}: PermissionMatrixProps) {
  const t = useTranslations("roles");
  const tModules = useTranslations("modules");
  const modules = useMemo(() => filterCatalog(catalog, filter), [catalog, filter]);

  if (modules.length === 0) {
    return (
      <p className="py-8 text-center text-sm text-muted-foreground">{t("no_permissions_match")}</p>
    );
  }

  return (
    <div className="overflow-x-auto rounded-lg border">
      <Table aria-label={t("permissions")}>
        <TableHeader className="bg-muted/50">
          <TableRow>
            <TableHead className="min-w-56">{t("resource")}</TableHead>
            {MATRIX_ACTIONS.map((action) => (
              <TableHead key={action} className="w-20 text-center">
                {t(`action_${action}`)}
              </TableHead>
            ))}
            <TableHead className="w-20 text-center">{t("all")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {modules.map((module) => {
            const keys = moduleKeys(module);
            const label = tModules.has(module.key) ? tModules(module.key) : module.label;
            return (
              <Fragment key={module.key}>
                <TableRow className="bg-muted/30 hover:bg-muted/30">
                  <TableCell colSpan={MATRIX_ACTIONS.length + 1} className="font-semibold">
                    {label}
                  </TableCell>
                  <TableCell className="text-center">
                    <Checkbox
                      checked={checkState(keys, value)}
                      disabled={readOnly}
                      onCheckedChange={(checked) =>
                        onChange(setKeys(value, keys, checked === true))
                      }
                      aria-label={t("select_module", { module: label })}
                    />
                  </TableCell>
                </TableRow>
                {module.resources.map((resource) => {
                  const rowKeys = resourceKeys(resource);
                  return (
                    <TableRow key={resource.key}>
                      <TableCell className="ps-6">
                        <span>{resource.label}</span>
                        <span className="ms-2 font-mono text-xs text-muted-foreground" dir="ltr">
                          {resource.key}
                        </span>
                      </TableCell>
                      {MATRIX_ACTIONS.map((action) => (
                        <TableCell key={action} className="text-center">
                          {resource.actions.includes(action) ? (
                            <Checkbox
                              checked={value.has(key(resource.key, action))}
                              disabled={readOnly}
                              onCheckedChange={(checked) =>
                                onChange(
                                  togglePermission(value, resource, action, checked === true),
                                )
                              }
                              aria-label={t("permission_label", {
                                action: t(`action_${action}`),
                                resource: resource.label,
                              })}
                            />
                          ) : (
                            <span className="text-muted-foreground" aria-hidden>
                              —
                            </span>
                          )}
                        </TableCell>
                      ))}
                      <TableCell className="text-center">
                        <Checkbox
                          checked={checkState(rowKeys, value)}
                          disabled={readOnly}
                          onCheckedChange={(checked) =>
                            onChange(setKeys(value, rowKeys, checked === true))
                          }
                          aria-label={t("select_row", { resource: resource.label })}
                        />
                      </TableCell>
                    </TableRow>
                  );
                })}
              </Fragment>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
