"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { type ReactNode, useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import {
  DateField,
  MoneyField,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/skeleton";
import { useSystemFieldFlags } from "@/features/custom-fields/api";
import { CustomFieldsSection } from "@/features/custom-fields/components/custom-field-inputs";
import { customFieldErrors, type CustomValues } from "@/features/custom-fields/schemas";

import { hrApi, useMasterOptions, useStaff, useStaffMutation } from "../api";
import {
  CONTRACT_TYPES,
  GENDERS,
  MARITAL_STATUSES,
  staffFormSchema,
  type Staff,
  type StaffFormValues,
} from "../schemas";

const NONE = "none";
const TEXT_FIELDS = [
  "employee_id", "first_name", "last_name", "father_name", "mother_name", "email", "phone",
  "emergency_phone", "current_address", "permanent_address", "qualification", "work_experience",
  "work_shift", "work_location", "epf_no", "bank_account_name", "bank_account_no", "bank_name",
  "bank_branch", "bank_ifsc", "note",
] as const; // prettier-ignore

const EMPTY: StaffFormValues = {
  employee_id: "", first_name: "", last_name: "", father_name: "", mother_name: "",
  gender: NONE, date_of_birth: "", marital_status: NONE, email: "", phone: "",
  emergency_phone: "", current_address: "", permanent_address: "", department_id: 0,
  designation_id: 0, qualification: "", work_experience: "", date_of_joining: "",
  date_of_leaving: "", contract_type: NONE, work_shift: "", work_location: "",
  basic_salary: "", epf_no: "", bank_account_name: "", bank_account_no: "", bank_name: "",
  bank_branch: "", bank_ifsc: "", note: "",
}; // prettier-ignore

export function toFormValues(staff: Staff): StaffFormValues {
  const values = { ...EMPTY };
  for (const field of TEXT_FIELDS) values[field] = staff[field] ?? "";
  return {
    ...values,
    gender: staff.gender ?? NONE,
    marital_status: staff.marital_status ?? NONE,
    contract_type: staff.contract_type ?? NONE,
    date_of_birth: staff.date_of_birth ?? "",
    date_of_joining: staff.date_of_joining ?? "",
    date_of_leaving: staff.date_of_leaving ?? "",
    department_id: staff.department_id ?? 0,
    designation_id: staff.designation_id ?? 0,
    basic_salary: staff.basic_salary,
  };
}

/** Form values -> API body: "" and sentinels become null; the server validates everything. */
export function toBody(values: StaffFormValues, custom: CustomValues, isEdit: boolean) {
  const body: Record<string, unknown> = {};
  for (const field of TEXT_FIELDS) body[field] = values[field] === "" ? null : values[field];
  if (!isEdit && body.employee_id === null) delete body.employee_id; // auto-generated
  for (const field of ["gender", "marital_status", "contract_type"] as const) {
    body[field] = values[field] === NONE || values[field] === "" ? null : values[field];
  }
  for (const field of ["date_of_birth", "date_of_joining", "date_of_leaving"] as const) {
    body[field] = values[field] || null;
  }
  body.department_id = values.department_id || null;
  body.designation_id = values.designation_id || null;
  body.basic_salary = values.basic_salary || "0.00";
  // Definition-driven custom fields (validated by the server); undeclared stored keys are kept.
  body.custom_fields = custom;
  return body;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{children}</CardContent>
    </Card>
  );
}

export function StaffFormPage({ staffId }: { staffId?: number }) {
  const t = useTranslations("hr");
  const isEdit = staffId !== undefined;
  const existing = useStaff(staffId ?? 0, isEdit);
  const perm = isEdit ? "staff:edit" : "staff:add";
  return (
    <RequirePermission perm={perm}>
      <PageHeader title={isEdit ? t("edit_staff") : t("add_staff")} />
      {isEdit && existing.isPending ? (
        <Skeleton className="h-96 w-full" />
      ) : isEdit && existing.error ? (
        <ErrorState error={existing.error} onRetry={() => void existing.refetch()} />
      ) : (
        <StaffForm staff={isEdit ? existing.data : undefined} />
      )}
    </RequirePermission>
  );
}

