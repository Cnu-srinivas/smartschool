"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Ban, Camera, Pencil, Trash2, UserCheck, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useForm, type Control } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { EntityFormSheet, applyServerErrors } from "@/components/form";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  CustomFieldsSection,
  useCustomFieldDisplay,
} from "@/features/custom-fields/components/custom-field-inputs";
import {
  customFieldErrors,
  mergeCustomValues,
  type CustomValues,
} from "@/features/custom-fields/schemas";
import { Can, usePermission } from "@/lib/permissions";

import { studentsApi, useStudent, useStudentMutation } from "../api";
import {
  profileToBody,
  studentEditSchema,
  studentToEditValues,
  type Student,
  type StudentEditValues,
} from "../schemas";
import { ProfileFields } from "./student-fields";
import { DisableDialog } from "./students-page";
import { DocumentsTab, EnrollmentsTab, GuardianTab, LoginsTab, TimelineTab } from "./student-tabs";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm break-words">
        {children || <span className="text-muted-foreground">—</span>}
      </dd>
    </div>
  );
}

function ProfileTab({ student }: { student: Student }) {
  const t = useTranslations("students");
  // Custom fields with their labels (definitions first, undeclared keys as stored).
  const custom = useCustomFieldDisplay("student", student.custom_fields);
  return (
    <Card>
      <CardContent>
        <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label={t("admission_no")}>{student.admission_no}</Field>
          <Field label={t("admission_date")}>
            {student.admission_date ? <DateText value={student.admission_date} /> : null}
          </Field>
          <Field label={t("date_of_birth")}>
            {student.date_of_birth ? <DateText value={student.date_of_birth} /> : null}
          </Field>
          <Field label={t("gender")}>{student.gender ? t(`gender_${student.gender}`) : null}</Field>
          <Field label={t("blood_group")}>{student.blood_group}</Field>
          <Field label={t("category")}>{student.category?.name}</Field>
          <Field label={t("house")}>{student.house?.name}</Field>
          <Field label={t("religion")}>{student.religion}</Field>
          <Field label={t("caste")}>{student.caste}</Field>
          <Field label={t("mobile_no")}>{student.mobile_no}</Field>
          <Field label={t("email")}>{student.email}</Field>
          <Field label={t("city")}>{student.city}</Field>
          <Field label={t("current_address")}>{student.current_address}</Field>
          <Field label={t("permanent_address")}>{student.permanent_address}</Field>
          <Field label={t("national_id_no")}>{student.national_id_no}</Field>
          <Field label={t("local_id_no")}>{student.local_id_no}</Field>
          <Field label={t("is_rte")}>{student.is_rte ? t("yes") : t("no")}</Field>
          <Field label={t("previous_school")}>{student.previous_school}</Field>
          <Field label={t("height_cm")}>{student.height_cm}</Field>
          <Field label={t("weight_kg")}>{student.weight_kg}</Field>
          <Field label={t("bank_account_no")}>{student.bank_account_no}</Field>
          <Field label={t("bank_name")}>{student.bank_name}</Field>
          <Field label={t("bank_ifsc")}>{student.bank_ifsc}</Field>
          <Field label={t("note")}>{student.note}</Field>
          {custom.map((item) => (
            <Field key={item.key} label={item.label}>
              {item.value}
            </Field>
          ))}
        </dl>
      </CardContent>
    </Card>
  );
}

