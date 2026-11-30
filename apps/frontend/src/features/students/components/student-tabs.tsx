"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Download, KeyRound, Link2, Pencil, Plus, Split, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  AsyncSelectField,
  CheckboxField,
  DateField,
  EntityFormDialog,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardAction, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ClassSectionField } from "@/features/academics/components/pickers";
import { Can, usePermission } from "@/lib/permissions";

import { studentsApi, useStudentMutation, useStudentPart } from "../api";
import {
  guardianFormSchema,
  guardianToBody,
  guardianToForm,
  timelineFormSchema,
  type Credential,
  type EnrollmentInfo,
  type Guardian,
  type GuardianFormValues,
  type Student,
  type TimelineFormValues,
  type TimelineItem,
} from "../schemas";
import { CredentialsDialog } from "./credentials-dialog";
import { GuardianFields } from "./student-fields";

/* ------------------------------------------ guardian ------------------------------------------ */

const linkSchema = z
  .object({ guardian_id: z.number().int().positive().nullable() })
  .refine((v) => v.guardian_id !== null, { path: ["guardian_id"], message: "required" });
type LinkValues = z.infer<typeof linkSchema>;

export function GuardianTab({ student }: { student: Student }) {
  const t = useTranslations("students");
  const guardian = student.guardian;
  const [dialog, setDialog] = useState<"edit" | "link" | "separate" | null>(null);
  const update = useStudentMutation((body: Record<string, unknown>) =>
    studentsApi.updateGuardian(guardian?.id ?? 0, body),
  );
  const link = useStudentMutation((guardianId: number) =>
    studentsApi.linkGuardian(student.id, guardianId),
  );
  const separate = useStudentMutation(() => studentsApi.separateGuardian(student.id));
  const form = useForm<GuardianFormValues>({ resolver: zodResolver(guardianFormSchema) });
  const linkForm = useForm<LinkValues>({
    resolver: zodResolver(linkSchema),
    defaultValues: { guardian_id: null },
  });
  useEffect(() => {
    if (dialog === "edit" && guardian) form.reset(guardianToForm(guardian));
    if (dialog === "link") linkForm.reset({ guardian_id: null });
  }, [dialog, guardian, form, linkForm]);

  const siblings = guardian?.children.filter((c) => c.id !== student.id) ?? [];
  const row = (label: string, value: string | null) => (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm">{value || "—"}</dd>
    </div>
  );

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{guardian?.display_name ?? t("no_guardian")}</CardTitle>
          <CardAction className="flex flex-wrap gap-2">
            <Can perm="student:edit">
              {guardian ? (
                <Button size="sm" variant="outline" onClick={() => setDialog("edit")}>
                  <Pencil data-icon="inline-start" aria-hidden />
                  {t("edit_guardian")}
                </Button>
              ) : null}
              <Button size="sm" variant="outline" onClick={() => setDialog("link")}>
                <Link2 data-icon="inline-start" aria-hidden />
                {t("link_sibling")}
              </Button>
              {siblings.length > 0 ? (
                <Button size="sm" variant="outline" onClick={() => setDialog("separate")}>
                  <Split data-icon="inline-start" aria-hidden />
                  {t("separate_family")}
                </Button>
              ) : null}
            </Can>
          </CardAction>
        </CardHeader>
        {guardian ? (
          <CardContent>
            <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {row(t("father_name"), guardian.father_name)}
              {row(t("father_phone"), guardian.father_phone)}
              {row(t("father_occupation"), guardian.father_occupation)}
              {row(t("mother_name"), guardian.mother_name)}
              {row(t("mother_phone"), guardian.mother_phone)}
              {row(t("mother_occupation"), guardian.mother_occupation)}
              {row(t("guardian_is"), t(`relation_${guardian.guardian_is}`))}
              {row(t("guardian_name"), guardian.guardian_name)}
              {row(t("guardian_relation"), guardian.guardian_relation)}
              {row(t("guardian_phone"), guardian.guardian_phone)}
              {row(t("guardian_email"), guardian.guardian_email)}
              {row(t("guardian_address"), guardian.guardian_address)}
              {row(t("parent_login"), guardian.login?.username ?? null)}
            </dl>
          </CardContent>
        ) : null}
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>{t("siblings")}</CardTitle>
        </CardHeader>
        <CardContent>
          {siblings.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("no_siblings")}</p>
          ) : (
            <ul className="space-y-1">
              {siblings.map((s) => (
                <li key={s.id} className="flex items-center gap-2 text-sm">
                  <Link href={`/admin/students/${s.id}`} className="font-medium hover:underline">
                    {s.full_name}
                  </Link>
                  <span className="text-muted-foreground">
                    {s.admission_no}
                    {s.class_section_label ? ` · ${s.class_section_label}` : ""}
                  </span>
                  {!s.is_active ? <StatusBadge status="disabled" /> : null}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      <EntityFormDialog
        open={dialog === "edit"}
        onOpenChange={(o) => !o && setDialog(null)}
        title={t("edit_guardian")}
        description={siblings.length > 0 ? t("guardian_shared_hint") : undefined}
        form={form}
        pending={update.isPending}
        className="sm:max-w-3xl"
        onSubmit={(values) =>
          update.mutate(guardianToBody(values), {
            onSuccess: () => {
              toast.success(t("saved"));
              setDialog(null);
            },
            onError: (e) =>
              applyServerErrors(e, form.setError, ["guardian_name", "guardian_email"]),
          })
        }
      >
        <GuardianFields control={form.control} />
      </EntityFormDialog>
      <EntityFormDialog
        open={dialog === "link"}
        onOpenChange={(o) => !o && setDialog(null)}
        title={t("link_sibling")}
        description={t("link_sibling_hint")}
        form={linkForm}
        pending={link.isPending}
        onSubmit={(v) =>
          link.mutate(v.guardian_id ?? 0, {
            onSuccess: () => {
              toast.success(t("saved"));
              setDialog(null);
            },
          })
        }
      >
        <AsyncSelectField<LinkValues, "guardian_id", Guardian>
          control={linkForm.control}
          name="guardian_id"
          label={t("sibling_family")}
          required
          endpoint="/guardians"
          toOption={(g) => ({
            value: g.id,
            label: g.display_name,
            description: g.children.map((c) => `${c.full_name} (${c.admission_no})`).join(", "),
          })}
        />
      </EntityFormDialog>
      {dialog === "separate" ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDialog(null)}
          title={t("separate_family")}
          description={t("separate_family_hint")}
          confirmLabel={t("separate_family")}
          pending={separate.isPending}
          onConfirm={() =>
            separate.mutate(undefined, {
              onSuccess: () => {
                toast.success(t("saved"));
                setDialog(null);
              },
            })
          }
        />
      ) : null}
    </div>
  );
}

