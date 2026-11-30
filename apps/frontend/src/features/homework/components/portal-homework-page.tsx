"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import {
  BookOpenCheck,
  Loader2,
  NotebookPen,
  Paperclip,
  Pencil,
  Plus,
  Trash2,
  X,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import {
  DateField,
  EntityFormDialog,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { usePortalUpload } from "@/features/portal/api";
import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";
import { AttachmentInput, SimplePager } from "@/features/portal/components/shared";
import type { PortalUpload } from "@/features/portal/schemas";
import { fileSize } from "@/features/portal/utils";
import { isApiError } from "@/lib/api-client";

import {
  homeworkApi,
  usePortalDaily,
  usePortalHomework,
  usePortalHomeworkDetail,
  usePortalHomeworkMutation,
  usePortalHomeworkSubjects,
} from "../api";
import {
  portalDailySchema,
  type DailyAssignment,
  type HomeworkFile,
  type HomeworkState,
  type PortalDailyValues,
  type PortalHomework,
} from "../schemas";
import { DailyStatusBadge } from "./daily-assignments-page";
import { FileList, FilterSelect, SafeHtml, StudentStateBadge } from "./shared";

const PAGE_SIZE = 10;
const MAX_FILES = 5;

/* --------------------------------- Submission form --------------------------------- */

function toUpload(file: HomeworkFile): PortalUpload {
  return {
    id: file.file_id,
    original_name: file.original_name,
    content_type: file.content_type,
    size_bytes: file.size_bytes,
  };
}

function SubmissionForm({ studentId, homework }: { studentId: number; homework: PortalHomework }) {
  const t = useTranslations("homework.portal");
  const tErrors = useTranslations("errors");
  const [message, setMessage] = useState(homework.submission?.message ?? "");
  const [files, setFiles] = useState<PortalUpload[]>(
    homework.submission?.files.map(toUpload) ?? [],
  );
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const upload = usePortalUpload();
  const submit = usePortalHomeworkMutation(
    studentId,
    (body: { message: string; file_ids: number[] }) =>
      homeworkApi.portalSubmit(studentId, homework.id, body),
  );

  const onFile = (file: File | undefined) => {
    if (!file) return;
    upload.mutate(file, {
      onSuccess: (stored) => setFiles((current) => [...current, stored]),
      onError: (e) => toast.error(isApiError(e) ? e.message : tErrors("generic")),
      onSettled: () => {
        if (inputRef.current) inputRef.current.value = "";
      },
    });
  };

  const onSubmit = () => {
    if (!message.trim() && files.length === 0) {
      setError(t("message_or_file"));
      return;
    }
    setError(null);
    submit.mutate(
      { message, file_ids: files.map((f) => f.id) },
      {
        onSuccess: () =>
          toast.success(homework.submission ? t("resubmitted") : t("submitted_toast")),
        onError: (e) => {
          if (isApiError(e) && e.fieldErrors.message) setError(e.fieldErrors.message);
        },
      },
    );
  };

  return (
    <section className="space-y-3 rounded-md border p-3" aria-label={t("your_submission")}>
      <h3 className="text-sm font-medium">
        {homework.submission ? t("resubmit_title") : t("submit_title")}
      </h3>
      <label htmlFor={`hw-message-${homework.id}`} className="sr-only">
        {t("message")}
      </label>
      <Textarea
        id={`hw-message-${homework.id}`}
        rows={4}
        maxLength={5000}
        value={message}
        placeholder={t("message_placeholder")}
        aria-invalid={Boolean(error)}
        onChange={(e) => setMessage(e.target.value)}
      />
      {error ? <p className="text-sm text-destructive">{error}</p> : null}
      <input
        ref={inputRef}
        type="file"
        className="sr-only"
        accept=".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx"
        aria-label={t("attach_file")}
        onChange={(e) => onFile(e.target.files?.[0])}
      />
      {files.length > 0 ? (
        <ul className="space-y-1">
          {files.map((file) => (
            <li
              key={file.id}
              className="flex items-center justify-between gap-2 rounded-md border px-3 py-1.5 text-sm"
            >
              <span className="truncate">
                {file.original_name}{" "}
                <span className="text-xs text-muted-foreground">{fileSize(file.size_bytes)}</span>
              </span>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={t("remove_file", { name: file.original_name })}
                onClick={() => setFiles((current) => current.filter((f) => f.id !== file.id))}
              >
                <X aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      ) : null}
      <div className="flex flex-wrap items-center gap-2">
        {files.length < MAX_FILES ? (
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={upload.isPending}
            onClick={() => inputRef.current?.click()}
          >
            {upload.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Paperclip aria-hidden />
            )}
            {t("attach_file")}
          </Button>
        ) : null}
        <span className="text-xs text-muted-foreground">{t("files_hint", { max: MAX_FILES })}</span>
        <Button
          className="ms-auto"
          onClick={onSubmit}
          disabled={submit.isPending || upload.isPending}
        >
          {submit.isPending ? <Loader2 className="animate-spin" aria-hidden /> : null}
          {homework.submission ? t("resubmit") : t("submit")}
        </Button>
      </div>
    </section>
  );
}

/* ---------------------------------- Detail dialog ---------------------------------- */

function HomeworkDialog({
  studentId,
  homeworkId,
  onOpenChange,
}: {
  studentId: number;
  homeworkId: number | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("homework.portal");
  const tHw = useTranslations("homework");
  const query = usePortalHomeworkDetail(studentId, homeworkId);
  const hw = query.data;
  return (
    <Dialog open={homeworkId !== null} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{hw?.title ?? tHw("homework")}</DialogTitle>
          {hw ? (
            <DialogDescription>
              {hw.subject.name}
              {hw.staff_name ? ` · ${hw.staff_name}` : ""} · {t("due")}{" "}
              <DateText value={hw.due_date} />
            </DialogDescription>
          ) : null}
        </DialogHeader>
        {query.isPending ? (
          <Skeleton className="h-40 w-full" />
        ) : query.isError ? (
          <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
        ) : hw ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <StudentStateBadge state={hw.state} />
              {hw.max_marks ? (
                <span className="text-xs text-muted-foreground">
                  {tHw("max_marks")}: {hw.max_marks}
                </span>
              ) : null}
            </div>
            <SafeHtml html={hw.description} />
            <FileList
              files={hw.attachments}
              onDownload={(file) => homeworkApi.portalDownloadAttachment(studentId, hw.id, file)}
            />
            {hw.evaluation ? (
              <section className="space-y-1 rounded-md bg-muted/50 p-3 text-sm">
                <h3 className="font-medium">{t("evaluation")}</h3>
                <p>
                  {tHw(`evaluation.${hw.evaluation.status}`)}
                  {hw.evaluation.marks
                    ? ` · ${t("marks_value", { marks: hw.evaluation.marks, max: hw.max_marks ?? "" })}`
                    : ""}
                  {hw.evaluation.grade ? ` · ${hw.evaluation.grade}` : ""}
                </p>
                {hw.evaluation.remarks ? (
                  <p className="whitespace-pre-line text-muted-foreground">
                    {hw.evaluation.remarks}
                  </p>
                ) : null}
              </section>
            ) : null}
            {hw.submission ? (
              <section className="space-y-2 text-sm">
                <h3 className="font-medium">{t("your_submission")}</h3>
                <p className="text-xs text-muted-foreground">
                  <DateText value={hw.submission.submitted_at} withTime />
                  {hw.submission.is_late ? ` · ${t("late")}` : ""}
                </p>
                {hw.submission.message ? (
                  <p className="whitespace-pre-line">{hw.submission.message}</p>
                ) : null}
                <FileList
                  files={hw.submission.files}
                  onDownload={(file) =>
                    homeworkApi.portalDownloadSubmissionFile(studentId, hw.id, file)
                  }
                />
              </section>
            ) : null}
            {hw.can_submit ? (
              <SubmissionForm
                key={hw.submission?.revision ?? 0}
                studentId={studentId}
                homework={hw}
              />
            ) : !hw.evaluation ? (
              <p className="text-sm text-muted-foreground">
                {hw.is_closed ? t("closed_hint") : t("no_resubmission_hint")}
              </p>
            ) : null}
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

/* ---------------------------------- Homework tab ----------------------------------- */

function HomeworkTab({ studentId }: { studentId: number }) {
  const t = useTranslations("homework.portal");
  const tHw = useTranslations("homework");
  const [state, setState] = useState<HomeworkState | undefined>("open");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const query = usePortalHomework(studentId, { page, size: PAGE_SIZE, state });

  return (
    <div className="space-y-3">
      <FilterSelect
        label={tHw("status")}
        allLabel={t("all_homework")}
        value={state}
        onChange={(v) => {
          setState(v as HomeworkState | undefined);
          setPage(1);
        }}
        options={[
          { value: "open", label: t("open") },
          { value: "closed", label: t("closed") },
        ]}
      />
      {query.isPending ? (
        <SectionSkeleton />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState icon={BookOpenCheck} title={t("empty")} description={t("empty_hint")} />
      ) : (
        <div className="space-y-3">
          {query.data.items.map((hw) => (
            <Card key={hw.id} className="gap-2 py-4">
              <CardContent className="space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <button
                    type="button"
                    className="text-start font-medium hover:underline"
                    onClick={() => setOpen(hw.id)}
                  >
                    {hw.title}
                  </button>
                  <StudentStateBadge state={hw.state} />
                </div>
                <p className="text-sm text-muted-foreground">
                  {hw.subject.name}
                  {hw.staff_name ? ` · ${hw.staff_name}` : ""} · {t("due")}{" "}
                  <DateText value={hw.due_date} />
                </p>
                <div className="flex justify-end">
                  <Button variant="outline" size="sm" onClick={() => setOpen(hw.id)}>
                    {hw.can_submit ? (hw.submission ? t("resubmit") : t("submit")) : t("view")}
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
          <SimplePager
            page={page}
            size={PAGE_SIZE}
            total={query.data.total}
            onPageChange={setPage}
          />
        </div>
      )}
      <HomeworkDialog
        studentId={studentId}
        homeworkId={open}
        onOpenChange={(o) => !o && setOpen(null)}
      />
    </div>
  );
}

/* ------------------------------- Daily assignments tab ------------------------------ */

function DailyDialog({
  studentId,
  row,
  open,
  onOpenChange,
}: {
  studentId: number;
  row: DailyAssignment | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("homework.portal");
  const tHw = useTranslations("homework");
  const subjects = usePortalHomeworkSubjects(studentId, open);
  const [attachment, setAttachment] = useState<PortalUpload | null>(null);
  const form = useForm<PortalDailyValues>({
    resolver: zodResolver(portalDailySchema),
    defaultValues: { subject_id: 0, title: "", description: "", assignment_date: "" },
  });
  const save = usePortalHomeworkMutation(
    studentId,
    (body: {
      subject_id: number;
      title: string;
      description: string | null;
      assignment_date: string | null;
      attachment_file_id: number | null;
    }) =>
      row
        ? homeworkApi.portalUpdateDaily(studentId, row.id, body)
        : homeworkApi.portalCreateDaily(studentId, body),
  );
  useEffect(() => {
    if (!open) return;
    form.reset(
      row
        ? {
            subject_id: row.subject.id,
            title: row.title,
            description: row.description ?? "",
            assignment_date: row.assignment_date,
          }
        : { subject_id: 0, title: "", description: "", assignment_date: "" },
    );
    setAttachment(row?.attachment ? toUpload(row.attachment) : null);
  }, [open, row, form]);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={row ? t("edit_daily") : t("new_daily")}
      description={t("daily_form_description")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(
          {
            subject_id: values.subject_id,
            title: values.title.trim(),
            description: values.description.trim() || null,
            assignment_date: values.assignment_date || null,
            attachment_file_id: attachment?.id ?? null,
          },
          {
            onSuccess: () => {
              toast.success(row ? t("daily_saved") : t("daily_created"));
              onOpenChange(false);
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, [
                "subject_id",
                "title",
                "description",
                "assignment_date",
              ]),
          },
        )
      }
    >
      <SelectField
        control={form.control}
        name="subject_id"
        label={tHw("subject")}
        numeric
        required
        options={(subjects.data ?? []).map((s) => ({ value: String(s.id), label: s.name }))}
      />
      <TextField control={form.control} name="title" label={tHw("title")} required />
      <TextareaField
        control={form.control}
        name="description"
        label={tHw("description")}
        rows={4}
      />
      <DateField
        control={form.control}
        name="assignment_date"
        label={tHw("date")}
        description={t("date_hint")}
      />
      <AttachmentInput
        label={tHw("attachment")}
        value={attachment}
        onChange={setAttachment}
        disabled={save.isPending}
      />
    </EntityFormDialog>
  );
}

function DailyTab({
  studentId,
  createOpen,
  setCreateOpen,
}: {
  studentId: number;
  createOpen: boolean;
  setCreateOpen: (open: boolean) => void;
}) {
  const t = useTranslations("homework.portal");
  const [page, setPage] = useState(1);
  const [editing, setEditing] = useState<DailyAssignment | null>(null);
  const [deleting, setDeleting] = useState<DailyAssignment | null>(null);
  const query = usePortalDaily(studentId, { page, size: PAGE_SIZE });
  const remove = usePortalHomeworkMutation(studentId, (id: number) =>
    homeworkApi.portalDeleteDaily(studentId, id),
  );
  const tErrors = useTranslations("errors");

  return (
    <div className="space-y-3">
      {query.isPending ? (
        <SectionSkeleton />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState
          icon={NotebookPen}
          title={t("daily_empty")}
          description={t("daily_empty_hint")}
          action={
            <Button onClick={() => setCreateOpen(true)}>
              <Plus aria-hidden />
              {t("new_daily")}
            </Button>
          }
        />
      ) : (
        <div className="space-y-3">
          {query.data.items.map((row) => (
            <Card key={row.id} className="gap-2 py-4">
              <CardContent className="space-y-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-medium">{row.title}</p>
                  <DailyStatusBadge status={row.status} />
                </div>
                <p className="text-sm text-muted-foreground">
                  {row.subject.name} · <DateText value={row.assignment_date} />
                </p>
                {row.description ? (
                  <p className="text-sm whitespace-pre-line">{row.description}</p>
                ) : null}
                {row.remark ? (
                  <p className="rounded-md bg-muted/50 p-2 text-sm">
                    <span className="font-medium">{t("teacher_remark")}:</span> {row.remark}
                  </p>
                ) : null}
                <div className="flex flex-wrap justify-end gap-2 pt-1">
                  {row.attachment ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        void homeworkApi
                          .portalDownloadDaily(studentId, row)
                          .catch((e: unknown) =>
                            toast.error(isApiError(e) ? e.message : tErrors("generic")),
                          )
                      }
                    >
                      <Paperclip aria-hidden />
                      {row.attachment.original_name}
                    </Button>
                  ) : null}
                  {row.status === "submitted" ? (
                    <>
                      <Button variant="outline" size="sm" onClick={() => setEditing(row)}>
                        <Pencil aria-hidden />
                        {t("edit")}
                      </Button>
                      <Button variant="outline" size="sm" onClick={() => setDeleting(row)}>
                        <Trash2 aria-hidden />
                        {t("remove")}
                      </Button>
                    </>
                  ) : null}
                </div>
              </CardContent>
            </Card>
          ))}
          <SimplePager
            page={page}
            size={PAGE_SIZE}
            total={query.data.total}
            onPageChange={setPage}
          />
        </div>
      )}
      <DailyDialog
        studentId={studentId}
        row={editing}
        open={createOpen || editing !== null}
        onOpenChange={(o) => {
          if (!o) {
            setCreateOpen(false);
            setEditing(null);
          }
        }}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(o) => !o && setDeleting(null)}
        title={t("remove_title")}
        description={t("remove_description")}
        confirmLabel={t("remove")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("daily_removed"));
              setDeleting(null);
            },
          })
        }
      />
    </div>
  );
}

/* ---------------------------------------- Page ---------------------------------------- */

export function PortalHomeworkPage() {
  const t = useTranslations("homework.portal");
  const tPortal = useTranslations("portal");
  const [tab, setTab] = useState("homework");
  const [createOpen, setCreateOpen] = useState(false);
  return (
    <PortalSection
      title={tPortal("nav.homework")}
      description={t("description")}
      feature="homework"
      module="homework"
      actions={
        tab === "daily" ? (
          <Button onClick={() => setCreateOpen(true)}>
            <Plus aria-hidden />
            {t("new_daily")}
          </Button>
        ) : undefined
      }
    >
      {(studentId) => (
        <Tabs value={tab} onValueChange={setTab}>
          <TabsList>
            <TabsTrigger value="homework">{t("tab_homework")}</TabsTrigger>
            <TabsTrigger value="daily">{t("tab_daily")}</TabsTrigger>
          </TabsList>
          <TabsContent value="homework" className="pt-3">
            <HomeworkTab studentId={studentId} />
          </TabsContent>
          <TabsContent value="daily" className="pt-3">
            <DailyTab studentId={studentId} createOpen={createOpen} setCreateOpen={setCreateOpen} />
          </TabsContent>
        </Tabs>
      )}
    </PortalSection>
  );
}