function EditSheet({
  student,
  open,
  onOpenChange,
}: {
  student: Student;
  open: boolean;
  onOpenChange: (o: boolean) => void;
}) {
  const t = useTranslations("students");
  const update = useStudentMutation((body: Record<string, unknown>) =>
    studentsApi.update(student.id, body),
  );
  const form = useForm<StudentEditValues>({
    resolver: zodResolver(studentEditSchema),
    defaultValues: studentToEditValues(student),
  });
  const [custom, setCustom] = useState<CustomValues>({});
  const [customErrors, setCustomErrors] = useState<Record<string, string>>({});
  useEffect(() => {
    if (open) {
      form.reset(studentToEditValues(student));
      setCustom(student.custom_fields ?? {});
      setCustomErrors({});
    }
  }, [open, student, form]);
  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={t("edit_student")}
      form={form}
      pending={update.isPending}
      className="sm:max-w-3xl"
      onSubmit={(values) =>
        update.mutate(
          {
            ...profileToBody(values),
            custom_fields: mergeCustomValues(student.custom_fields ?? {}, custom),
          },
          {
            onSuccess: () => {
              toast.success(t("saved"));
              onOpenChange(false);
            },
            onError: (e) => {
              applyServerErrors(e, form.setError, [
                "admission_no",
                "email",
                "first_name",
                "category_id",
                "house_id",
                "religion",
                "caste",
                "middle_name",
                "last_name",
                "admission_date",
                "blood_group",
              ]);
              setCustomErrors(customFieldErrors(e));
            },
          },
        )
      }
    >
      <ProfileFields control={form.control as Control<StudentEditValues>} />
      <div className="mt-6">
        <CustomFieldsSection
          entity="student"
          values={custom}
          onChange={setCustom}
          errors={customErrors}
        />
      </div>
    </EntityFormSheet>
  );
}