function StaffForm({ staff }: { staff?: Staff }) {
  const t = useTranslations("hr");
  const router = useRouter();
  const departments = useMasterOptions("departments");
  const designations = useMasterOptions("designations");
  const form = useForm<StaffFormValues>({
    resolver: zodResolver(staffFormSchema),
    defaultValues: EMPTY,
  });
  const [custom, setCustom] = useState<CustomValues>({});
  const [customErrors, setCustomErrors] = useState<Record<string, string>>({});
  const sf = useSystemFieldFlags("staff");
  const save = useStaffMutation((body: Record<string, unknown>) =>
    staff ? hrApi.updateStaff(staff.id, body) : hrApi.createStaff(body),
  );

  useEffect(() => {
    if (staff) {
      form.reset(toFormValues(staff));
      setCustom(staff.custom_fields ?? {});
    }
  }, [staff, form]);

  const noneOption = { value: "0", label: t("none") };
  const deptOptions = [
    noneOption,
    ...(departments.data ?? []).map((d) => ({ value: String(d.id), label: d.name })),
  ];
  const desigOptions = [
    noneOption,
    ...(designations.data ?? []).map((d) => ({ value: String(d.id), label: d.name })),
  ];
  const enumOptions = (values: readonly string[], prefix: string) => [
    { value: NONE, label: t("not_set") },
    ...values.map((v) => ({ value: v, label: t(`${prefix}_${v}`) })),
  ];

  const onSubmit = (values: StaffFormValues) =>
    save.mutate(toBody(values, custom, Boolean(staff)), {
      onSuccess: (saved) => {
        toast.success(staff ? t("saved") : t("staff_created"));
        router.push(`/admin/hr/staff/${saved.id}`);
      },
      onError: (error) => {
        applyServerErrors(error, form.setError, [
          ...TEXT_FIELDS,
          "date_of_birth",
          "date_of_joining",
          "date_of_leaving",
          "basic_salary",
          "department_id",
          "designation_id",
          "marital_status",
          "contract_type",
        ]);
        setCustomErrors(customFieldErrors(error));
      },
    });

  const c = form.control;
  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} className="space-y-4" noValidate>
        <Section title={t("section_basic")}>
          <TextField
            control={c}
            name="employee_id"
            label={t("employee_id")}
            description={staff ? undefined : t("employee_id_hint")}
          />
          <TextField control={c} name="first_name" label={t("first_name")} required />
          {sf.show("last_name") ? (
            <TextField
              control={c}
              name="last_name"
              required={sf.required("last_name")}
              label={t("last_name")}
            />
          ) : null}
          <SelectField
            control={c}
            name="gender"
            label={t("gender")}
            options={enumOptions(GENDERS, "gender")}
          />
          <DateField control={c} name="date_of_birth" label={t("date_of_birth")} />
          {sf.show("marital_status") ? (
            <SelectField
              control={c}
              name="marital_status"
              required={sf.required("marital_status")}
              label={t("marital_status")}
              options={enumOptions(MARITAL_STATUSES, "marital")}
            />
          ) : null}
          {sf.show("father_name") ? (
            <TextField
              control={c}
              name="father_name"
              required={sf.required("father_name")}
              label={t("father_name")}
            />
          ) : null}
          {sf.show("mother_name") ? (
            <TextField
              control={c}
              name="mother_name"
              required={sf.required("mother_name")}
              label={t("mother_name")}
            />
          ) : null}
        </Section>
        <Section title={t("section_contact")}>
          <TextField control={c} name="email" label={t("email")} type="email" dir="ltr" />
          {sf.show("phone") ? (
            <TextField
              control={c}
              name="phone"
              required={sf.required("phone")}
              label={t("phone")}
              dir="ltr"
            />
          ) : null}
          {sf.show("emergency_phone") ? (
            <TextField
              control={c}
              name="emergency_phone"
              required={sf.required("emergency_phone")}
              label={t("emergency_phone")}
              dir="ltr"
            />
          ) : null}
          {sf.show("current_address") ? (
            <TextareaField
              control={c}
              name="current_address"
              required={sf.required("current_address")}
              label={t("current_address")}
            />
          ) : null}
          {sf.show("permanent_address") ? (
            <TextareaField
              control={c}
              name="permanent_address"
              required={sf.required("permanent_address")}
              label={t("permanent_address")}
            />
          ) : null}
        </Section>
        <Section title={t("section_employment")}>
          {sf.show("department") ? (
            <SelectField
              control={c}
              name="department_id"
              required={sf.required("department")}
              label={t("department")}
              options={deptOptions}
              numeric
            />
          ) : null}
          {sf.show("designation") ? (
            <SelectField
              control={c}
              name="designation_id"
              required={sf.required("designation")}
              label={t("designation")}
              options={desigOptions}
              numeric
            />
          ) : null}
          {sf.show("contract_type") ? (
            <SelectField
              control={c}
              name="contract_type"
              required={sf.required("contract_type")}
              label={t("contract_type")}
              options={enumOptions(CONTRACT_TYPES, "contract")}
            />
          ) : null}
          {sf.show("date_of_joining") ? (
            <DateField
              control={c}
              name="date_of_joining"
              required={sf.required("date_of_joining")}
              label={t("date_of_joining")}
            />
          ) : null}
          <DateField control={c} name="date_of_leaving" label={t("date_of_leaving")} />
          {sf.show("work_shift") ? (
            <TextField
              control={c}
              name="work_shift"
              required={sf.required("work_shift")}
              label={t("work_shift")}
            />
          ) : null}
          {sf.show("work_location") ? (
            <TextField
              control={c}
              name="work_location"
              required={sf.required("work_location")}
              label={t("work_location")}
            />
          ) : null}
          {sf.show("qualification") ? (
            <TextareaField
              control={c}
              name="qualification"
              required={sf.required("qualification")}
              label={t("qualification")}
            />
          ) : null}
          {sf.show("work_experience") ? (
            <TextareaField
              control={c}
              name="work_experience"
              required={sf.required("work_experience")}
              label={t("work_experience")}
            />
          ) : null}
        </Section>
        <Section title={t("section_payroll_bank")}>
          {sf.show("basic_salary") ? (
            <MoneyField control={c} name="basic_salary" label={t("basic_salary")} />
          ) : null}
          {sf.show("epf_no") ? (
            <TextField
              control={c}
              name="epf_no"
              required={sf.required("epf_no")}
              label={t("epf_no")}
            />
          ) : null}
          {sf.show("bank_details") ? (
            <TextField control={c} name="bank_account_name" label={t("bank_account_name")} />
          ) : null}
          {sf.show("bank_details") ? (
            <TextField control={c} name="bank_account_no" label={t("bank_account_no")} dir="ltr" />
          ) : null}
          {sf.show("bank_details") ? (
            <TextField control={c} name="bank_name" label={t("bank_name")} />
          ) : null}
          {sf.show("bank_details") ? (
            <TextField control={c} name="bank_branch" label={t("bank_branch")} />
          ) : null}
          {sf.show("bank_details") ? (
            <TextField control={c} name="bank_ifsc" label={t("bank_ifsc")} dir="ltr" />
          ) : null}
        </Section>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t("section_other")}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {sf.show("note") ? (
              <TextareaField
                control={c}
                name="note"
                required={sf.required("note")}
                label={t("note")}
              />
            ) : null}
          </CardContent>
        </Card>
        <CustomFieldsSection
          entity="staff"
          values={custom}
          onChange={setCustom}
          errors={customErrors}
          title={t("custom_fields")}
        />
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={() => router.back()}>
            {t("cancel")}
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {staff ? t("save") : t("add_staff")}
          </Button>
        </div>
      </form>
    </Form>
  );
}
