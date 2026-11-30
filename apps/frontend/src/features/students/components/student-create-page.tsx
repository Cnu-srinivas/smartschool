"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { useForm, type Control } from "react-hook-form";
import { toast } from "sonner";

import { AsyncSelectField, CheckboxField, TextField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Form } from "@/components/ui/form";
import { Label } from "@/components/ui/label";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { ClassSectionField } from "@/features/academics/components/pickers";
import { useSystemFieldFlags } from "@/features/custom-fields/api";
import { CustomFieldsSection } from "@/features/custom-fields/components/custom-field-inputs";
import { customFieldErrors, type CustomValues } from "@/features/custom-fields/schemas";

import { studentsApi, useStudentMutation, useStudentSettings } from "../api";
import {
  EMPTY_GUARDIAN,
  studentCreateBody,
  studentCreateSchema,
  type Credential,
  type Guardian,
  type GuardianFormValues,
  type StudentCreateValues,
  type StudentEditValues,
} from "../schemas";
import { CredentialsDialog } from "./credentials-dialog";
import { GuardianFields, ProfileFields } from "./student-fields";

export const EMPTY_STUDENT: StudentCreateValues = {
  admission_no: "",
  admission_date: "",
  first_name: "",
  middle_name: "",
  last_name: "",
  gender: undefined as unknown as StudentCreateValues["gender"],
  date_of_birth: "",
  blood_group: "",
  religion: "",
  caste: "",
  category_id: null,
  house_id: null,
  mobile_no: "",
  email: "",
  current_address: "",
  permanent_address: "",
  city: "",
  state: "",
  postal_code: "",
  national_id_no: "",
  local_id_no: "",
  is_rte: false,
  previous_school: "",
  height_cm: "",
  weight_kg: "",
  bank_account_no: "",
  bank_name: "",
  bank_ifsc: "",
  note: "",
  class_section_id: undefined as unknown as number,
  roll_no: "",
  family_mode: "new",
  guardian_id: null,
  guardian: EMPTY_GUARDIAN,
  create_student_login: true,
  create_parent_login: true,
  send_credentials: false,
  auto_admission_no: false,
};

const SERVER_FIELDS = [
  "admission_no",
  "first_name",
  "gender",
  "date_of_birth",
  "email",
  "mobile_no",
  "class_section_id",
  "roll_no",
  "guardian_id",
  "category_id",
  "house_id",
  // fields System Fields can make required
  "admission_date",
  "middle_name",
  "last_name",
  "blood_group",
  "religion",
  "caste",
  "current_address",
  "permanent_address",
  "national_id_no",
  "local_id_no",
  "previous_school",
  "height_cm",
  "weight_kg",
  "bank_account_no",
  "bank_name",
  "bank_ifsc",
  "note",
] as const;

export function StudentCreateForm({
  onCreated,
}: {
  onCreated: (studentId: number, credentials: Credential[]) => void;
}) {
  const t = useTranslations("students");
  const settings = useStudentSettings();
  const create = useStudentMutation(studentsApi.create);
  const form = useForm<StudentCreateValues>({
    resolver: zodResolver(studentCreateSchema),
    defaultValues: EMPTY_STUDENT,
  });
  const auto = settings.data?.auto_admission_no ?? false;
  const familyMode = form.watch("family_mode");

  useEffect(() => {
    form.setValue("auto_admission_no", auto);
  }, [auto, form]);

  const [custom, setCustom] = useState<CustomValues>({});
  const [customErrors, setCustomErrors] = useState<Record<string, string>>({});
  const sf = useSystemFieldFlags("student");
  const onSubmit = (values: StudentCreateValues) =>
    create.mutate(
      { ...studentCreateBody(values), custom_fields: custom },
      {
        onSuccess: (result) => {
          toast.success(t("admitted", { admission_no: result.student.admission_no }));
          onCreated(result.student.id, result.credentials);
        },
        onError: (error) => {
          applyServerErrors(error, form.setError, [...SERVER_FIELDS]);
          setCustomErrors(customFieldErrors(error));
        },
      },
    );

  const profileControl = form.control as unknown as Control<StudentEditValues>;
  const guardianControl = form.control as unknown as Control<GuardianFormValues>;

  return (
    <Form {...form}>
      <form onSubmit={form.handleSubmit(onSubmit)} noValidate className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>{t("section_student")}</CardTitle>
          </CardHeader>
          <CardContent>
            <ProfileFields control={profileControl} autoAdmissionNo={auto} />
          </CardContent>
        </Card>
        <CustomFieldsSection
          entity="student"
          values={custom}
          onChange={setCustom}
          errors={customErrors}
        />
        <Card>
          <CardHeader>
            <CardTitle>{t("section_enrollment")}</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            <ClassSectionField
              control={form.control}
              name="class_section_id"
              label={t("class_section")}
              required
            />
            {sf.show("roll_no") ? (
              <TextField
                control={form.control}
                name="roll_no"
                label={t("roll_no")}
                required={sf.required("roll_no")}
              />
            ) : null}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>{t("section_family")}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <RadioGroup
              value={familyMode}
              onValueChange={(v) => form.setValue("family_mode", v as "new" | "sibling")}
              className="flex flex-wrap gap-4"
              aria-label={t("section_family")}
            >
              <div className="flex items-center gap-2">
                <RadioGroupItem value="new" id="family-new" />
                <Label htmlFor="family-new">{t("family_new")}</Label>
              </div>
              <div className="flex items-center gap-2">
                <RadioGroupItem value="sibling" id="family-sibling" />
                <Label htmlFor="family-sibling">{t("family_sibling")}</Label>
              </div>
            </RadioGroup>
            {familyMode === "sibling" ? (
              <AsyncSelectField<StudentCreateValues, "guardian_id", Guardian>
                control={form.control}
                name="guardian_id"
                label={t("sibling_family")}
                description={t("sibling_family_hint")}
                required
                endpoint="/guardians"
                toOption={(g) => ({
                  value: g.id,
                  label: g.display_name,
                  description: g.children
                    .map((c) => `${c.full_name} (${c.admission_no})`)
                    .join(", "),
                })}
              />
            ) : (
              <GuardianFields control={guardianControl} prefix="guardian." />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>{t("section_logins")}</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3">
            <CheckboxField
              control={form.control}
              name="create_student_login"
              label={t("create_student_login")}
            />
            <CheckboxField
              control={form.control}
              name="create_parent_login"
              label={t("create_parent_login")}
              description={t("create_parent_login_hint")}
            />
            <CheckboxField
              control={form.control}
              name="send_credentials"
              label={t("send_credentials")}
            />
          </CardContent>
        </Card>
        <div className="flex justify-end">
          <Button type="submit" disabled={create.isPending}>
            {create.isPending ? (
              <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
            ) : null}
            {t("admit_student")}
          </Button>
        </div>
      </form>
    </Form>
  );
}

export function StudentCreatePage() {
  const t = useTranslations("students");
  const router = useRouter();
  const [created, setCreated] = useState<{ id: number; credentials: Credential[] } | null>(null);
  return (
    <RequirePermission perm="student:add">
      <PageHeader title={t("admit_student")} description={t("admit_student_description")} />
      <StudentCreateForm
        onCreated={(id, credentials) => {
          if (credentials.some((c) => c.password)) setCreated({ id, credentials });
          else router.push(`/admin/students/${id}`);
        }}
      />
      <CredentialsDialog
        credentials={created?.credentials ?? null}
        onClose={() => {
          if (created) router.push(`/admin/students/${created.id}`);
          setCreated(null);
        }}
      />
    </RequirePermission>
  );
}
