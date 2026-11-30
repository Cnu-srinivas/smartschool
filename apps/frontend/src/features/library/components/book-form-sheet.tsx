"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm } from "react-hook-form";

import {
  DateField,
  EntityFormSheet,
  MoneyField,
  NumberField,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";

import { bookFormSchema, emptyToNull, type Book, type BookFormValues } from "../schemas";

const EMPTY: BookFormValues = {
  title: "",
  author: "",
  publisher: "",
  isbn: "",
  subject: "",
  rack_no: "",
  price: "",
  acquired_on: null,
  description: "",
  is_active: true,
  copy_count: 1,
};

function toForm(book: Book): BookFormValues {
  return {
    title: book.title,
    author: book.author ?? "",
    publisher: book.publisher ?? "",
    isbn: book.isbn ?? "",
    subject: book.subject ?? "",
    rack_no: book.rack_no ?? "",
    price: book.price ?? "",
    acquired_on: book.acquired_on,
    description: book.description ?? "",
    is_active: book.is_active,
    copy_count: 0,
  };
}

/** Body for POST/PATCH /library/books (empty strings become null). */
export function toBookBody(values: BookFormValues, creating: boolean): Record<string, unknown> {
  const body: Record<string, unknown> = {
    title: values.title.trim(),
    author: emptyToNull(values.author),
    publisher: emptyToNull(values.publisher),
    isbn: emptyToNull(values.isbn),
    subject: emptyToNull(values.subject),
    rack_no: emptyToNull(values.rack_no),
    price: values.price === "" ? null : values.price,
    acquired_on: values.acquired_on,
    description: emptyToNull(values.description),
    is_active: values.is_active,
  };
  if (creating) body.copy_count = values.copy_count ?? 0;
  return body;
}

export function BookFormSheet({
  open,
  book,
  pending,
  onOpenChange,
  onSubmit,
}: {
  open: boolean;
  book: Book | null;
  pending: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (body: Record<string, unknown>, setError: (error: unknown) => void) => void;
}) {
  const t = useTranslations("library");
  const form = useForm<BookFormValues>({
    resolver: zodResolver(bookFormSchema),
    defaultValues: EMPTY,
  });
  useEffect(() => {
    if (open) form.reset(book ? toForm(book) : EMPTY);
  }, [open, book, form]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={book ? t("books.edit_title") : t("books.create_title")}
      description={book ? undefined : t("books.create_hint")}
      form={form}
      pending={pending}
      onSubmit={(values) =>
        onSubmit(toBookBody(values, !book), (error) =>
          applyServerErrors(error, form.setError, [
            "title",
            "author",
            "publisher",
            "isbn",
            "subject",
            "rack_no",
            "price",
            "acquired_on",
            "description",
            "copy_count",
          ]),
        )
      }
    >
      <TextField control={form.control} name="title" label={t("fields.title")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField control={form.control} name="author" label={t("fields.author")} />
        <TextField control={form.control} name="publisher" label={t("fields.publisher")} />
        <TextField control={form.control} name="isbn" label={t("fields.isbn")} dir="ltr" />
        <TextField control={form.control} name="subject" label={t("fields.subject")} />
        <TextField control={form.control} name="rack_no" label={t("fields.rack_no")} />
        <MoneyField control={form.control} name="price" label={t("fields.price")} />
        <DateField control={form.control} name="acquired_on" label={t("fields.acquired_on")} />
        {book ? null : (
          <NumberField
            control={form.control}
            name="copy_count"
            label={t("fields.copy_count")}
            description={t("books.copy_count_hint")}
            min={0}
            max={200}
          />
        )}
      </div>
      <TextareaField control={form.control} name="description" label={t("fields.description")} />
      <SwitchField
        control={form.control}
        name="is_active"
        label={t("fields.in_circulation")}
        description={t("books.in_circulation_hint")}
      />
    </EntityFormSheet>
  );
}
