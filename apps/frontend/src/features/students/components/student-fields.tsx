"use client";

import { useTranslations } from "next-intl";
import type { Control } from "react-hook-form";
import type { z } from "zod";

import { DateField, SelectField, SwitchField, TextField, TextareaField } from "@/components/form";

import { useSystemFieldFlags } from "@/features/custom-fields/api";

import { useLookupOptions } from "../api";
import {
  BLOOD_GROUPS,
  GENDERS,
  GUARDIAN_RELATIONS,
  type GuardianFormValues,
  type profileFields,
} from "../schemas";

type ProfileShape = z.infer<z.ZodObject<typeof profileFields>>;

/**
 * Student profile inputs. Works with any form whose values contain the profile fields
 * (create and edit forms); pass `form.control` cast to this shape.
 */
export function ProfileFields({
  control,
  autoAdmissionNo = false,
}: {
  control: Control<ProfileShape>;
  autoAdmissionNo?: boolean;
}) {
  const t = useTranslations("students");
  // System Fields: hidden optional fields are not rendered, required ones are marked.
  const sf = useSystemFieldFlags("student");
  const categories = useLookupOptions("student-categories");
  const houses = useLookupOptions("student-houses");
  const numeric = (options: { value: string; label: string }[] | undefined) => options ?? [];
  return (
    <div className="space-y-6">
      <fieldset className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <legend className="mb-2 text-sm font-semibold">{t("section_basic")}</legend>
        <TextField
          control={control}
          name="admission_no"
          label={t("admission_no")}
          required={!autoAdmissionNo}
          description={autoAdmissionNo ? t("admission_no_auto_hint") : undefined}
        />
        {sf.show("admission_date") ? (
          <DateField
            control={control}
            name="admission_date"
            required={sf.required("admission_date")}
            label={t("admission_date")}
          />
        ) : null}
        <TextField control={control} name="first_name" label={t("first_name")} required />
        {sf.show("middle_name") ? (
          <TextField
            control={control}
            name="middle_name"
            required={sf.required("middle_name")}
            label={t("middle_name")}
          />
        ) : null}
        {sf.show("last_name") ? (
          <TextField
            control={control}
            name="last_name"
            required={sf.required("last_name")}
            label={t("last_name")}
          />
        ) : null}
        <SelectField
          control={control}
          name="gender"
          label={t("gender")}
          required
          options={GENDERS.map((g) => ({ value: g, label: t(`gender_${g}`) }))}
        />
        <DateField control={control} name="date_of_birth" label={t("date_of_birth")} required />
        {sf.show("blood_group") ? (
          <SelectField
            control={control}
            name="blood_group"
            required={sf.required("blood_group")}
            label={t("blood_group")}
            options={BLOOD_GROUPS.map((b) => ({ value: b, label: b }))}
          />
        ) : null}
        {sf.show("category") ? (
          <SelectField
            control={control}
            name="category_id"
            required={sf.required("category")}
            label={t("category")}
            numeric
            options={numeric(categories.data)}
          />
        ) : null}
        {sf.show("house") ? (
          <SelectField
            control={control}
            name="house_id"
            required={sf.required("house")}
            label={t("house")}
            numeric
            options={numeric(houses.data)}
          />
        ) : null}
        {sf.show("religion") ? (
          <TextField
            control={control}
            name="religion"
            required={sf.required("religion")}
            label={t("religion")}
          />
        ) : null}
        {sf.show("caste") ? (
          <TextField
            control={control}
            name="caste"
            required={sf.required("caste")}
            label={t("caste")}
          />
        ) : null}
      </fieldset>
      <fieldset className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <legend className="mb-2 text-sm font-semibold">{t("section_contact")}</legend>
        {sf.show("mobile_no") ? (
          <TextField
            control={control}
            name="mobile_no"
            required={sf.required("mobile_no")}
            label={t("mobile_no")}
            type="tel"
            dir="ltr"
          />
        ) : null}
        {sf.show("email") ? (
          <TextField
            control={control}
            name="email"
            required={sf.required("email")}
            label={t("email")}
            type="email"
            dir="ltr"
          />
        ) : null}
        {sf.show("city_state") ? (
          <TextField control={control} name="city" label={t("city")} />
        ) : null}
        {sf.show("city_state") ? (
          <TextField control={control} name="state" label={t("state")} />
        ) : null}
        {sf.show("city_state") ? (
          <TextField control={control} name="postal_code" label={t("postal_code")} />
        ) : null}
        {sf.show("current_address") ? (
          <TextareaField
            control={control}
            name="current_address"
            required={sf.required("current_address")}
            label={t("current_address")}
            className="sm:col-span-2"
          />
        ) : null}
        {sf.show("permanent_address") ? (
          <TextareaField
            control={control}
            name="permanent_address"
            required={sf.required("permanent_address")}
            label={t("permanent_address")}
            className="sm:col-span-2"
          />
        ) : null}
      </fieldset>
      <fieldset className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <legend className="mb-2 text-sm font-semibold">{t("section_other")}</legend>
        {sf.show("national_id_no") ? (
          <TextField
            control={control}
            name="national_id_no"
            required={sf.required("national_id_no")}
            label={t("national_id_no")}
          />
        ) : null}
        {sf.show("local_id_no") ? (
          <TextField
            control={control}
            name="local_id_no"
            required={sf.required("local_id_no")}
            label={t("local_id_no")}
          />
        ) : null}
        {sf.show("previous_school") ? (
          <TextField
            control={control}
            name="previous_school"
            required={sf.required("previous_school")}
            label={t("previous_school")}
          />
        ) : null}
        {sf.show("height") ? (
          <TextField
            control={control}
            name="height_cm"
            required={sf.required("height")}
            label={t("height_cm")}
            inputMode="decimal"
            dir="ltr"
          />
        ) : null}
        {sf.show("weight") ? (
          <TextField
            control={control}
            name="weight_kg"
            required={sf.required("weight")}
            label={t("weight_kg")}
            inputMode="decimal"
            dir="ltr"
          />
        ) : null}
        {sf.show("rte") ? (
          <SwitchField control={control} name="is_rte" label={t("is_rte")} />
        ) : null}
        {sf.show("bank_details") ? (
          <TextField
            control={control}
            name="bank_account_no"
            required={sf.required("bank_details")}
            label={t("bank_account_no")}
          />
        ) : null}
        {sf.show("bank_details") ? (
          <TextField
            control={control}
            name="bank_name"
            required={sf.required("bank_details")}
            label={t("bank_name")}
          />
        ) : null}
        {sf.show("bank_details") ? (
          <TextField
            control={control}
            name="bank_ifsc"
            required={sf.required("bank_details")}
            label={t("bank_ifsc")}
          />
        ) : null}
        {sf.show("note") ? (
          <TextareaField
            control={control}
            name="note"
            required={sf.required("note")}
            label={t("note")}
            className="sm:col-span-2 lg:col-span-3"
          />
        ) : null}
      </fieldset>
    </div>
  );
}

