"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Check, Download, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useEffect, useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import {
  CheckboxField,
  EntityFormDialog,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ClassSectionField } from "@/features/academics/components/pickers";
import { CredentialsDialog } from "@/features/students/components/credentials-dialog";
import type { Credential } from "@/features/students/schemas";
import { Can } from "@/lib/permissions";

import { admissionsApi, useAdmission, useAdmissionMutation } from "../api";
import {
  approveSchema,
  rejectSchema,
  type Admission,
  type ApproveValues,
  type RejectValues,
} from "../schemas";
import { AdmissionStatusBadge } from "./admissions-page";

function Item({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm break-words">{children || "—"}</dd>
    </div>
  );
}

function Details({ a }: { a: Admission }) {
  const t = useTranslations("admissions");
  const ts = useTranslations("students");
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader>
          <CardTitle>{t("applicant")}</CardTitle>
        </CardHeader>
        <CardContent className="flex gap-4">
          {a.photo_url ? (
            // eslint-disable-next-line @next/next/no-img-element -- signed URL
            <img
              src={a.photo_url}
              alt={a.full_name}
              className="size-24 rounded-md border object-cover"
            />
          ) : null}
          <dl className="grid flex-1 gap-3 sm:grid-cols-2">
            <Item label={ts("date_of_birth")}>
              <DateText value={a.date_of_birth} />
            </Item>
            <Item label={ts("gender")}>{ts(`gender_${a.gender}`)}</Item>
            <Item label={ts("blood_group")}>{a.blood_group}</Item>
            <Item label={ts("category")}>{a.category?.name}</Item>
            <Item label={ts("mobile_no")}>{a.mobile_no}</Item>
            <Item label={ts("email")}>{a.email}</Item>
            <Item label={ts("current_address")}>{a.current_address}</Item>
            <Item label={ts("previous_school")}>{a.previous_school}</Item>
            <Item label={ts("national_id_no")}>{a.national_id_no}</Item>
            <Item label={ts("note")}>{a.note}</Item>
          </dl>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>{t("parents")}</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-3 sm:grid-cols-2">
            <Item label={ts("father_name")}>{a.father_name}</Item>
            <Item label={ts("father_phone")}>{a.father_phone}</Item>
            <Item label={ts("mother_name")}>{a.mother_name}</Item>
            <Item label={ts("mother_phone")}>{a.mother_phone}</Item>
            <Item label={ts("guardian_name")}>{a.guardian_name}</Item>
            <Item label={ts("guardian_relation")}>{a.guardian_relation}</Item>
            <Item label={ts("guardian_phone")}>{a.guardian_phone}</Item>
            <Item label={ts("guardian_email")}>{a.guardian_email}</Item>
            <Item label={ts("guardian_address")}>{a.guardian_address}</Item>
          </dl>
        </CardContent>
      </Card>
      <Card className="lg:col-span-2">
        <CardHeader>
          <CardTitle>{t("documents_title")}</CardTitle>
        </CardHeader>
        <CardContent>
          {a.documents.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("no_documents")}</p>
          ) : (
            <ul className="divide-y rounded-md border">
              {a.documents.map((d) => (
                <li key={d.id} className="flex items-center gap-2 p-3 text-sm">
                  <span className="flex-1">{d.original_name}</span>
                  <Button size="icon-sm" variant="ghost" asChild>
                    <a href={d.url} target="_blank" rel="noreferrer" aria-label={t("download")}>
                      <Download aria-hidden />
                    </a>
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export function AdmissionReviewPage({ admissionId }: { admissionId: number }) {
  const t = useTranslations("admissions");
  const tc = useTranslations("common");
  const router = useRouter();
  const query = useAdmission(admissionId);
  const [dialog, setDialog] = useState<"approve" | "reject" | "delete" | null>(null);
  const [credentials, setCredentials] = useState<{ studentId: number; list: Credential[] } | null>(
    null,
  );
  const approve = useAdmissionMutation((body: Record<string, unknown>) =>
    admissionsApi.approve(admissionId, body),
  );
  const reject = useAdmissionMutation((reason: string) =>
    admissionsApi.reject(admissionId, reason),
  );
  const remove = useAdmissionMutation(() => admissionsApi.remove(admissionId));
  const approveForm = useForm<ApproveValues>({ resolver: zodResolver(approveSchema) });
  const rejectForm = useForm<RejectValues>({
    resolver: zodResolver(rejectSchema),
    defaultValues: { reason: "" },
  });

  useEffect(() => {
    if (dialog === "approve" && query.data)
      approveForm.reset({
        admission_no: "",
        roll_no: "",
        class_section_id: query.data.class_section.id,
        create_student_login: true,
        create_parent_login: true,
        send_credentials: false,
      });
    if (dialog === "reject") rejectForm.reset({ reason: "" });
  }, [dialog, query.data, approveForm, rejectForm]);

  if (query.isPending) return <Skeleton className="h-96 w-full" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const a = query.data;
  const pending = a.status === "submitted";

  return (
    <RequirePermission perm="online_admission:view">
      <PageHeader
        title={a.full_name}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <span dir="ltr">{a.reference_no}</span>
            <span>
              · {a.class_section.name} · {a.academic_year.name}
            </span>
            <AdmissionStatusBadge status={a.status} />
          </span>
        }
        actions={
          <>
            {pending ? (
              <Can perm="online_admission:edit">
                <Button onClick={() => setDialog("approve")}>
                  <Check data-icon="inline-start" aria-hidden />
                  {t("approve")}
                </Button>
                <Button variant="outline" onClick={() => setDialog("reject")}>
                  <X data-icon="inline-start" aria-hidden />
                  {t("reject")}
                </Button>
              </Can>
            ) : null}
            {a.status !== "approved" ? (
              <Can perm="online_admission:delete">
                <Button variant="destructive" onClick={() => setDialog("delete")}>
                  <Trash2 data-icon="inline-start" aria-hidden />
                  {tc("delete")}
                </Button>
              </Can>
            ) : null}
          </>
        }
      />
      {a.status === "approved" && a.student_id ? (
        <Alert className="mb-4">
          <AlertTitle>{t("approved_info", { by: a.reviewed_by ?? "" })}</AlertTitle>
          <AlertDescription>
            <Link href={`/admin/students/${a.student_id}`} className="underline">
              {t("open_student")}
            </Link>
          </AlertDescription>
        </Alert>
      ) : null}
      {a.status === "rejected" ? (
        <Alert variant="destructive" className="mb-4">
          <AlertTitle>{t("rejected_info", { by: a.reviewed_by ?? "" })}</AlertTitle>
          <AlertDescription>{a.rejection_reason}</AlertDescription>
        </Alert>
      ) : null}
      <Details a={a} />
      <EntityFormDialog
        open={dialog === "approve"}
        onOpenChange={(o) => !o && setDialog(null)}
        title={t("approve_title")}
        description={t("approve_hint")}
        form={approveForm}
        pending={approve.isPending}
        submitLabel={t("approve")}
        onSubmit={(v) =>
          approve.mutate(
            { ...v, admission_no: v.admission_no || null, roll_no: v.roll_no || null },
            {
              onSuccess: (r) => {
                toast.success(t("approved"));
                setDialog(null);
                if (r.credentials.some((c) => c.password))
                  setCredentials({ studentId: r.student_id, list: r.credentials });
              },
              onError: (e) =>
                applyServerErrors(e, approveForm.setError, [
                  "admission_no",
                  "roll_no",
                  "class_section_id",
                ]),
            },
          )
        }
      >
        <TextField
          control={approveForm.control}
          name="admission_no"
          label={t("admission_no")}
          description={t("admission_no_hint")}
        />
        <ClassSectionField
          control={approveForm.control}
          name="class_section_id"
          label={t("class_section")}
          initialOption={{ value: a.class_section.id, label: a.class_section.name }}
        />
        <TextField control={approveForm.control} name="roll_no" label={t("roll_no")} />
        <CheckboxField
          control={approveForm.control}
          name="create_student_login"
          label={t("create_student_login")}
        />
        <CheckboxField
          control={approveForm.control}
          name="create_parent_login"
          label={t("create_parent_login")}
        />
        <CheckboxField
          control={approveForm.control}
          name="send_credentials"
          label={t("send_credentials")}
        />
      </EntityFormDialog>
      <EntityFormDialog
        open={dialog === "reject"}
        onOpenChange={(o) => !o && setDialog(null)}
        title={t("reject_title")}
        form={rejectForm}
        pending={reject.isPending}
        submitLabel={t("reject")}
        onSubmit={(v) =>
          reject.mutate(v.reason, {
            onSuccess: () => {
              toast.success(t("rejected"));
              setDialog(null);
            },
          })
        }
      >
        <TextareaField
          control={rejectForm.control}
          name="reason"
          label={t("rejection_reason")}
          required
        />
      </EntityFormDialog>
      {dialog === "delete" ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={t("delete_title")}
          confirmLabel={tc("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(undefined, {
              onSuccess: () => {
                toast.success(t("deleted"));
                router.push("/admin/admissions");
              },
            })
          }
        />
      ) : null}
      <CredentialsDialog
        credentials={credentials?.list ?? null}
        onClose={() => {
          const id = credentials?.studentId;
          setCredentials(null);
          if (id) router.push(`/admin/students/${id}`);
        }}
      />
    </RequirePermission>
  );
}
