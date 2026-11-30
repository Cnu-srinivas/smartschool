"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Eye, FileUp, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Can, useCan } from "@/lib/permissions";

import { libraryApi, useBooks, useLibraryMutation, useSubjects } from "../api";
import type { Book } from "../schemas";
import { BookFormSheet } from "./book-form-sheet";
import { BookImportDialog } from "./book-import-dialog";
import { FilterSelect } from "./common";

export function BooksPage() {
  const t = useTranslations("library");
  const tCommon = useTranslations("common");
  const router = useRouter();
  const can = useCan();
  const table = useDataTableState({ defaultSort: "title" });
  const [subject, setSubject] = useState<string | undefined>();
  const [availability, setAvailability] = useState<string | undefined>();
  const query = useBooks({
    ...table.params,
    subject,
    available_only: availability === "available" ? true : undefined,
    is_active: availability === "inactive" ? false : undefined,
  });
  const subjects = useSubjects();
  const [editing, setEditing] = useState<Book | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<Book | null>(null);
  const [importing, setImporting] = useState(false);
  const save = useLibraryMutation(
    ({ id, body }: { id: number | null; body: Record<string, unknown> }) =>
      id ? libraryApi.updateBook(id, body) : libraryApi.createBook(body),
  );
  const remove = useLibraryMutation((id: number) => libraryApi.deleteBook(id));

  const columns = useMemo<ColumnDef<Book>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("fields.title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <Link
              href={`/admin/library/books/${row.original.id}`}
              className="font-medium hover:underline"
            >
              {row.original.title}
            </Link>
            {row.original.author ? (
              <p className="truncate text-xs text-muted-foreground">{row.original.author}</p>
            ) : null}
          </div>
        ),
      },
      {
        accessorKey: "isbn",
        header: t("fields.isbn"),
        cell: ({ row }) => row.original.isbn ?? "—",
      },
      {
        accessorKey: "subject",
        header: t("fields.subject"),
        enableSorting: true,
        cell: ({ row }) => row.original.subject ?? "—",
      },
      {
        accessorKey: "rack_no",
        header: t("fields.rack_no"),
        cell: ({ row }) => row.original.rack_no ?? "—",
      },
      {
        accessorKey: "available_copies",
        header: t("books.availability"),
        enableSorting: true,
        meta: {
          csv: (row: Book) => `${row.available_copies}/${row.total_copies}`,
          cellClassName: "tabular-nums",
        },
        cell: ({ row }) => (
          <span className={row.original.available_copies === 0 ? "text-destructive" : undefined}>
            {t("books.available_of", {
              available: row.original.available_copies,
              total: row.original.total_copies,
            })}
          </span>
        ),
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row: Book) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="book:view">
      <PageHeader
        title={t("books.title")}
        description={t("books.description")}
        actions={
          <>
            <Can perm="book_import:add">
              <Button variant="outline" onClick={() => setImporting(true)}>
                <FileUp data-icon="inline-start" aria-hidden />
                {t("import.open")}
              </Button>
            </Can>
            <Can perm="book:add">
              <Button onClick={() => setEditing(null)}>
                <Plus data-icon="inline-start" aria-hidden />
                {t("books.create")}
              </Button>
            </Can>
          </>
        }
      />
      <DataTable
        label={t("books.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchPlaceholder={t("books.search")}
        exportFileName="library-books"
        toolbar={
          <>
            <FilterSelect
              label={t("fields.subject")}
              allLabel={t("all_subjects")}
              value={subject}
              onChange={(v) => {
                setSubject(v);
                table.resetPage();
              }}
              options={(subjects.data ?? []).map((s) => ({ value: s, label: s }))}
            />
            <FilterSelect
              label={t("books.availability")}
              value={availability}
              onChange={(v) => {
                setAvailability(v);
                table.resetPage();
              }}
              options={[
                { value: "available", label: t("books.available_only") },
                { value: "inactive", label: t("books.not_in_circulation") },
              ]}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("view"),
                icon: Eye,
                onSelect: () => router.push(`/admin/library/books/${row.id}`),
              },
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("book:edit"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("book:delete"),
              },
            ]}
          />
        )}
      />
      <BookFormSheet
        open={editing !== undefined}
        book={editing ?? null}
        pending={save.isPending}
        onOpenChange={(open) => !open && setEditing(undefined)}
        onSubmit={(body, setError) =>
          save.mutate(
            { id: editing?.id ?? null, body },
            {
              onSuccess: (saved) => {
                toast.success(editing ? t("saved") : t("books.created", { title: saved.title }));
                setEditing(undefined);
              },
              onError: setError,
            },
          )
        }
      />
      <BookImportDialog open={importing} onOpenChange={setImporting} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("books.delete_title", { title: deleting.title })}
          description={t("books.delete_description")}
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
