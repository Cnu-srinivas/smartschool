"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import {
  ArrowLeft,
  ArrowRight,
  ExternalLink,
  ImagePlus,
  Images,
  Pencil,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { EntityFormSheet, TextField, TextareaField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Can, usePermission } from "@/lib/permissions";

import {
  cmsApi,
  cmsKeys,
  useCmsAlbum,
  useCmsAlbums,
  useCmsMutation,
  type AlbumInput,
} from "../api";
import {
  albumFormSchema,
  nullIfBlank,
  type AlbumFormValues,
  type CmsAlbum,
  type CmsAlbumImage,
  type CmsAlbumListItem,
  type CmsContentState,
} from "../schemas";
import { fromLocalInput, moveId, toLocalInput } from "../utils";
import { MediaPickerDialog, MediaPickerField } from "./media-picker";
import { ContentStateBadge, PublishFields, StateFilter, useCmsMessages } from "./shared";

const EMPTY: AlbumFormValues = {
  title: "",
  slug: "",
  description: "",
  cover_media_id: null,
  status: "draft",
  publish_at: "",
};

function toForm(album: CmsAlbum): AlbumFormValues {
  return {
    title: album.title,
    slug: album.slug,
    description: album.description ?? "",
    cover_media_id: album.cover_media_id,
    status: album.status,
    publish_at: toLocalInput(album.publish_at),
  };
}

function toInput(values: AlbumFormValues): AlbumInput {
  return {
    title: values.title.trim(),
    slug: nullIfBlank(values.slug),
    description: nullIfBlank(values.description),
    cover_media_id: values.cover_media_id,
    status: values.status,
    publish_at: fromLocalInput(values.publish_at),
  };
}

function AlbumFormSheet({
  open,
  onOpenChange,
  albumId,
  onCreated,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  albumId: number | null;
  onCreated: (album: CmsAlbum) => void;
}) {
  const t = useTranslations("cms");
  const msg = useCmsMessages();
  const schema = useMemo(() => albumFormSchema(msg), [msg]);
  const detail = useCmsAlbum(open ? albumId : null);
  const album = albumId === null ? null : (detail.data ?? null);
  const form = useForm<AlbumFormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });
  const save = useCmsMutation(
    (body: AlbumInput) => (album ? cmsApi.updateAlbum(album.id, body) : cmsApi.createAlbum(body)),
    [cmsKeys.albums()],
  );

  useEffect(() => {
    if (open) form.reset(album ? toForm(album) : EMPTY);
  }, [open, album, form]);

  const loading = albumId !== null && detail.isPending;

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={albumId === null ? t("new_album") : t("edit_album")}
      form={form}
      pending={save.isPending || loading}
      onSubmit={(values) =>
        save.mutate(toInput(values), {
          onSuccess: (saved) => {
            toast.success(albumId === null ? t("album_created") : t("saved"));
            onOpenChange(false);
            if (albumId === null) onCreated(saved);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, ["title", "slug", "description", "publish_at"]),
        })
      }
    >
      {loading ? (
        <Skeleton className="h-48 w-full" />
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
          <TextareaField control={form.control} name="description" label={t("description")} />
          <MediaPickerField
            form={form}
            name="cover_media_id"
            label={t("cover_image")}
            description={t("cover_image_hint")}
            initial={album?.cover_media_id ? album.cover : null}
          />
          <PublishFields form={form} />
        </>
      )}
    </EntityFormSheet>
  );
}

function ImageTile({
  image,
  index,
  count,
  canEdit,
  pending,
  onMove,
  onCaption,
  onRemove,
}: {
  image: CmsAlbumImage;
  index: number;
  count: number;
  canEdit: boolean;
  pending: boolean;
  onMove: (delta: -1 | 1) => void;
  onCaption: (caption: string) => void;
  onRemove: () => void;
}) {
  const t = useTranslations("cms");
  const [caption, setCaption] = useState(image.caption ?? "");
  useEffect(() => setCaption(image.caption ?? ""), [image.caption]);
  const name = image.media.title ?? t("image_n", { n: index + 1 });
  return (
    <li className="space-y-2 rounded-md border p-2">
      <div className="aspect-[4/3] overflow-hidden rounded bg-muted">
        {/* eslint-disable-next-line @next/next/no-img-element -- API-served public file */}
        <img src={image.media.url} alt={name} loading="lazy" className="size-full object-cover" />
      </div>
      {canEdit ? (
        <>
          <Input
            value={caption}
            maxLength={300}
            placeholder={t("caption")}
            aria-label={t("caption_for", { name })}
            onChange={(e) => setCaption(e.target.value)}
            onBlur={() => {
              if (caption !== (image.caption ?? "")) onCaption(caption);
            }}
          />
          <div className="flex justify-between">
            <div className="flex gap-1">
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="size-8"
                disabled={pending || index === 0}
                onClick={() => onMove(-1)}
                aria-label={t("move_earlier", { name })}
              >
                <ArrowLeft className="rtl:rotate-180" aria-hidden />
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                className="size-8"
                disabled={pending || index === count - 1}
                onClick={() => onMove(1)}
                aria-label={t("move_later", { name })}
              >
                <ArrowRight className="rtl:rotate-180" aria-hidden />
              </Button>
            </div>
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="size-8 text-destructive"
              disabled={pending}
              onClick={onRemove}
              aria-label={t("remove_from_album", { name })}
            >
              <X aria-hidden />
            </Button>
          </div>
        </>
      ) : image.caption ? (
        <p className="text-sm text-muted-foreground">{image.caption}</p>
      ) : null}
    </li>
  );
}

