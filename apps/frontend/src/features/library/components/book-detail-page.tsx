"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowLeft, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  EntityFormDialog,
  MoneyField,
  NumberField,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Can, useCan } from "@/lib/permissions";

import { libraryApi, useBook, useLibraryMutation } from "../api";
import {
  copiesFormSchema,
  copyFormSchema,
  emptyToNull,
  parseAccessionList,
  type BookCopy,
  type BookDetail,
  type CopiesFormValues,
  type CopyFormValues,
} from "../schemas";
import { BookFormSheet } from "./book-form-sheet";
import { CopyStatusBadge } from "./common";

export function BookDetailPage({ bookId }: { bookId: number }) {
  const t = useTranslations("library");
  const query = useBook(bookId);
  return (
    <RequirePermission perm="book:view">
      <Button asChild variant="ghost" size="sm" className="mb-2">
        <Link href="/admin/library/books">
          <ArrowLeft className="rtl:rotate-180" aria-hidden />
          {t("books.back")}
        </Link>
      </Button>
      {query.isPending ? (
        <div className="space-y-4">
          <Skeleton className="h-10 w-1/2" />
          <Skeleton className="h-48 w-full" />
        </div>
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <BookDetailContent book={query.data} />
      )}
    </RequirePermission>
  );
}

function BookDetailContent({ book }: { book: BookDetail }) {
  const t = useTranslations("library");
  const tCommon = useTranslations("common");
  const can = useCan();
  const [editingBook, setEditingBook] = useState(false);
  const [adding, setAdding] = useState(false);
  const [editingCopy, setEditingCopy] = useState<BookCopy | null>(null);
  const [deletingCopy, setDeletingCopy] = useState<BookCopy | null>(null);
  const saveBook = useLibraryMutation((body: Record<string, unknown>) =>
    libraryApi.updateBook(book.id, body),
  );
  const removeCopy = useLibraryMutation((id: number) => libraryApi.deleteCopy(id));

  const details: [string, ReactNode][] = [
    [t("fields.author"), book.author ?? "—"],
    [t("fields.publisher"), book.publisher ?? "—"],
    [t("fields.isbn"), book.isbn ?? "—"],
    [t("fields.subject"), book.subject ?? "—"],
    [t("fields.rack_no"), book.rack_no ?? "—"],
    [t("fields.price"), book.price ? <Money value={book.price} /> : "—"],
    [t("fields.acquired_on"), book.acquired_on ? <DateText value={book.acquired_on} /> : "—"],
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        title={book.title}
        description={book.description ?? undefined}
        actions={
          <Can perm="book:edit">
            <Button variant="outline" onClick={() => setEditingBook(true)}>
              <Pencil data-icon="inline-start" aria-hidden />
              {tCommon("edit")}
            </Button>
          </Can>
        }
      />
      <div className="grid gap-4 sm:grid-cols-3">
        <StatCard label={t("books.total_copies")} value={book.total_copies} />
        <StatCard label={t("books.available_copies")} value={book.available_copies} />
        <StatCard label={t("books.issued_copies")} value={book.issued_copies} />
      </div>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            {t("books.details")}
            <StatusBadge status={book.is_active ? "active" : "inactive"} />
          </CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
            {details.map(([label, value]) => (
              <div key={label}>
                <dt className="text-xs text-muted-foreground">{label}</dt>
                <dd className="text-sm">{value}</dd>
              </div>
            ))}
          </dl>
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-2">
          <CardTitle className="text-base">{t("copies.title")}</CardTitle>
          <Can perm="book:add">
            <Button size="sm" onClick={() => setAdding(true)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("copies.add")}
            </Button>
          </Can>
        </CardHeader>
        <CardContent>
          {book.copies.length === 0 ? (
            <EmptyState title={t("copies.empty")} description={t("copies.empty_hint")} />
          ) : (
            <div className="overflow-x-auto rounded-md border">
              <Table aria-label={t("copies.title")}>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("fields.accession_no")}</TableHead>
                    <TableHead>{t("fields.barcode")}</TableHead>
                    <TableHead>{t("status")}</TableHead>
                    <TableHead>{t("copies.borrower")}</TableHead>
                    <TableHead>{t("fields.price")}</TableHead>
                    <TableHead className="w-24">
                      <span className="sr-only">{t("actions")}</span>
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {book.copies.map((copy) => (
                    <TableRow key={copy.id}>
                      <TableCell className="font-medium" dir="ltr">
                        {copy.accession_no}
                      </TableCell>
                      <TableCell dir="ltr">{copy.barcode ?? "—"}</TableCell>
                      <TableCell>
                        <CopyStatusBadge status={copy.status} />
                      </TableCell>
                      <TableCell>
                        {copy.current_loan ? (
                          <div>
                            <Link
                              href={`/admin/library/members/${copy.current_loan.member_id}`}
                              className="hover:underline"
                            >
                              {copy.current_loan.member_name}
                            </Link>
                            <p className="text-xs text-muted-foreground">
                              {t("copies.due_on")} <DateText value={copy.current_loan.due_on} />
                            </p>
                          </div>
                        ) : (
                          "—"
                        )}
                      </TableCell>
                      <TableCell>{copy.price ? <Money value={copy.price} /> : "—"}</TableCell>
                      <TableCell>
                        <div className="flex justify-end gap-1">
                          {can("book:edit") ? (
                            <Button
                              variant="ghost"
                              size="icon-sm"
                              aria-label={t("copies.edit", { accession: copy.accession_no })}
                              onClick={() => setEditingCopy(copy)}
                            >
                              <Pencil aria-hidden />
                            </Button>
                          ) : null}
                          {can("book:delete") && !copy.has_history ? (
                            <Button
                              variant="ghost"
                              size="icon-sm"
                              aria-label={t("copies.delete", { accession: copy.accession_no })}
                              onClick={() => setDeletingCopy(copy)}
                            >
                              <Trash2 aria-hidden />
                            </Button>
                          ) : null}
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>
      <BookFormSheet
        open={editingBook}
        book={book}
        pending={saveBook.isPending}
        onOpenChange={setEditingBook}
        onSubmit={(body, setError) =>
          saveBook.mutate(body, {
            onSuccess: () => {
              toast.success(t("saved"));
              setEditingBook(false);
            },
            onError: setError,
          })
        }
      />
      <AddCopiesDialog bookId={book.id} open={adding} onOpenChange={setAdding} />
      <EditCopyDialog copy={editingCopy} onClose={() => setEditingCopy(null)} />
      {deletingCopy ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeletingCopy(null)}
          title={t("copies.delete_title", { accession: deletingCopy.accession_no })}
          description={t("copies.delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={removeCopy.isPending}
          onConfirm={() =>
            removeCopy.mutate(deletingCopy.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeletingCopy(null);
              },
            })
          }
        />
      ) : null}
    </div>
  );
}

const EMPTY_COPIES: CopiesFormValues = { count: 1, accession_numbers: "", price: "", note: "" };

function AddCopiesDialog({
  bookId,
  open,
  onOpenChange,
}: {
  bookId: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("library");
  const form = useForm<CopiesFormValues>({
    resolver: zodResolver(copiesFormSchema),
    defaultValues: EMPTY_COPIES,
  });
  const add = useLibraryMutation((body: Record<string, unknown>) =>
    libraryApi.addCopies(bookId, body),
  );
  useEffect(() => {
    if (open) form.reset(EMPTY_COPIES);
  }, [open, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("copies.add_title")}
      description={t("copies.add_hint")}
      form={form}
      pending={add.isPending}
      onSubmit={(values) => {
        const numbers = parseAccessionList(values.accession_numbers);
        add.mutate(
          {
            count: numbers.length || values.count,
            accession_numbers: numbers.length ? numbers : null,
            price: values.price === "" ? null : values.price,
            note: emptyToNull(values.note),
          },
          {
            onSuccess: (copies) => {
              toast.success(t("copies.added", { count: copies.length }));
              onOpenChange(false);
            },
            onError: (error) => applyServerErrors(error, form.setError, ["accession_numbers"]),
          },
        );
      }}
    >
      <NumberField
        control={form.control}
        name="count"
        label={t("copies.count")}
        min={1}
        max={200}
      />
      <TextareaField
        control={form.control}
        name="accession_numbers"
        label={t("copies.accession_numbers")}
        description={t("copies.accession_numbers_hint")}
      />
      <MoneyField control={form.control} name="price" label={t("fields.price")} />
      <TextField control={form.control} name="note" label={t("fields.note")} />
    </EntityFormDialog>
  );
}

function EditCopyDialog({ copy, onClose }: { copy: BookCopy | null; onClose: () => void }) {
  const t = useTranslations("library");
  const form = useForm<CopyFormValues>({ resolver: zodResolver(copyFormSchema) });
  const save = useLibraryMutation(({ id, body }: { id: number; body: Record<string, unknown> }) =>
    libraryApi.updateCopy(id, body),
  );
  useEffect(() => {
    if (copy)
      form.reset({
        accession_no: copy.accession_no,
        barcode: copy.barcode ?? "",
        status: copy.status === "issued" ? "available" : copy.status,
        price: copy.price ?? "",
        note: copy.note ?? "",
      });
  }, [copy, form]);
  const onLoan = copy?.status === "issued";
  const statusOptions = (["available", "damaged", "lost", "withdrawn"] as const).map((s) => ({
    value: s,
    label: t(`copy_status.${s}`),
  }));
  return (
    <EntityFormDialog
      open={copy !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("copies.edit_title")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) => {
        if (!copy) return;
        save.mutate(
          {
            id: copy.id,
            body: {
              accession_no: values.accession_no,
              barcode: emptyToNull(values.barcode),
              ...(onLoan ? {} : { status: values.status }),
              price: values.price === "" ? null : values.price,
              note: emptyToNull(values.note),
            },
          },
          {
            onSuccess: () => {
              toast.success(t("saved"));
              onClose();
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, ["accession_no", "barcode", "status"]),
          },
        );
      }}
    >
      <TextField
        control={form.control}
        name="accession_no"
        label={t("fields.accession_no")}
        required
      />
      <TextField control={form.control} name="barcode" label={t("fields.barcode")} />
      <SelectField
        control={form.control}
        name="status"
        label={t("status")}
        options={statusOptions}
        disabled={onLoan}
        description={onLoan ? t("copies.on_loan_hint") : undefined}
      />
      <MoneyField control={form.control} name="price" label={t("fields.price")} />
      <TextField control={form.control} name="note" label={t("fields.note")} />
    </EntityFormDialog>
  );
}
