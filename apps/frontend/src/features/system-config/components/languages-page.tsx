"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, Plus, Star, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EntityFormDialog, SwitchField, TextField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, usePermission } from "@/lib/permissions";

import { systemConfigApi, useLanguageMutation, useLanguages } from "../api";
import { languageFormSchema, type Language, type LanguageFormValues } from "../schemas";
import { TranslationsEditor } from "./translations-editor";

const EMPTY: LanguageFormValues = {
  code: "",
  name: "",
  native_name: "",
  is_rtl: false,
  is_enabled: true,
};

function toForm(language: Language): LanguageFormValues {
  return {
    code: language.code,
    name: language.name,
    native_name: language.native_name ?? "",
    is_rtl: language.is_rtl,
    is_enabled: language.is_enabled,
  };
}

function LanguageDialog({
  open,
  language,
  onOpenChange,
}: {
  open: boolean;
  language: Language | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("systemConfig");
  const form = useForm<LanguageFormValues>({
    resolver: zodResolver(languageFormSchema),
    values: language ? toForm(language) : EMPTY,
  });
  const save = useLanguageMutation((values: LanguageFormValues) => {
    const native = values.native_name.trim() || null;
    return language
      ? systemConfigApi.updateLanguage(language.id, {
          name: values.name,
          native_name: native,
          is_rtl: values.is_rtl,
          is_enabled: values.is_enabled,
        })
      : systemConfigApi.createLanguage({ ...values, native_name: native });
  });

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={language ? t("edit_language", { name: language.name }) : t("add_language")}
      description={language ? undefined : t("add_language_hint")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(t("saved"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, ["code", "name", "native_name", "is_enabled"]),
        })
      }
    >
      <TextField
        control={form.control}
        name="code"
        label={t("language_code")}
        description={t("language_code_hint")}
        dir="ltr"
        required
        disabled={language !== null}
      />
      <TextField control={form.control} name="name" label={t("language_name")} required />
      <TextField control={form.control} name="native_name" label={t("native_name")} />
      <SwitchField
        control={form.control}
        name="is_rtl"
        label={t("rtl")}
        description={t("rtl_hint")}
      />
      <SwitchField
        control={form.control}
        name="is_enabled"
        label={t("offered_in_switcher")}
        disabled={language?.is_default ?? false}
      />
    </EntityFormDialog>
  );
}

function LanguagesTable() {
  const t = useTranslations("systemConfig");
  const table = useDataTableState({ defaultSort: "code" });
  const query = useLanguages(table.params);
  const canEdit = usePermission("language", "edit");
  const canDelete = usePermission("language", "delete");
  const [dialog, setDialog] = useState<{ open: boolean; language: Language | null }>({
    open: false,
    language: null,
  });
  const [deleting, setDeleting] = useState<Language | null>(null);
  const setDefault = useLanguageMutation((code: string) =>
    systemConfigApi.setDefaultLanguage(code),
  );
  const remove = useLanguageMutation((id: number) => systemConfigApi.deleteLanguage(id));

  const columns = useMemo<ColumnDef<Language>[]>(
    () => [
      {
        accessorKey: "code",
        header: t("language_code"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <span className="flex items-center gap-2 font-medium" dir="ltr">
            {row.original.code}
            {row.original.is_default ? <StatusBadge status="current" label={t("default")} /> : null}
          </span>
        ),
      },
      { accessorKey: "name", header: t("language_name"), enableSorting: true },
      {
        accessorKey: "native_name",
        header: t("native_name"),
        cell: ({ row }) => (
          <span dir={row.original.is_rtl ? "rtl" : "ltr"}>{row.original.native_name}</span>
        ),
      },
      {
        accessorKey: "is_rtl",
        header: t("rtl"),
        cell: ({ row }) => (row.original.is_rtl ? t("yes") : t("no")),
      },
      {
        accessorKey: "is_builtin",
        header: t("source"),
        cell: ({ row }) => (row.original.is_builtin ? t("bundled") : t("custom")),
      },
      { accessorKey: "override_count", header: t("translations") },
      {
        accessorKey: "is_enabled",
        header: t("status"),
        enableSorting: true,
        meta: { csv: (row: Language) => (row.is_enabled ? t("enabled") : t("disabled")) },
        cell: ({ row }) => (
          <StatusBadge status={row.original.is_enabled ? "enabled" : "disabled"} />
        ),
      },
    ],
    [t],
  );

  return (
    <div className="space-y-4">
      <Can perm="language:add">
        <Button onClick={() => setDialog({ open: true, language: null })}>
          <Plus aria-hidden />
          {t("add_language")}
        </Button>
      </Can>
      <DataTable
        label={t("languages_title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("edit"),
                icon: Pencil,
                hidden: !canEdit,
                onSelect: () => setDialog({ open: true, language: row }),
              },
              {
                label: t("make_default"),
                icon: Star,
                hidden: !canEdit || row.is_default || !row.is_enabled,
                onSelect: () =>
                  setDefault.mutate(row.code, {
                    onSuccess: () => toast.success(t("default_changed", { name: row.name })),
                  }),
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete || row.is_builtin || row.is_default,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <LanguageDialog
        open={dialog.open}
        language={dialog.language}
        onOpenChange={(open) => setDialog((current) => ({ ...current, open }))}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_language_title", { name: deleting?.name ?? "" })}
        description={t("delete_language_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("deleted"));
              setDeleting(null);
            },
            onError: () => setDeleting(null),
          })
        }
      />
    </div>
  );
}

export function LanguagesPage() {
  const t = useTranslations("systemConfig");
  return (
    <RequirePermission perm="language:view">
      <PageHeader title={t("languages_title")} description={t("languages_description")} />
      <Tabs defaultValue="languages" className="space-y-4">
        <TabsList>
          <TabsTrigger value="languages">{t("languages_tab")}</TabsTrigger>
          <TabsTrigger value="translations">{t("translations")}</TabsTrigger>
        </TabsList>
        <TabsContent value="languages">
          <LanguagesTable />
        </TabsContent>
        <TabsContent value="translations">
          <TranslationsEditor />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}
