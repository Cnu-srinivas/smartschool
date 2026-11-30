"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { ExternalLink, Lock, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { EntityFormSheet, TextField, TextareaField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { RichTextField } from "@/features/communications/components/rich-text-editor";
import { Can, usePermission } from "@/lib/permissions";

import { cmsApi, cmsKeys, useCmsMutation, useCmsPage, useCmsPages, type PageInput } from "../api";
import {
  nullIfBlank,
  pageFormSchema,
  type CmsContentState,
  type CmsPage,
  type CmsPageListItem,
  type PageFormValues,
} from "../schemas";
import { fromLocalInput, toLocalInput } from "../utils";
import { MediaPickerField } from "./media-picker";
import { ContentStateBadge, PublishFields, StateFilter, useCmsMessages } from "./shared";

const EMPTY: PageFormValues = {
  title: "",
  slug: "",
  body_html: "",
  seo_title: "",
  seo_description: "",
  featured_media_id: null,
  status: "draft",
  publish_at: "",
};

function toForm(page: CmsPage): PageFormValues {
  return {
    title: page.title,
    slug: page.slug,
    body_html: page.body_html,
    seo_title: page.seo_title ?? "",
    seo_description: page.seo_description ?? "",
    featured_media_id: page.featured_media_id,
    status: page.status,
    publish_at: toLocalInput(page.publish_at),
  };
}

export function toPageInput(values: PageFormValues, isSystem: boolean): PageInput {
  return {
    title: values.title.trim(),
    ...(isSystem ? {} : { slug: nullIfBlank(values.slug) }),
    body_html: values.body_html,
    seo_title: nullIfBlank(values.seo_title),
    seo_description: nullIfBlank(values.seo_description),
    featured_media_id: values.featured_media_id,
    status: values.status,
    publish_at: fromLocalInput(values.publish_at),
  };
}

function PageFormSheet({
  open,
  onOpenChange,
  pageId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  pageId: number | null;
}) {
  const t = useTranslations("cms");
  const msg = useCmsMessages();
  const schema = useMemo(() => pageFormSchema(msg), [msg]);
  const detail = useCmsPage(open ? pageId : null);
  const page = pageId === null ? null : (detail.data ?? null);
  const isSystem = Boolean(page?.system_key);
  const form = useForm<PageFormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });
  const save = useCmsMutation(
    (body: PageInput) => (page ? cmsApi.updatePage(page.id, body) : cmsApi.createPage(body)),
    [cmsKeys.pages(), cmsKeys.linkOptions()],
  );

  useEffect(() => {
    if (!open) return;
    form.reset(page ? toForm(page) : EMPTY);
  }, [open, page, form]);

  const loading = pageId !== null && detail.isPending;

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={pageId === null ? t("new_page") : t("edit_page")}
      form={form}
      pending={save.isPending || loading}
      className="sm:max-w-2xl"
      onSubmit={(values) =>
        save.mutate(toPageInput(values, isSystem), {
          onSuccess: () => {
            toast.success(pageId === null ? t("page_created") : t("saved"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, [
              "title",
              "slug",
              "body_html",
              "seo_title",
              "seo_description",
              "publish_at",
            ]),
        })
      }
    >
      {loading ? (
        <Skeleton className="h-64 w-full" />
      ) : (
        <>
          <TextField control={form.control} name="title" label={t("title")} required />
          <TextField
            control={form.control}
            name="slug"
            label={t("slug")}
            description={isSystem ? t("system_slug_hint") : t("slug_hint")}
            disabled={isSystem}
            dir="ltr"
          />
          <RichTextField control={form.control} name="body_html" label={t("content")} />
          <MediaPickerField
            form={form}
            name="featured_media_id"
            label={t("featured_image")}
            initial={page?.featured_media ?? null}
          />
          <PublishFields form={form} />
          <fieldset className="space-y-4 rounded-md border p-3">
            <legend className="px-1 text-sm font-medium">{t("seo")}</legend>
            <TextField
              control={form.control}
              name="seo_title"
              label={t("seo_title")}
              description={t("seo_title_hint")}
            />
            <TextareaField
              control={form.control}
              name="seo_description"
              label={t("seo_description")}
              description={t("seo_description_hint")}
            />
          </fieldset>
        </>
      )}
    </EntityFormSheet>
  );
}

export function PagesPage() {
  const t = useTranslations("cms");
  const table = useDataTableState({ defaultSort: "title" });
  const [state, setState] = useState<CmsContentState | "all">("all");
  const query = useCmsPages({ ...table.params, state: state === "all" ? undefined : state });
  const canEdit = usePermission("cms_page", "edit");
  const canDelete = usePermission("cms_page", "delete");
  const [editing, setEditing] = useState<number | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [deleting, setDeleting] = useState<CmsPageListItem | null>(null);
  const remove = useCmsMutation((id: number) => cmsApi.deletePage(id), [cmsKeys.pages()]);

  const columns = useMemo<ColumnDef<CmsPageListItem>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="flex items-center gap-2">
            <span className="font-medium">{row.original.title}</span>
            {row.original.system_key ? (
              <Badge variant="outline" className="gap-1">
                <Lock className="size-3" aria-hidden />
                {t("system_page")}
              </Badge>
            ) : null}
          </div>
        ),
      },
      {
        accessorKey: "public_path",
        header: t("address"),
        cell: ({ row }) => (
          <code dir="ltr" className="text-xs">
            {row.original.public_path}
          </code>
        ),
      },
      {
        accessorKey: "state",
        header: t("state_label"),
        meta: { csv: (row) => t(`state.${row.state}`) },
        cell: ({ row }) => <ContentStateBadge state={row.original.state} />,
      },
      {
        accessorKey: "updated_at",
        header: t("updated"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.updated_at} withTime />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="cms_page:view">
      <PageHeader
        title={t("pages")}
        description={t("pages_description")}
        actions={
          <Can perm="cms_page:add">
            <Button
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              <Plus aria-hidden />
              {t("new_page")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("pages")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="cms-pages"
        emptyState={<EmptyState title={t("no_pages")} />}
        toolbar={
          <StateFilter
            value={state}
            onChange={(v) => {
              setState(v);
              table.resetPage();
            }}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("edit"),
                icon: Pencil,
                hidden: !canEdit,
                onSelect: () => {
                  setEditing(row.id);
                  setFormOpen(true);
                },
              },
              {
                label: t("view_on_site"),
                icon: ExternalLink,
                hidden: row.state !== "published",
                onSelect: () => window.open(row.public_path, "_blank", "noopener,noreferrer"),
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete || row.system_key !== null,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <PageFormSheet open={formOpen} onOpenChange={setFormOpen} pageId={editing} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_title", { title: deleting?.title ?? "" })}
        description={t("delete_page_description")}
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
    </RequirePermission>
  );
}
