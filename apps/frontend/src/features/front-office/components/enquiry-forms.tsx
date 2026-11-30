"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect } from "react";
import { useForm, useWatch, type DefaultValues } from "react-hook-form";

import {
  DateField,
  EntityFormDialog,
  EntityFormSheet,
  NumberField,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { toIsoDate } from "@/lib/format";

import {
  convertFormSchema,
  enquiryFormSchema,
  type ConvertFormValues,
  type Enquiry,
  type EnquiryFormValues,
} from "../schemas";
import {
  ClassSectionSelectField,
  ClassSelectField,
  LookupSelectField,
  StaffSelectField,
} from "./shared";

export function emptyEnquiry(): EnquiryFormValues {
  return {
    name: "",
    phone: "",
    email: "",
    address: "",
    description: "",
    note: "",
    enquiry_date: toIsoDate(new Date()),
    next_follow_up_date: null,
    class_id: null,
    source_id: null,
    reference_id: null,
    assigned_staff_id: null,
    no_of_children: 1,
  };
}

export function enquiryToForm(e: Enquiry): EnquiryFormValues {
  return {
    name: e.name,
    phone: e.phone,
    email: e.email ?? "",
    address: e.address ?? "",
    description: e.description ?? "",
    note: e.note ?? "",
    enquiry_date: e.enquiry_date,
    next_follow_up_date: e.next_follow_up_date,
    class_id: e.school_class?.id ?? null,
    source_id: e.source?.id ?? null,
    reference_id: e.reference?.id ?? null,
    assigned_staff_id: e.assigned_staff?.id ?? null,
    no_of_children: e.no_of_children,
  };
}

const ENQUIRY_FIELDS = [
  "name",
  "phone",
  "email",
  "address",
  "description",
  "note",
  "enquiry_date",
  "next_follow_up_date",
  "class_id",
  "source_id",
  "reference_id",
  "assigned_staff_id",
  "no_of_children",
] as const;

/** Create / edit an admission enquiry. */
export function EnquiryFormSheet({
  open,
  enquiry,
  pending,
  onOpenChange,
  onSubmit,
  initialValues,
}: {
  open: boolean;
  enquiry: Enquiry | null;
  pending: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (
    values: EnquiryFormValues,
    setError: ReturnType<typeof useForm<EnquiryFormValues>>["setError"],
  ) => void;
  initialValues?: EnquiryFormValues;
}) {
  const t = useTranslations("frontOffice");
  const form = useForm<EnquiryFormValues>({
    resolver: zodResolver(enquiryFormSchema),
    defaultValues: initialValues ?? emptyEnquiry(),
  });
  useEffect(() => {
    if (open) form.reset(enquiry ? enquiryToForm(enquiry) : (initialValues ?? emptyEnquiry()));
  }, [open, enquiry, form, initialValues]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={enquiry ? t("enquiries.edit") : t("enquiries.add")}
      form={form}
      pending={pending}
      onSubmit={(values) => onSubmit(values, form.setError)}
    >
      <TextField control={form.control} name="name" label={t("enquiries.name")} required />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="phone"
          label={t("phone")}
          type="tel"
          dir="ltr"
          required
        />
        <TextField control={form.control} name="email" label={t("email")} type="email" dir="ltr" />
      </div>
      <TextareaField control={form.control} name="address" label={t("address")} rows={2} />
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField
          control={form.control}
          name="enquiry_date"
          label={t("enquiries.enquiry_date")}
          required
        />
        <DateField
          control={form.control}
          name="next_follow_up_date"
          label={t("enquiries.next_follow_up")}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <ClassSelectField
          control={form.control}
          name="class_id"
          label={t("enquiries.class")}
          initial={enquiry?.school_class}
        />
        <NumberField
          control={form.control}
          name="no_of_children"
          label={t("enquiries.no_of_children")}
          min={1}
          max={20}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <LookupSelectField
          control={form.control}
          name="source_id"
          kind="sources"
          label={t("enquiries.source")}
          initial={enquiry?.source}
        />
        <LookupSelectField
          control={form.control}
          name="reference_id"
          kind="references"
          label={t("enquiries.reference")}
          initial={enquiry?.reference}
        />
      </div>
      <StaffSelectField
        control={form.control}
        name="assigned_staff_id"
        label={t("assigned_to")}
        initial={enquiry?.assigned_staff}
      />
      <TextareaField control={form.control} name="description" label={t("description")} />
      <TextareaField control={form.control} name="note" label={t("note")} rows={2} />
    </EntityFormSheet>
  );
}

export function enquiryBody(values: EnquiryFormValues) {
  return {
    ...values,
    email: values.email || null,
    address: values.address || null,
    description: values.description || null,
    note: values.note || null,
  };
}

/* --------------------------------- Convert --------------------------------- */

const CONVERT_FIELDS = [
  "class_section_id",
  "first_name",
  "last_name",
  "gender",
  "date_of_birth",
  "guardian_is",
  "guardian_name",
  "guardian_relation",
  "guardian_phone",
  "guardian_email",
  "guardian_address",
  "previous_school",
] as const;

/** Class-section and gender are left empty on purpose (the user must pick them). */
export function convertDefaults(enquiry: Enquiry | null): DefaultValues<ConvertFormValues> {
  return {
    first_name: "",
    last_name: "",
    date_of_birth: "",
    guardian_is: "father",
    guardian_name: enquiry?.name ?? "",
    guardian_relation: "",
    guardian_phone: enquiry?.phone ?? "",
    guardian_email: enquiry?.email ?? "",
    guardian_address: enquiry?.address ?? "",
    previous_school: "",
  };
}

/** Convert an enquiry into an online admission application (prefilled from the enquiry). */
export function ConvertEnquiryDialog({
  open,
  enquiry,
  pending,
  onOpenChange,
  onSubmit,
}: {
  open: boolean;
  enquiry: Enquiry | null;
  pending: boolean;
  onOpenChange: (open: boolean) => void;
  onSubmit: (
    body: Record<string, unknown>,
    setError: (field: string, message: string) => boolean,
  ) => void;
}) {
  const t = useTranslations("frontOffice");
  const form = useForm<ConvertFormValues>({
    resolver: zodResolver(convertFormSchema),
    defaultValues: convertDefaults(enquiry),
  });
  useEffect(() => {
    if (open) form.reset(convertDefaults(enquiry));
  }, [open, enquiry, form]);
  const guardianIs = useWatch({ control: form.control, name: "guardian_is" });

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("enquiries.convert_title")}
      description={t("enquiries.convert_description")}
      form={form}
      pending={pending}
      submitLabel={t("enquiries.convert_submit")}
      className="sm:max-w-2xl"
      onSubmit={(values) =>
        onSubmit(
          Object.fromEntries(
            Object.entries(values).map(([key, value]) => [key, value === "" ? null : value]),
          ),
          (field, message) => {
            const known = CONVERT_FIELDS.find((f) => f === field);
            if (!known) return false;
            form.setError(known, { type: "server", message });
            return true;
          },
        )
      }
    >
      <ClassSectionSelectField
        control={form.control}
        name="class_section_id"
        label={t("enquiries.class_section")}
        classId={enquiry?.school_class?.id ?? null}
        required
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="first_name"
          label={t("enquiries.first_name")}
          required
        />
        <TextField control={form.control} name="last_name" label={t("enquiries.last_name")} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="gender"
          label={t("enquiries.gender")}
          required
          options={(["male", "female", "other"] as const).map((g) => ({
            value: g,
            label: t(`gender.${g}`),
          }))}
        />
        <DateField
          control={form.control}
          name="date_of_birth"
          label={t("enquiries.date_of_birth")}
          required
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <SelectField
          control={form.control}
          name="guardian_is"
          label={t("enquiries.guardian_is")}
          options={(["father", "mother", "other"] as const).map((g) => ({
            value: g,
            label: t(`relation.${g}`),
          }))}
        />
        {guardianIs === "other" ? (
          <TextField
            control={form.control}
            name="guardian_relation"
            label={t("enquiries.guardian_relation")}
          />
        ) : null}
      </div>
      <TextField
        control={form.control}
        name="guardian_name"
        label={t("enquiries.guardian_name")}
        required
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="guardian_phone"
          label={t("phone")}
          type="tel"
          dir="ltr"
        />
        <TextField
          control={form.control}
          name="guardian_email"
          label={t("email")}
          type="email"
          dir="ltr"
        />
      </div>
      <TextareaField control={form.control} name="guardian_address" label={t("address")} rows={2} />
      <TextField
        control={form.control}
        name="previous_school"
        label={t("enquiries.previous_school")}
      />
    </EntityFormDialog>
  );
}

/** Maps a failed convert/save onto the form; returns true when a field error was shown. */
export function applyErrors(
  error: unknown,
  setError: ReturnType<typeof useForm<EnquiryFormValues>>["setError"],
): boolean {
  return applyServerErrors(error, setError, ENQUIRY_FIELDS);
}
