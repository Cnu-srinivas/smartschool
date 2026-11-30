"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Pencil, PlayCircle, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { Controller, useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EntityFormDialog, TextField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { RichTextField } from "@/features/communications/components/rich-text-editor";
import {
  ClassSectionFilter,
  FilterSelect,
  SafeHtml,
  useClassSectionOptions,
} from "@/features/homework/components/shared";
import { VideoEmbed } from "@/features/lesson-plan/components/shared";
import { Can, useCan } from "@/lib/permissions";

import { downloadsApi, useDownloadsMutation, useVideos, type VideoBody } from "../api";
import {
  buildVideoFormSchema,
  type Video,
  type VideoFormValues,
  type VideoProvider,
} from "../schemas";

const EMPTY: VideoFormValues = { title: "", video_url: "", description: "", class_section_ids: [] };

function VideoFormDialog({
  open,
  video,
  onOpenChange,
}: {
  open: boolean;
  video: Video | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("downloads");
  const classSections = useClassSectionOptions();
  const form = useForm<VideoFormValues>({
    resolver: zodResolver(buildVideoFormSchema(t("invalid_video_url"))),
    defaultValues: EMPTY,
  });
  const save = useDownloadsMutation(({ id, body }: { id: number | null; body: VideoBody }) =>
    id ? downloadsApi.updateVideo(id, body) : downloadsApi.createVideo(body),
  );
  useEffect(() => {
    if (!open) return;
    form.reset(
      video
        ? {
            title: video.title,
            video_url: video.video_url,
            description: video.description ?? "",
            class_section_ids: video.class_sections.map((cs) => cs.id),
          }
        : EMPTY,
    );
  }, [open, video, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={video ? t("edit_video") : t("add_video")}
      description={t("video_form_description")}
      form={form}
      pending={save.isPending}
      className="sm:max-w-2xl"
      onSubmit={(values) =>
        save.mutate(
          {
            id: video?.id ?? null,
            body: {
              title: values.title.trim(),
              video_url: values.video_url.trim(),
              description: values.description || null,
              class_section_ids: values.class_section_ids,
            },
          },
          {
            onSuccess: () => {
              toast.success(video ? t("saved") : t("video_added"));
              onOpenChange(false);
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, ["title", "video_url", "class_section_ids"]),
          },
        )
      }
    >
      <TextField control={form.control} name="title" label={t("title")} required />
      <TextField
        control={form.control}
        name="video_url"
        label={t("video_url")}
        description={t("video_url_hint")}
        type="url"
        dir="ltr"
        required
      />
      <RichTextField control={form.control} name="description" label={t("description")} />
      <Controller
        control={form.control}
        name="class_section_ids"
        render={({ field, fieldState }) => (
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">
              {t("class_sections")} <span className="text-destructive">*</span>
            </legend>
            <div className="grid max-h-48 grid-cols-2 gap-2 overflow-y-auto rounded-md border p-2 sm:grid-cols-3">
              {classSections.map((cs) => {
                const id = Number(cs.value);
                const checked = field.value.includes(id);
                return (
                  <label key={cs.value} className="flex items-center gap-2 text-sm">
                    <Checkbox
                      checked={checked}
                      onCheckedChange={(on) =>
                        field.onChange(
                          on ? [...field.value, id] : field.value.filter((v) => v !== id),
                        )
                      }
                    />
                    {cs.label}
                  </label>
                );
              })}
            </div>
            {fieldState.error ? (
              <p className="text-sm text-destructive">{t("need_class_section")}</p>
            ) : null}
          </fieldset>
        )}
      />
    </EntityFormDialog>
  );
}

export function VideoPlayerDialog({
  video,
  onOpenChange,
}: {
  video: { title: string; embed_url: string; description: string | null } | null;
  onOpenChange: (open: boolean) => void;
}) {
  return (
    <Dialog open={video !== null} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{video?.title}</DialogTitle>
          <DialogDescription className="sr-only">{video?.title}</DialogDescription>
        </DialogHeader>
        {video ? (
          <div className="space-y-3">
            <VideoEmbed src={video.embed_url} title={video.title} />
            <SafeHtml html={video.description} />
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

export function VideoThumb({ url, title }: { url: string | null; title: string }) {
  if (!url)
    return (
      <div className="flex aspect-video w-24 items-center justify-center rounded bg-muted">
        <PlayCircle className="size-6 text-muted-foreground" aria-hidden />
      </div>
    );
  return (
    // eslint-disable-next-line @next/next/no-img-element -- provider thumbnail derived by the server
    <img src={url} alt={title} className="aspect-video w-24 rounded object-cover" loading="lazy" />
  );
}

export function VideosPage() {
  const t = useTranslations("downloads");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [classSectionId, setClassSectionId] = useState<number | undefined>();
  const [provider, setProvider] = useState<VideoProvider | undefined>();
  const query = useVideos({ ...table.params, class_section_id: classSectionId, provider });
  const [editing, setEditing] = useState<Video | null | undefined>(undefined);
  const [playing, setPlaying] = useState<Video | null>(null);
  const [deleting, setDeleting] = useState<Video | null>(null);
  const remove = useDownloadsMutation((id: number) => downloadsApi.deleteVideo(id));

  const columns = useMemo<ColumnDef<Video>[]>(
    () => [
      {
        id: "thumbnail",
        header: t("preview"),
        enableHiding: false,
        cell: ({ row }) => (
          <button
            type="button"
            aria-label={t("play", { title: row.original.title })}
            onClick={() => setPlaying(row.original)}
          >
            <VideoThumb url={row.original.thumbnail_url} title={row.original.title} />
          </button>
        ),
      },
      { accessorKey: "title", header: t("title"), enableSorting: true },
      {
        accessorKey: "provider",
        header: t("provider"),
        meta: { csv: (row: Video) => t(`providers.${row.provider}`) },
        cell: ({ row }) => t(`providers.${row.original.provider}`),
      },
      {
        id: "class_sections",
        header: t("class_sections"),
        accessorFn: (row) => row.class_sections.map((cs) => cs.label).join(", "),
      },
      { accessorKey: "video_url", header: t("video_url") },
    ],
    [t],
  );

  return (
    <RequirePermission perm="video_tutorial:view">
      <PageHeader
        title={t("video_tutorials")}
        description={t("video_tutorials_description")}
        actions={
          <Can perm="video_tutorial:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_video")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("video_tutorials")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="video-tutorials"
        toolbar={
          <>
            <ClassSectionFilter
              label={t("class_section")}
              allLabel={t("all_classes")}
              value={classSectionId}
              onChange={(v) => {
                setClassSectionId(v);
                table.resetPage();
              }}
            />
            <FilterSelect
              label={t("provider")}
              allLabel={t("all_providers")}
              value={provider}
              onChange={(v) => {
                setProvider(v as VideoProvider | undefined);
                table.resetPage();
              }}
              options={[
                { value: "youtube", label: t("providers.youtube") },
                { value: "vimeo", label: t("providers.vimeo") },
              ]}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("watch"), icon: PlayCircle, onSelect: () => setPlaying(row) },
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("video_tutorial:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("video_tutorial:delete"),
              },
            ]}
          />
        )}
      />
      <VideoFormDialog
        open={editing !== undefined}
        video={editing ?? null}
        onOpenChange={(o) => !o && setEditing(undefined)}
      />
      <VideoPlayerDialog video={playing} onOpenChange={(o) => !o && setPlaying(null)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDeleting(null)}
          title={t("delete_video_title", { name: deleting.title })}
          description={t("delete_video_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
