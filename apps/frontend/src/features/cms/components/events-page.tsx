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
import {
  DateField,
  EntityFormSheet,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { RichTextField } from "@/features/communications/components/rich-text-editor";
import { Can, usePermission } from "@/lib/permissions";

import {
  cmsApi,
  cmsKeys,
  useCmsEvent,
  useCmsEvents,
  useCmsMutation,
  type EventInput,
} from "../api";
import {
  eventFormSchema,
  nullIfBlank,
  type CmsContentState,
  type CmsEvent,
  type CmsEventListItem,
  type EventFormValues,
} from "../schemas";
import { fromLocalInput, toLocalInput } from "../utils";
import { MediaPickerField } from "./media-picker";
import { ContentStateBadge, PublishFields, StateFilter, useCmsMessages } from "./shared";

const EMPTY: EventFormValues = {
  title: "",
  slug: "",
  summary: "",
  body_html: "",
  venue: "",
  start_date: "",
  end_date: "",
  image_media_id: null,
  status: "draft",
  publish_at: "",
};

function toForm(item: CmsEvent): EventFormValues {
  return {
    title: item.title,
    slug: item.slug,
    summary: item.summary ?? "",
    body_html: item.body_html,
    venue: item.venue ?? "",
    start_date: item.start_date,
    end_date: item.end_date,
    image_media_id: item.image_media_id,
    status: item.status,
    publish_at: toLocalInput(item.publish_at),
  };
}

function toInput(values: EventFormValues): EventInput {
  return {
    title: values.title.trim(),
    slug: nullIfBlank(values.slug),
    summary: nullIfBlank(values.summary),
    body_html: values.body_html,
    venue: nullIfBlank(values.venue),
    start_date: values.start_date,
    end_date: values.end_date,
    image_media_id: values.image_media_id,
    status: values.status,
    publish_at: fromLocalInput(values.publish_at),
  };
}

function EventFormSheet({
  open,
  onOpenChange,
  eventId,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  eventId: number | null;
}) {
  const t = useTranslations("cms");
  const msg = useCmsMessages();
  const schema = useMemo(() => eventFormSchema(msg), [msg]);
  const detail = useCmsEvent(open ? eventId : null);
  const item = eventId === null ? null : (detail.data ?? null);
  const form = useForm<EventFormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });
  const save = useCmsMutation(
    (body: EventInput) => (item ? cmsApi.updateEvent(item.id, body) : cmsApi.createEvent(body)),
    [cmsKeys.events()],
  );

  useEffect(() => {
    if (open) form.reset(item ? toForm(item) : EMPTY);
  }, [open, item, form]);

  const loading = eventId !== null && detail.isPending;

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={eventId === null ? t("new_event") : t("edit_event")}
      form={form}
      pending={save.isPending || loading}
      className="sm:max-w-2xl"
      onSubmit={(values) =>
        save.mutate(toInput(values), {
          onSuccess: () => {
            toast.success(eventId === null ? t("event_created") : t("saved"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, [
              "title",
              "slug",
              "summary",
              "venue",
              "start_date",
              "end_date",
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
            description={t("slug_hint")}
            dir="ltr"
          />
          <div className="grid gap-4 sm:grid-cols-2">
            <DateField control={form.control} name="start_date" label={t("start_date")} required />
            <DateField control={form.control} name="end_date" label={t("end_date")} required />
          </div>
          <TextField control={form.control} name="venue" label={t("venue")} />
          <TextareaField control={form.control} name="summary" label={t("summary")} />
          <RichTextField control={form.control} name="body_html" label={t("content")} />
          <MediaPickerField
            form={form}
            name="image_media_id"
            label={t("image")}
            initial={item?.image ?? null}
          />
          <PublishFields form={form} />
        </>
      )}
    </EntityFormSheet>
  );
}

export function EventsPage() {
  const t = useTranslations("cms");
  const table = useDataTableState({ defaultSort: "-start_date" });
  const [state, setState] = useState<CmsContentState | "all">("all");
  const query = useCmsEvents({ ...table.params, state: state === "all" ? undefined : state });
  const canEdit = usePermission("cms_event", "edit");
  const canDelete = usePermission("cms_event", "delete");
  const [editing, setEditing] = useState<number | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [deleting, setDeleting] = useState<CmsEventListItem | null>(null);
  const remove = useCmsMutation((id: number) => cmsApi.deleteEvent(id), [cmsKeys.events()]);

  const columns = useMemo<ColumnDef<CmsEventListItem>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => <span className="font-medium">{row.original.title}</span>,
      },
      {
        accessorKey: "start_date",
        header: t("dates"),
        enableSorting: true,
        meta: { csv: (row) => `${row.start_date} – ${row.end_date}` },
        cell: ({ row }) => (
          <span className="whitespace-nowrap">
            <DateText value={row.original.start_date} />
            {row.original.end_date !== row.original.start_date ? (
              <>
                {" – "}
                <DateText value={row.original.end_date} />
              </>
            ) : null}
          </span>
        ),
      },
      { accessorKey: "venue", header: t("venue"), cell: ({ row }) => row.original.venue ?? "—" },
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
    <RequirePermission perm="cms_event:view">
      <PageHeader
        title={t("events")}
        description={t("events_description")}
        actions={
          <Can perm="cms_event:add">
            <Button
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              <Plus aria-hidden />
              {t("new_event")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("events")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="cms-events"
        emptyState={<EmptyState title={t("no_events")} />}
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
      <EventFormSheet open={formOpen} onOpenChange={setFormOpen} eventId={editing} />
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