function PhotoControl({ student }: { student: Student }) {
  const t = useTranslations("students");
  const input = useRef<HTMLInputElement>(null);
  const canEdit = usePermission("student", "edit");
  const upload = useStudentMutation((file: File) => studentsApi.uploadPhoto(student.id, file));
  const remove = useStudentMutation(() => studentsApi.removePhoto(student.id));
  const initials = student.full_name
    .split(" ")
    .slice(0, 2)
    .map((p) => p[0] ?? "")
    .join("");
  return (
    <div className="flex flex-col items-center gap-2">
      <Avatar className="size-24">
        {student.photo_url ? <AvatarImage src={student.photo_url} alt={student.full_name} /> : null}
        <AvatarFallback className="text-2xl">{initials}</AvatarFallback>
      </Avatar>
      {canEdit ? (
        <div className="flex gap-1">
          <input
            ref={input}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif"
            className="sr-only"
            tabIndex={-1}
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (file) upload.mutate(file, { onSuccess: () => toast.success(t("photo_updated")) });
            }}
          />
          <Button
            size="sm"
            variant="outline"
            onClick={() => input.current?.click()}
            disabled={upload.isPending}
          >
            <Camera data-icon="inline-start" aria-hidden />
            {t("change_photo")}
          </Button>
          {student.photo_file_id ? (
            <Button
              size="icon-sm"
              variant="ghost"
              aria-label={t("remove_photo")}
              onClick={() => remove.mutate(undefined)}
            >
              <X aria-hidden />
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

export function StudentDetailsPage({ studentId }: { studentId: number }) {
  const t = useTranslations("students");
  const tc = useTranslations("common");
  const router = useRouter();
  const query = useStudent(studentId);
  const [dialog, setDialog] = useState<"edit" | "disable" | "enable" | "delete" | null>(null);
  const disable = useStudentMutation(
    (v: { disable_reason_id: number | null; note: string | null }) =>
      studentsApi.disable(studentId, v),
  );
  const enable = useStudentMutation(() => studentsApi.enable(studentId));
  const remove = useStudentMutation(() => studentsApi.remove(studentId));
  const canTimeline = usePermission("student_timeline", "view");

  if (query.isPending) {
    return (
      <div className="space-y-4" aria-busy>
        <Skeleton className="h-24 w-full" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const student = query.data;

  return (
    <RequirePermission perm="student:view">
      <PageHeader
        title={student.full_name}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <span>{student.admission_no}</span>
            {student.enrollment ? <span>· {student.enrollment.class_section_label}</span> : null}
            {student.enrollment?.roll_no ? (
              <span>
                · {t("roll_no")} {student.enrollment.roll_no}
              </span>
            ) : null}
            <StatusBadge status={student.is_active ? "active" : "disabled"} />
          </span>
        }
        actions={
          <>
            <Can perm="student:edit">
              <Button variant="outline" onClick={() => setDialog("edit")}>
                <Pencil data-icon="inline-start" aria-hidden />
                {tc("edit")}
              </Button>
            </Can>
            <Can perm="disable_student:edit">
              {student.is_active ? (
                <Button variant="outline" onClick={() => setDialog("disable")}>
                  <Ban data-icon="inline-start" aria-hidden />
                  {t("disable")}
                </Button>
              ) : (
                <Button variant="outline" onClick={() => setDialog("enable")}>
                  <UserCheck data-icon="inline-start" aria-hidden />
                  {t("enable")}
                </Button>
              )}
            </Can>
            <Can perm="student:delete">
              <Button variant="destructive" onClick={() => setDialog("delete")}>
                <Trash2 data-icon="inline-start" aria-hidden />
                {tc("delete")}
              </Button>
            </Can>
          </>
        }
      />
      {!student.is_active ? (
        <p className="mb-4 text-sm text-muted-foreground" role="status">
          {t("disabled_info", {
            reason: student.disable_reason?.name ?? t("no_reason"),
            note: student.disabled_note ?? "",
          })}
        </p>
      ) : null}
      <div className="grid gap-6 lg:grid-cols-[10rem_1fr]">
        <PhotoControl student={student} />
        <Tabs defaultValue="profile" className="min-w-0">
          <TabsList className="flex-wrap">
            <TabsTrigger value="profile">{t("tab_profile")}</TabsTrigger>
            <TabsTrigger value="guardian">{t("tab_guardian")}</TabsTrigger>
            <TabsTrigger value="enrollments">{t("tab_enrollments")}</TabsTrigger>
            <TabsTrigger value="documents">{t("tab_documents")}</TabsTrigger>
            {canTimeline ? <TabsTrigger value="timeline">{t("tab_timeline")}</TabsTrigger> : null}
            <TabsTrigger value="logins">{t("tab_logins")}</TabsTrigger>
          </TabsList>
          <TabsContent value="profile" className="pt-3">
            <ProfileTab student={student} />
          </TabsContent>
          <TabsContent value="guardian" className="pt-3">
            <GuardianTab student={student} />
          </TabsContent>
          <TabsContent value="enrollments" className="pt-3">
            <EnrollmentsTab student={student} />
          </TabsContent>
          <TabsContent value="documents" className="pt-3">
            <DocumentsTab student={student} />
          </TabsContent>
          {canTimeline ? (
            <TabsContent value="timeline" className="pt-3">
              <TimelineTab student={student} />
            </TabsContent>
          ) : null}
          <TabsContent value="logins" className="pt-3">
            <LoginsTab student={student} />
          </TabsContent>
        </Tabs>
      </div>
      <EditSheet
        student={student}
        open={dialog === "edit"}
        onOpenChange={(o) => !o && setDialog(null)}
      />
      <DisableDialog
        open={dialog === "disable"}
        onOpenChange={(o) => !o && setDialog(null)}
        title={t("disable_title", { name: student.full_name })}
        pending={disable.isPending}
        onSubmit={(v) =>
          disable.mutate(
            { disable_reason_id: v.disable_reason_id, note: v.note || null },
            {
              onSuccess: () => {
                toast.success(t("disabled"));
                setDialog(null);
              },
            },
          )
        }
      />
      {dialog === "enable" ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={t("enable_title", { name: student.full_name })}
          confirmLabel={t("enable")}
          pending={enable.isPending}
          onConfirm={() =>
            enable.mutate(undefined, {
              onSuccess: () => {
                toast.success(t("enabled"));
                setDialog(null);
              },
            })
          }
        />
      ) : null}
      {dialog === "delete" ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={t("delete_title", { name: student.full_name })}
          description={t("soft_delete_hint")}
          confirmLabel={tc("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(undefined, {
              onSuccess: () => {
                toast.success(t("deleted"));
                router.push("/admin/students");
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
