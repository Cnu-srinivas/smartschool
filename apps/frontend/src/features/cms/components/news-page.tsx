"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { ExternalLink, Pencil, Plus, Trash2 } from "lucide-react";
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
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { RichTextField } from "@/features/communications/components/rich-text-editor";
import { Can, usePermission } from "@/lib/permissions";

import {
  cmsApi,
  cmsKeys,
  useCmsMutation,
  useCmsNews,
  useCmsNewsList,
  type NewsInput,
} from "../api";
import {
  newsFormSchema,
  nullIfBlank,
  type CmsContentState,
  type CmsNews,
  type CmsNewsListItem,
  type NewsFormValues,
} from "../schemas";
import { fromLocalInput, toLocalInput } from "../utils";
import { MediaPickerField } from "./media-picker";
import {
  ContentStateBadge,
  DateTimeField,
  PublishFields,
  StateFilter,
  useCmsMessages,
} from "./shared";

const EMPTY: NewsFormValues = {
  title: "",
  slug: "",
  summary: "",
  body_html: "",
  image_media_id: null,
  status: "draft",
  publish_at: "",
  expires_at: "",
};

function toForm(item: CmsNews): NewsFormValues {
  return {
    title: item.title,
    slug: item.slug,
    summary: item.summary ?? "",
    body_html: item.body_html,
    image_media_id: item.image_media_id,
    status: item.status,
    publish_at: toLocalInput(item.publish_at),
    expires_at: toLocalInput(item.expires_at),
  };
}

function toInput(values: NewsFormValues): NewsInput {
  return {
    title: values.title.trim(),
    slug: nullIfBlank(values.slug),
    summary: nullIfBlank(values.summary),
    body_html: values.body_html,
    image_media_id: values.image_media_id,
    status: values.status,
    publish_at: fromLocalInput(values.publish_at),
    expires_at: fromLocalInput(values.expires_at),
  };
}

function NewsFormSheet({
  open,
  onOpenChange,
  newsId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  newsId: number | null;
}) {
  const t = useTranslations("cms");
  const msg = useCmsMessages();
  const schema = useMemo(() => newsFormSchema(msg), [msg]);
  const detail = useCmsNews(open ? newsId : null);
  const item = newsId === null ? null : (detail.data ?? null);
  const form = useForm<NewsFormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });
  const save = useCmsMutation(
    (body: NewsInput) => (item ? cmsApi.updateNews(item.id, body) : cmsApi.createNews(body)),
    [cmsKeys.news()],
  );

  useEffect(() => {
    if (open) form.reset(item ? toForm(item) : EMPTY);
  }, [open, item, form]);

  const loading = newsId !== null && detail.isPending;

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={newsId === null ? t("new_news") : t("edit_news")}
      form={form}
      pending={save.isPending || loading}
      className="sm:max-w-2xl"
      onSubmit={(values) =>
        save.mutate(toInput(values), {
          onSuccess: () => {
            toast.success(newsId === null ? t("news_created") : t("saved"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, [
              "title",
              "slug",
              "summary",
              "body_html",
              "publish_at",
              "expires_at",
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
            description={t("slug_hint")}
            dir="ltr"
          />
          <TextareaField
            control={form.control}
            name="summary"
            label={t("summary")}
            description={t("summary_hint")}
          />
          <RichTextField control={form.control} name="body_html" label={t("content")} />
          <MediaPickerField
            form={form}
            name="image_media_id"
            label={t("image")}
            initial={item?.image ?? null}
          />
          <PublishFields form={form} />
          <DateTimeField
            form={form}
            name="expires_at"
            label={t("expires_at")}
            description={t("expires_at_hint")}
          />
        </>
      )}
    </EntityFormSheet>
  );
}

export function NewsPage() {
  const t = useTranslations("cms");
  const table = useDataTableState({ defaultSort: "-publish_at" });
  const [state, setState] = useState<CmsContentState | "all">("all");
  const query = useCmsNewsList({ ...table.params, state: state === "all" ? undefined : state });
  const canEdit = usePermission("cms_news", "edit");
  const canDelete = usePermission("cms_news", "delete");
  const [editing, setEditing] = useState<number | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [deleting, setDeleting] = useState<CmsNewsListItem | null>(null);
  const remove = useCmsMutation((id: number) => cmsApi.deleteNews(id), [cmsKeys.news()]);

  const columns = useMemo<ColumnDef<CmsNewsListItem>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => <span className="font-medium">{row.original.title}</span>,
      },
      {
        accessorKey: "publish_at",
        header: t("published_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.publish_at} withTime />,
      },
      {
        accessorKey: "expires_at",
        header: t("expires_at"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.expires_at ? <DateText value={row.original.expires_at} withTime /> : "—",
      },
      {
        accessorKey: "state",
        header: t("state_label"),
        meta: { csv: (row) => t(`state.${row.state}`) },
        cell: ({ row }) => <ContentStateBadge state={row.original.state} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="cms_news:view">
      <PageHeader
        title={t("news")}
        description={t("news_description")}
        actions={
          <Can perm="cms_news:add">
            <Button
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              <Plus aria-hidden />
              {t("new_news")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("news")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="cms-news"
        emptyState={<EmptyState title={t("no_news")} />}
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
                hidden: !canDelete,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <NewsFormSheet open={formOpen} onOpenChange={setFormOpen} newsId={editing} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_title", { title: deleting?.title ?? "" })}
        description={t("delete_content_description")}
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
          })
        }
      />
    </RequirePermission>
  );
}