/* ----------------------------------------- enrollments ---------------------------------------- */

const enrollmentSchema = z.object({
  class_section_id: z.number({ error: "required" }).int().positive("required"),
  roll_no: z.string().trim().max(20, "too_long"),
  status: z.enum(["active", "promoted", "left", "alumni"]),
});
type EnrollmentValues = z.infer<typeof enrollmentSchema>;

export function EnrollmentsTab({ student }: { student: Student }) {
  const t = useTranslations("students");
  const tc = useTranslations("common");
  const query = useStudentPart(student.id, "enrollments", studentsApi.enrollments);
  const canEdit = usePermission("student", "edit");
  const canDelete = usePermission("student", "delete");
  const [editing, setEditing] = useState<EnrollmentInfo | null | undefined>(undefined);
  const [deleting, setDeleting] = useState<EnrollmentInfo | null>(null);
  const save = useStudentMutation((v: { id?: number; body: EnrollmentValues }) =>
    v.id
      ? studentsApi.updateEnrollment(v.id, { ...v.body, roll_no: v.body.roll_no || null })
      : studentsApi.createEnrollment({
          student_id: student.id,
          class_section_id: v.body.class_section_id,
          roll_no: v.body.roll_no || null,
        }),
  );
  const remove = useStudentMutation(studentsApi.deleteEnrollment);
  const form = useForm<EnrollmentValues>({ resolver: zodResolver(enrollmentSchema) });
  useEffect(() => {
    if (editing === undefined) return;
    form.reset(
      editing
        ? {
            class_section_id: editing.class_section_id,
            roll_no: editing.roll_no ?? "",
            status: editing.status,
          }
        : { class_section_id: undefined, roll_no: "", status: "active" },
    );
  }, [editing, form]);

  if (query.isPending) return <Skeleton className="h-40 w-full" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("enrollment_history")}</CardTitle>
        <CardAction>
          {canEdit && !student.enrollment ? (
            <Button size="sm" onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("enroll_this_year")}
            </Button>
          ) : null}
        </CardAction>
      </CardHeader>
      <CardContent>
        {query.data.length === 0 ? (
          <EmptyState title={t("no_enrollments")} />
        ) : (
          <Table aria-label={t("enrollment_history")}>
            <TableHeader>
              <TableRow>
                <TableHead>{t("academic_year")}</TableHead>
                <TableHead>{t("class_section")}</TableHead>
                <TableHead>{t("roll_no")}</TableHead>
                <TableHead>{t("status")}</TableHead>
                <TableHead>{t("enrolled_on")}</TableHead>
                <TableHead className="w-24">
                  <span className="sr-only">{t("actions")}</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {query.data.map((e) => (
                <TableRow key={e.id}>
                  <TableCell>{e.academic_year_name}</TableCell>
                  <TableCell>{e.class_section_label}</TableCell>
                  <TableCell>{e.roll_no ?? "—"}</TableCell>
                  <TableCell>
                    <Badge variant="secondary">{t(`enrollment_${e.status}`)}</Badge>
                  </TableCell>
                  <TableCell>{e.enrolled_on ? <DateText value={e.enrolled_on} /> : "—"}</TableCell>
                  <TableCell className="text-end">
                    {canEdit ? (
                      <Button
                        size="icon-sm"
                        variant="ghost"
                        aria-label={tc("edit")}
                        onClick={() => setEditing(e)}
                      >
                        <Pencil aria-hidden />
                      </Button>
                    ) : null}
                    {canDelete ? (
                      <Button
                        size="icon-sm"
                        variant="ghost"
                        aria-label={tc("delete")}
                        onClick={() => setDeleting(e)}
                      >
                        <Trash2 aria-hidden />
                      </Button>
                    ) : null}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
      <EntityFormDialog
        open={editing !== undefined}
        onOpenChange={(o) => !o && setEditing(undefined)}
        title={editing ? t("edit_enrollment") : t("enroll_this_year")}
        form={form}
        pending={save.isPending}
        onSubmit={(body) =>
          save.mutate(
            { id: editing?.id, body },
            {
              onSuccess: () => {
                toast.success(t("saved"));
                setEditing(undefined);
              },
              onError: (err) =>
                applyServerErrors(err, form.setError, ["class_section_id", "roll_no"]),
            },
          )
        }
      >
        <ClassSectionField
          control={form.control}
          name="class_section_id"
          label={t("class_section")}
          required
          initialOption={
            editing ? { value: editing.class_section_id, label: editing.class_section_label } : null
          }
        />
        <TextField control={form.control} name="roll_no" label={t("roll_no")} />
        {editing ? (
          <SelectField
            control={form.control}
            name="status"
            label={t("status")}
            options={(["active", "promoted", "left", "alumni"] as const).map((s) => ({
              value: s,
              label: t(`enrollment_${s}`),
            }))}
          />
        ) : null}
      </EntityFormDialog>
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDeleting(null)}
          title={t("delete_enrollment_title", { label: deleting.class_section_label })}
          description={t("delete_enrollment_hint")}
          confirmLabel={tc("delete")}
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
    </Card>
  );
}

/* ------------------------------------------ documents ----------------------------------------- */

export function DocumentsTab({ student }: { student: Student }) {
  const t = useTranslations("students");
  const tc = useTranslations("common");
  const query = useStudentPart(student.id, "documents", studentsApi.documents);
  const canEdit = usePermission("student", "edit");
  const [title, setTitle] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const upload = useStudentMutation((file: File) =>
    studentsApi.addDocument(student.id, file, title.trim()),
  );
  const remove = useStudentMutation((docId: number) =>
    studentsApi.deleteDocument(student.id, docId),
  );

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("tab_documents")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {canEdit ? (
          <div className="flex flex-wrap items-end gap-2">
            <div className="grid gap-1">
              <Label htmlFor="doc-title">{t("document_title")}</Label>
              <Input
                id="doc-title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                maxLength={200}
              />
            </div>
            <input
              ref={input}
              type="file"
              className="sr-only"
              tabIndex={-1}
              onChange={(e) => {
                const file = e.target.files?.[0];
                e.target.value = "";
                if (file)
                  upload.mutate(file, {
                    onSuccess: () => {
                      toast.success(t("document_uploaded"));
                      setTitle("");
                    },
                  });
              }}
            />
            <Button
              onClick={() => input.current?.click()}
              disabled={!title.trim() || upload.isPending}
            >
              <Upload data-icon="inline-start" aria-hidden />
              {t("upload_document")}
            </Button>
          </div>
        ) : null}
        {query.isPending ? (
          <Skeleton className="h-20 w-full" />
        ) : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data.length === 0 ? (
          <EmptyState title={t("no_documents")} />
        ) : (
          <ul className="divide-y rounded-md border">
            {query.data.map((d) => (
              <li key={d.id} className="flex items-center gap-3 p-3 text-sm">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{d.title}</p>
                  <p className="truncate text-muted-foreground">
                    {d.original_name} · <DateText value={d.created_at} />
                  </p>
                </div>
                <Button size="icon-sm" variant="ghost" asChild>
                  <a href={d.url} target="_blank" rel="noreferrer" aria-label={t("download")}>
                    <Download aria-hidden />
                  </a>
                </Button>
                {canEdit ? (
                  <Button
                    size="icon-sm"
                    variant="ghost"
                    aria-label={tc("delete")}
                    onClick={() =>
                      remove.mutate(d.id, { onSuccess: () => toast.success(t("deleted")) })
                    }
                  >
                    <Trash2 aria-hidden />
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

/* ------------------------------------------ timeline ------------------------------------------ */

export function TimelineTab({ student }: { student: Student }) {
  const t = useTranslations("students");
  const tc = useTranslations("common");
  const query = useStudentPart(student.id, "timeline", studentsApi.timeline);
  const canEdit = usePermission("student_timeline", "edit");
  const canDelete = usePermission("student_timeline", "delete");
  const [editing, setEditing] = useState<TimelineItem | null | undefined>(undefined);
  const [file, setFile] = useState<File | null>(null);
  const save = useStudentMutation((v: { id?: number; body: TimelineFormValues }) => {
    if (v.id)
      return studentsApi.updateTimeline(student.id, v.id, {
        ...v.body,
        description: v.body.description || null,
      });
    const fd = new FormData();
    fd.append("title", v.body.title);
    fd.append("entry_date", v.body.entry_date);
    if (v.body.description) fd.append("description", v.body.description);
    fd.append("is_visible_to_student", String(v.body.is_visible_to_student));
    if (file) fd.append("file", file);
    return studentsApi.addTimeline(student.id, fd);
  });
  const remove = useStudentMutation((id: number) => studentsApi.deleteTimeline(student.id, id));
  const form = useForm<TimelineFormValues>({ resolver: zodResolver(timelineFormSchema) });
  useEffect(() => {
    if (editing === undefined) return;
    setFile(null);
    form.reset(
      editing
        ? {
            title: editing.title,
            entry_date: editing.entry_date,
            description: editing.description ?? "",
            is_visible_to_student: editing.is_visible_to_student,
          }
        : {
            title: "",
            entry_date: new Date().toISOString().slice(0, 10),
            description: "",
            is_visible_to_student: false,
          },
    );
  }, [editing, form]);

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("tab_timeline")}</CardTitle>
        <CardAction>
          <Can perm="student_timeline:add">
            <Button size="sm" onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("add_timeline")}
            </Button>
          </Can>
        </CardAction>
      </CardHeader>
      <CardContent>
        {query.isPending ? (
          <Skeleton className="h-20 w-full" />
        ) : query.isError ? (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : query.data.length === 0 ? (
          <EmptyState title={t("no_timeline")} />
        ) : (
          <ol className="relative space-y-4 border-s ps-4">
            {query.data.map((e) => (
              <li key={e.id} className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium">{e.title}</span>
                  <span className="text-xs text-muted-foreground">
                    <DateText value={e.entry_date} />
                  </span>
                  {e.is_visible_to_student ? (
                    <Badge variant="outline">{t("visible_to_student")}</Badge>
                  ) : null}
                  <span className="ms-auto flex gap-1">
                    {canEdit ? (
                      <Button
                        size="icon-sm"
                        variant="ghost"
                        aria-label={tc("edit")}
                        onClick={() => setEditing(e)}
                      >
                        <Pencil aria-hidden />
                      </Button>
                    ) : null}
                    {canDelete ? (
                      <Button
                        size="icon-sm"
                        variant="ghost"
                        aria-label={tc("delete")}
                        onClick={() =>
                          remove.mutate(e.id, { onSuccess: () => toast.success(t("deleted")) })
                        }
                      >
                        <Trash2 aria-hidden />
                      </Button>
                    ) : null}
                  </span>
                </div>
                {e.description ? (
                  <p className="text-sm whitespace-pre-line">{e.description}</p>
                ) : null}
                {e.file_url ? (
                  <a
                    href={e.file_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-sm underline"
                  >
                    {e.file_name}
                  </a>
                ) : null}
              </li>
            ))}
          </ol>
        )}
      </CardContent>
      <EntityFormDialog
        open={editing !== undefined}
        onOpenChange={(o) => !o && setEditing(undefined)}
        title={editing ? t("edit_timeline") : t("add_timeline")}
        form={form}
        pending={save.isPending}
        onSubmit={(body) =>
          save.mutate(
            { id: editing?.id, body },
            {
              onSuccess: () => {
                toast.success(t("saved"));
                setEditing(undefined);
              },
            },
          )
        }
      >
        <TextField control={form.control} name="title" label={t("title")} required />
        <DateField control={form.control} name="entry_date" label={t("date")} required />
        <TextareaField control={form.control} name="description" label={t("description")} />
        <CheckboxField
          control={form.control}
          name="is_visible_to_student"
          label={t("visible_to_student")}
        />
        {!editing ? (
          <div className="grid gap-1">
            <Label htmlFor="timeline-file">{t("attachment")}</Label>
            <Input
              id="timeline-file"
              type="file"
              onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            />
          </div>
        ) : null}
      </EntityFormDialog>
    </Card>
  );
}

/* ------------------------------------------- logins ------------------------------------------- */

export function LoginsTab({ student }: { student: Student }) {
  const t = useTranslations("students");
  const [credentials, setCredentials] = useState<Credential[] | null>(null);
  const [sendEmail, setSendEmail] = useState(false);
  const create = useStudentMutation((kinds: { student: boolean; parent: boolean }) =>
    studentsApi.createLogins(student.id, { ...kinds, send_email: sendEmail }),
  );
  const reset = useStudentMutation((target: "student" | "parent") =>
    studentsApi.resetPassword(student.id, { target, send_email: sendEmail }),
  );
  const parentLogin = student.guardian?.login ?? null;
  const rows: { kind: "student" | "parent"; login: typeof parentLogin }[] = [
    { kind: "student", login: student.login },
    { kind: "parent", login: parentLogin },
  ];
  return (
    <Card>
      <CardHeader>
        <CardTitle>{t("tab_logins")}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {rows.map(({ kind, login }) => (
          <div key={kind} className="flex flex-wrap items-center gap-3 rounded-md border p-3">
            <KeyRound className="size-4 text-muted-foreground" aria-hidden />
            <div className="min-w-0 flex-1 text-sm">
              <p className="font-medium">
                {kind === "student" ? t("student_login") : t("parent_login")}
              </p>
              {login ? (
                <p className="text-muted-foreground">
                  <span dir="ltr">{login.username}</span> ·{" "}
                  {login.is_active ? t("login_active") : t("login_inactive")}
                  {login.last_login_at ? (
                    <>
                      {" · "}
                      {t("last_login")} <DateText value={login.last_login_at} withTime />
                    </>
                  ) : null}
                </p>
              ) : (
                <p className="text-muted-foreground">{t("no_login")}</p>
              )}
            </div>
            <Can perm="student:edit">
              {login ? (
                <Button
                  size="sm"
                  variant="outline"
                  disabled={reset.isPending}
                  onClick={() => reset.mutate(kind, { onSuccess: (c) => setCredentials([c]) })}
                >
                  {t("reset_password")}
                </Button>
              ) : (
                <Button
                  size="sm"
                  disabled={create.isPending || (kind === "parent" && !student.guardian)}
                  onClick={() =>
                    create.mutate(
                      { student: kind === "student", parent: kind === "parent" },
                      { onSuccess: (r) => setCredentials(r.credentials) },
                    )
                  }
                >
                  {t("create_login")}
                </Button>
              )}
            </Can>
          </div>
        ))}
        <Can perm="student:edit">
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={sendEmail}
              onChange={(e) => setSendEmail(e.target.checked)}
            />
            {t("send_credentials")}
          </label>
        </Can>
      </CardContent>
      <CredentialsDialog credentials={credentials} onClose={() => setCredentials(null)} />
    </Card>
  );
}
