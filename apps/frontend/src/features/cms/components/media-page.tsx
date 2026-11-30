"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Copy, FileText, ImageIcon, Link2, Loader2, Pencil, Trash2, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { MAX_UPLOAD_BYTES } from "@/features/files/schemas";
import { isApiError } from "@/lib/api-client";
import { Can, usePermission } from "@/lib/permissions";

import {
  cmsApi,
  cmsKeys,
  useCmsMedia,
  useCmsMediaUsage,
  useCmsMutation,
  useUploadCmsMedia,
} from "../api";
import type { CmsMedia, CmsMediaKind, CmsMediaUsage } from "../schemas";
import { formatBytes } from "../utils";

const IMAGE_ACCEPT = "image/png,image/jpeg,image/gif,image/webp";
const DOCUMENT_ACCEPT = ".pdf,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.txt,.csv";

function UploadDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const t = useTranslations("cms");
  const [kind, setKind] = useState<CmsMediaKind>("image");
  const [files, setFiles] = useState<File[]>([]);
  const [title, setTitle] = useState("");
  const upload = useUploadCmsMedia();
  const input = useRef<HTMLInputElement>(null);
  const inputId = useId();

  useEffect(() => {
    if (open) {
      setFiles([]);
      setTitle("");
    }
  }, [open]);

  const submit = async () => {
    let done = 0;
    for (const file of files) {
      if (file.size > MAX_UPLOAD_BYTES) {
        toast.error(t("file_too_large", { name: file.name }));
        continue;
      }
      try {
        await upload.mutateAsync({
          file,
          kind,
          title: files.length === 1 && title.trim() ? title.trim() : undefined,
        });
        done += 1;
      } catch {
        // The global mutation handler shows the server message (e.g. a rejected file type).
      }
    }
    if (done > 0) {
      toast.success(t("files_uploaded", { count: done }));
      onOpenChange(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("upload_media")}</DialogTitle>
          <DialogDescription>{t("upload_media_hint")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <RadioGroup
            className="flex gap-4"
            value={kind}
            onValueChange={(v) => {
              setKind(v as CmsMediaKind);
              setFiles([]);
            }}
          >
            <div className="flex items-center gap-2">
              <RadioGroupItem id={`${inputId}-image`} value="image" />
              <Label htmlFor={`${inputId}-image`}>{t("kind.image")}</Label>
            </div>
            <div className="flex items-center gap-2">
              <RadioGroupItem id={`${inputId}-document`} value="document" />
              <Label htmlFor={`${inputId}-document`}>{t("kind.document")}</Label>
            </div>
          </RadioGroup>
          <div className="space-y-1">
            <Label htmlFor={inputId}>{t("files")}</Label>
            <Input
              ref={input}
              id={inputId}
              type="file"
              multiple
              accept={kind === "image" ? IMAGE_ACCEPT : DOCUMENT_ACCEPT}
              onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
            />
            <p className="text-xs text-muted-foreground">
              {kind === "image" ? t("image_types_hint") : t("document_types_hint")}
            </p>
          </div>
          {files.length === 1 ? (
            <div className="space-y-1">
              <Label htmlFor={`${inputId}-title`}>{t("media_title")}</Label>
              <Input
                id={`${inputId}-title`}
                value={title}
                maxLength={200}
                onChange={(e) => setTitle(e.target.value)}
              />
              <p className="text-xs text-muted-foreground">{t("media_title_hint")}</p>
            </div>
          ) : null}
        </div>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
            {t("cancel")}
          </Button>
          <Button
            type="button"
            disabled={files.length === 0 || upload.isPending}
            onClick={() => void submit()}
          >
            {upload.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Upload aria-hidden />
            )}
            {t("upload_count", { count: files.length })}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function RenameDialog({
  media,
  onOpenChange,
}: {
  media: CmsMedia | null;
  onOpenChange: (o: boolean) => void;
}) {
  const t = useTranslations("cms");
  const [title, setTitle] = useState("");
  const id = useId();
  const rename = useCmsMutation(
    ({ mediaId, value }: { mediaId: number; value: string }) =>
      cmsApi.renameMedia(mediaId, value.trim() || null),
    [cmsKeys.media()],
  );
  useEffect(() => setTitle(media?.title ?? ""), [media]);
  return (
    <Dialog open={media !== null} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("rename_media")}</DialogTitle>
          <DialogDescription>{t("media_title_hint")}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!media) return;
            rename.mutate(
              { mediaId: media.id, value: title },
              {
                onSuccess: () => {
                  toast.success(t("saved"));
                  onOpenChange(false);
                },
              },
            );
          }}
        >
          <div className="space-y-1">
            <Label htmlFor={id}>{t("media_title")}</Label>
            <Input
              id={id}
              value={title}
              maxLength={200}
              onChange={(e) => setTitle(e.target.value)}
            />
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              {t("cancel")}
            </Button>
            <Button type="submit" disabled={rename.isPending}>
              {t("save")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function UsageList({ usages }: { usages: CmsMediaUsage[] }) {
  const t = useTranslations("cms");
  if (usages.length === 0) return <p className="text-sm text-muted-foreground">{t("not_used")}</p>;
  return (
    <ul className="list-disc space-y-1 ps-5 text-sm">
      {usages.map((u) => (
        <li key={`${u.entity}-${u.id}`}>
          <span className="font-medium">{t(`usage.${u.entity}`)}</span>: {u.title}
        </li>
      ))}
    </ul>
  );
}

function UsageDialog({
  media,
  blocked,
  onOpenChange,
}: {
  media: CmsMedia | null;
  blocked: CmsMediaUsage[] | null;
  onOpenChange: (o: boolean) => void;
}) {
  const t = useTranslations("cms");
  const query = useCmsMediaUsage(media && blocked === null ? media.id : null);
  const usages = blocked ?? query.data?.usages;
  return (
    <Dialog open={media !== null} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{blocked ? t("media_in_use_title") : t("where_used")}</DialogTitle>
          <DialogDescription>
            {blocked ? t("media_in_use_description") : (media?.title ?? media?.original_name)}
          </DialogDescription>
        </DialogHeader>
        {usages ? (
          <UsageList usages={usages} />
        ) : query.error ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : (
          <Skeleton className="h-16 w-full" />
        )}
        <DialogFooter>
          <Button type="button" onClick={() => onOpenChange(false)}>
            {t("close")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function usagesFromError(error: unknown): CmsMediaUsage[] | null {
  if (!isApiError(error) || error.code !== "in_use") return null;
  const details = error.details as { usages?: CmsMediaUsage[] } | null;
  return details?.usages ?? [];
}

export function MediaPage() {
  const t = useTranslations("cms");
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [kind, setKind] = useState<CmsMediaKind | "all">("all");
  const query = useCmsMedia({ ...table.params, kind: kind === "all" ? undefined : kind });
  const canAdd = usePermission("cms_media", "add");
  const canDelete = usePermission("cms_media", "delete");
  const [uploading, setUploading] = useState(false);
  const [renaming, setRenaming] = useState<CmsMedia | null>(null);
  const [usageOf, setUsageOf] = useState<CmsMedia | null>(null);
  const [blocked, setBlocked] = useState<CmsMediaUsage[] | null>(null);
  const [deleting, setDeleting] = useState<CmsMedia | null>(null);
  const remove = useCmsMutation((id: number) => cmsApi.deleteMedia(id), [cmsKeys.media()], {
    silentError: true,
  });

  const columns = useMemo<ColumnDef<CmsMedia>[]>(
    () => [
      {
        id: "preview",
        header: () => <span className="sr-only">{t("preview")}</span>,
        enableHiding: false,
        meta: { csv: (row) => row.url },
        cell: ({ row }) =>
          row.original.kind === "image" ? (
            // eslint-disable-next-line @next/next/no-img-element -- API-served public file
            <img
              src={row.original.url}
              alt=""
              loading="lazy"
              className="size-12 rounded object-cover"
            />
          ) : (
            <div className="flex size-12 items-center justify-center rounded bg-muted">
              <FileText className="size-5 text-muted-foreground" aria-hidden />
            </div>
          ),
      },
      {
        accessorKey: "title",
        header: t("media_title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <p className="truncate font-medium">{row.original.title ?? "—"}</p>
            <p className="truncate text-xs text-muted-foreground">{row.original.original_name}</p>
          </div>
        ),
      },
      {
        accessorKey: "kind",
        header: t("type"),
        meta: { csv: (row) => t(`kind.${row.kind}`) },
        cell: ({ row }) => t(`kind.${row.original.kind}`),
      },
      {
        accessorKey: "size_bytes",
        header: t("size"),
        enableSorting: true,
        cell: ({ row }) => formatBytes(row.original.size_bytes),
      },
      {
        accessorKey: "created_at",
        header: t("uploaded_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.created_at} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="cms_media:view">
      <PageHeader
        title={t("media_library")}
        description={t("media_description")}
        actions={
          <Can perm="cms_media:add">
            <Button onClick={() => setUploading(true)}>
              <Upload aria-hidden />
              {t("upload")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("media_library")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="cms-media"
        emptyState={<EmptyState icon={ImageIcon} title={t("no_media")} />}
        toolbar={
          <Select
            value={kind}
            onValueChange={(v) => {
              setKind(v as CmsMediaKind | "all");
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-full sm:w-40" aria-label={t("filter_type")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all_types")}</SelectItem>
              <SelectItem value="image">{t("kind.image")}</SelectItem>
              <SelectItem value="document">{t("kind.document")}</SelectItem>
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("copy_link"),
                icon: Copy,
                onSelect: () =>
                  void navigator.clipboard
                    .writeText(row.url)
                    .then(() => toast.success(t("link_copied"))),
              },
              { label: t("where_used"), icon: Link2, onSelect: () => setUsageOf(row) },
              {
                label: t("rename"),
                icon: Pencil,
                hidden: !canAdd,
                onSelect: () => setRenaming(row),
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
      <UploadDialog open={uploading} onOpenChange={setUploading} />
      <RenameDialog media={renaming} onOpenChange={(open) => !open && setRenaming(null)} />
      <UsageDialog
        media={usageOf}
        blocked={blocked}
        onOpenChange={(open) => {
          if (!open) {
            setUsageOf(null);
            setBlocked(null);
          }
        }}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_media_title", { name: deleting?.title ?? deleting?.original_name ?? "" })}
        description={t("delete_media_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() => {
          const target = deleting;
          if (!target) return;
          remove.mutate(target.id, {
            onSuccess: () => {
              toast.success(t("deleted"));
              setDeleting(null);
            },
            onError: (error) => {
              setDeleting(null);
              const usages = usagesFromError(error);
              if (usages) {
                setBlocked(usages);
                setUsageOf(target);
              } else if (isApiError(error)) toast.error(error.message);
            },
          });
        }}
      />
    </RequirePermission>
  );
}
