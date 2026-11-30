"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Download, ExternalLink, Plus, Share2, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import {
  EntityFormDialog,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { AttachmentsInput, FilterSelect } from "@/features/homework/components/shared";
import type { HomeworkFile } from "@/features/homework/schemas";
import { isApiError } from "@/lib/api-client";
import { Can, useCan } from "@/lib/permissions";

import { downloadsApi, useContentTypes, useContents, useDownloadsMutation } from "../api";
import { buildContentFormSchema, type Content, type ContentFormValues } from "../schemas";
import { ShareSheet } from "./share-dialog";

const EMPTY: ContentFormValues = {
  title: "",
  content_type_id: 0,
  description: "",
  kind: "file",
  external_url: "",
};

export const UPLOAD_ACCEPT =
  ".pdf,.jpg,.jpeg,.png,.gif,.webp,.doc,.docx,.xls,.xlsx,.ppt,.pptx,.odt,.ods,.txt,.csv";

function useTypeOptions() {
  const query = useContentTypes({ size: 200, is_active: true, sort: "name" });
  return (query.data?.items ?? []).map((ct) => ({ value: String(ct.id), label: ct.name }));
}

function AddContentDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("downloads");
  const form = useForm<ContentFormValues>({
    resolver: zodResolver(buildContentFormSchema(t("invalid_url"))),
    defaultValues: EMPTY,
  });
  const [files, setFiles] = useState<HomeworkFile[]>([]);
  const [fileError, setFileError] = useState<string | null>(null);
  const kind = useWatch({ control: form.control, name: "kind" });
  const types = useTypeOptions();
  const save = useDownloadsMutation(downloadsApi.createContent);
  useEffect(() => {
    if (open) {
      form.reset(EMPTY);
      setFiles([]);
      setFileError(null);
    }
  }, [open, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("add_content")}
      description={t("add_content_description")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) => {
        const file = files[0];
        if (values.kind === "file" && !file) {
          setFileError(t("need_file"));
          return;
        }
        setFileError(null);
        save.mutate(
          {
            title: values.title.trim(),
            content_type_id: values.content_type_id,
            description: values.description.trim() || null,
            file_id: values.kind === "file" ? (file?.file_id ?? null) : null,
            external_url: values.kind === "link" ? values.external_url.trim() : null,
          },
          {
            onSuccess: () => {
              toast.success(t("content_added"));
              onOpenChange(false);
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, [
                "title",
                "content_type_id",
                "description",
                "external_url",
              ]),
          },
        );
      }}
    >
      <TextField control={form.control} name="title" label={t("title")} required />
      <SelectField
        control={form.control}
        name="content_type_id"
        label={t("content_type")}
        options={types}
        numeric
        required
      />
      <SelectField
        control={form.control}
        name="kind"
        label={t("kind")}
        options={[
          { value: "file", label: t("kind_file") },
          { value: "link", label: t("kind_link") },
        ]}
      />
      {kind === "file" ? (
        <div className="space-y-1">
          <AttachmentsInput
            label={t("file")}
            value={files}
            onChange={setFiles}
            upload={downloadsApi.upload}
            max={1}
            accept={UPLOAD_ACCEPT}
            hint={t("file_hint")}
          />
          {fileError ? <p className="text-sm text-destructive">{fileError}</p> : null}
        </div>
      ) : (
        <TextField
          control={form.control}
          name="external_url"
          label={t("link")}
          type="url"
          dir="ltr"
          required
        />
      )}
      <TextareaField control={form.control} name="description" label={t("description")} />
    </EntityFormDialog>
  );
}

export function ContentsPage() {
  const t = useTranslations("downloads");
  const tCommon = useTranslations("common");
  const tErrors = useTranslations("errors");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-created_at" });
  const [typeId, setTypeId] = useState<number | undefined>();
  const [kind, setKind] = useState<"file" | "link" | undefined>();
  const types = useTypeOptions();
  const query = useContents({ ...table.params, content_type_id: typeId, kind });
  const [adding, setAdding] = useState(false);
  const [sharing, setSharing] = useState<Content[] | null>(null);
  const [deleting, setDeleting] = useState<Content | null>(null);
  const remove = useDownloadsMutation((id: number) => downloadsApi.deleteContent(id));

  const open = (row: Content) => {
    if (row.kind === "link" && row.external_url) {
      window.open(row.external_url, "_blank", "noopener,noreferrer");
      return;
    }
    void downloadsApi
      .downloadContent(row)
      .catch((error: unknown) =>
        toast.error(isApiError(error) ? error.message : tErrors("generic")),
      );
  };

  const columns = useMemo<ColumnDef<Content>[]>(
    () => [
      { accessorKey: "title", header: t("title"), enableSorting: true, enableHiding: false },
      {
        id: "content_type",
        header: t("content_type"),
        accessorFn: (row) => row.content_type.name,
      },
      {
        id: "kind",
        header: t("kind"),
        accessorFn: (row) =>
          row.kind === "file" ? (row.file?.original_name ?? t("kind_file")) : t("kind_link"),
      },
      { accessorKey: "shares_count", header: t("shares_count") },
      { accessorKey: "uploaded_by_name", header: t("uploaded_by") },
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
    <RequirePermission perm="content:view">
      <PageHeader
        title={t("upload_content")}
        description={t("upload_content_description")}
        actions={
          <Can perm="content:add">
            <Button variant="outline" onClick={() => setSharing([])}>
              <Share2 data-icon="inline-start" aria-hidden />
              {t("new_share")}
            </Button>
            <Button onClick={() => setAdding(true)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_content")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("upload_content")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="download-contents"
        toolbar={
          <>
            <FilterSelect
              label={t("content_type")}
              allLabel={t("all_types")}
              value={typeId ? String(typeId) : undefined}
              onChange={(v) => {
                setTypeId(v ? Number(v) : undefined);
                table.resetPage();
              }}
              options={types}
            />
            <FilterSelect
              label={t("kind")}
              allLabel={t("all_kinds")}
              value={kind}
              onChange={(v) => {
                setKind(v as "file" | "link" | undefined);
                table.resetPage();
              }}
              options={[
                { value: "file", label: t("kind_file") },
                { value: "link", label: t("kind_link") },
              ]}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: row.kind === "link" ? t("open_link") : t("download"),
                icon: row.kind === "link" ? ExternalLink : Download,
                onSelect: () => open(row),
              },
              {
                label: t("share"),
                icon: Share2,
                onSelect: () => setSharing([row]),
                hidden: !can("content:add"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("content:delete"),
              },
            ]}
          />
        )}
      />
      <AddContentDialog open={adding} onOpenChange={setAdding} />
      <ShareSheet
        open={sharing !== null}
        initialContents={sharing ?? []}
        onOpenChange={(o) => !o && setSharing(null)}
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDeleting(null)}
          title={t("delete_content_title", { name: deleting.title })}
          description={t("delete_content_description")}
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