/** Guardian/family inputs. `prefix` is "" for a guardian form or "guardian." inside the admission form. */
export function GuardianFields({
  control,
  prefix = "",
}: {
  control: Control<GuardianFormValues>;
  prefix?: "" | "guardian.";
}) {
  const t = useTranslations("students");
  const sf = useSystemFieldFlags("student");
  const n = <K extends keyof GuardianFormValues>(key: K) => `${prefix}${key}` as K;
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {sf.show("father_details") ? (
        <TextField control={control} name={n("father_name")} label={t("father_name")} />
      ) : null}
      {sf.show("father_details") ? (
        <TextField
          control={control}
          name={n("father_phone")}
          label={t("father_phone")}
          type="tel"
          dir="ltr"
        />
      ) : null}
      {sf.show("father_details") ? (
        <TextField control={control} name={n("father_occupation")} label={t("father_occupation")} />
      ) : null}
      {sf.show("mother_details") ? (
        <TextField control={control} name={n("mother_name")} label={t("mother_name")} />
      ) : null}
      {sf.show("mother_details") ? (
        <TextField
          control={control}
          name={n("mother_phone")}
          label={t("mother_phone")}
          type="tel"
          dir="ltr"
        />
      ) : null}
      {sf.show("mother_details") ? (
        <TextField control={control} name={n("mother_occupation")} label={t("mother_occupation")} />
      ) : null}
      <SelectField
        control={control}
        name={n("guardian_is")}
        label={t("guardian_is")}
        options={GUARDIAN_RELATIONS.map((r) => ({ value: r, label: t(`relation_${r}`) }))}
      />
      <TextField control={control} name={n("guardian_name")} label={t("guardian_name")} required />
      <TextField control={control} name={n("guardian_relation")} label={t("guardian_relation")} />
      <TextField
        control={control}
        name={n("guardian_phone")}
        label={t("guardian_phone")}
        type="tel"
        dir="ltr"
      />
      {sf.show("guardian_email") ? (
        <TextField
          control={control}
          name={n("guardian_email")}
          label={t("guardian_email")}
          type="email"
          dir="ltr"
        />
      ) : null}
      {sf.show("guardian_occupation") ? (
        <TextField
          control={control}
          name={n("guardian_occupation")}
          label={t("guardian_occupation")}
        />
      ) : null}
      {sf.show("guardian_address") ? (
        <TextareaField
          control={control}
          name={n("guardian_address")}
          label={t("guardian_address")}
          className="sm:col-span-2 lg:col-span-3"
        />
      ) : null}
    </div>
  );
}