function AlbumImagesSheet({
  albumId,
  onOpenChange,
}: {
  albumId: number | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("cms");
  const canEdit = usePermission("cms_gallery", "edit");
  const query = useCmsAlbum(albumId);
  const [picking, setPicking] = useState(false);
  const invalidate = [cmsKeys.albums()];
  const add = useCmsMutation(
    (ids: number[]) => cmsApi.addAlbumImages(albumId ?? 0, ids),
    invalidate,
  );
  const order = useCmsMutation(
    (ids: number[]) => cmsApi.orderAlbumImages(albumId ?? 0, ids),
    invalidate,
  );
  const caption = useCmsMutation(
    ({ id, text }: { id: number; text: string }) =>
      cmsApi.captionAlbumImage(albumId ?? 0, id, nullIfBlank(text)),
    invalidate,
  );
  const remove = useCmsMutation(
    (id: number) => cmsApi.removeAlbumImage(albumId ?? 0, id),
    invalidate,
  );
  const album = query.data;
  const images = album?.images ?? [];
  const pending = add.isPending || order.isPending || remove.isPending;

  return (
    <Sheet open={albumId !== null} onOpenChange={onOpenChange}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-3xl">
        <SheetHeader>
          <SheetTitle>
            {album ? t("album_images_title", { title: album.title }) : t("images")}
          </SheetTitle>
          <SheetDescription>{t("album_images_description")}</SheetDescription>
        </SheetHeader>
        <div className="space-y-4 px-4 pb-6">
          {canEdit ? (
            <Button type="button" onClick={() => setPicking(true)} disabled={pending}>
              <ImagePlus aria-hidden />
              {t("add_images")}
            </Button>
          ) : null}
          {query.isPending ? (
            <Skeleton className="h-48 w-full" />
          ) : query.error ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : images.length === 0 ? (
            <EmptyState icon={Images} title={t("no_album_images")} />
          ) : (
            <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3" aria-label={t("images")}>
              {images.map((image, index) => (
                <ImageTile
                  key={image.id}
                  image={image}
                  index={index}
                  count={images.length}
                  canEdit={canEdit}
                  pending={pending}
                  onMove={(delta) => {
                    const next = moveId(
                      images.map((i) => i.id),
                      image.id,
                      delta,
                    );
                    if (next) order.mutate(next);
                  }}
                  onCaption={(text) =>
                    caption.mutate(
                      { id: image.id, text },
                      { onSuccess: () => toast.success(t("saved")) },
                    )
                  }
                  onRemove={() =>
                    remove.mutate(image.id, {
                      onSuccess: () => toast.success(t("image_removed")),
                    })
                  }
                />
              ))}
            </ul>
          )}
        </div>
        <MediaPickerDialog
          open={picking}
          onOpenChange={setPicking}
          multiple
          title={t("add_images")}
          onSelect={(media) =>
            add.mutate(
              media.map((m) => m.id),
              { onSuccess: () => toast.success(t("images_added", { count: media.length })) },
            )
          }
        />
      </SheetContent>
    </Sheet>
  );
}

export function GalleryPage() {
  const t = useTranslations("cms");
  const table = useDataTableState({ defaultSort: "-publish_at" });
  const [state, setState] = useState<CmsContentState | "all">("all");
  const query = useCmsAlbums({ ...table.params, state: state === "all" ? undefined : state });
  const canEdit = usePermission("cms_gallery", "edit");
  const canDelete = usePermission("cms_gallery", "delete");
  const [editing, setEditing] = useState<number | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [managing, setManaging] = useState<number | null>(null);
  const [deleting, setDeleting] = useState<CmsAlbumListItem | null>(null);
  const remove = useCmsMutation((id: number) => cmsApi.deleteAlbum(id), [cmsKeys.albums()]);

  const columns = useMemo<ColumnDef<CmsAlbumListItem>[]>(
    () => [
      {
        id: "cover",
        header: () => <span className="sr-only">{t("cover_image")}</span>,
        enableHiding: false,
        meta: { csv: () => "" },
        cell: ({ row }) =>
          row.original.cover ? (
            // eslint-disable-next-line @next/next/no-img-element -- API-served public file
            <img
              src={row.original.cover.url}
              alt=""
              className="size-10 rounded object-cover"
              loading="lazy"
            />
          ) : (
            <div className="size-10 rounded bg-muted" />
          ),
      },
      {
        accessorKey: "title",
        header: t("title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => <span className="font-medium">{row.original.title}</span>,
      },
      { accessorKey: "image_count", header: t("images") },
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
    <RequirePermission perm="cms_gallery:view">
      <PageHeader
        title={t("gallery")}
        description={t("gallery_description")}
        actions={
          <Can perm="cms_gallery:add">
            <Button
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              <Plus aria-hidden />
              {t("new_album")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("gallery")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="cms-gallery"
        emptyState={<EmptyState icon={Images} title={t("no_albums")} />}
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
              { label: t("manage_images"), icon: Images, onSelect: () => setManaging(row.id) },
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
                hidden: row.state !== "published" || row.image_count === 0,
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
      <AlbumFormSheet
        open={formOpen}
        onOpenChange={setFormOpen}
        albumId={editing}
        onCreated={(album) => setManaging(album.id)}
      />
      <AlbumImagesSheet albumId={managing} onOpenChange={(open) => !open && setManaging(null)} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_title", { title: deleting?.title ?? "" })}
        description={t("delete_album_description")}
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
