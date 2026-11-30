"use client";

import {
  AlertTriangle,
  CheckCircle2,
  CloudOff,
  Loader2,
  Paperclip,
  Send,
  Timer,
  X,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Textarea } from "@/components/ui/textarea";
import { isApiError } from "@/lib/api-client";
import { useMe } from "@/lib/auth/auth-provider";
import { cn } from "@/lib/utils";

import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";

import { onlineExamsApi, useAttemptMutations, useAttemptPaper } from "../api";
import type { AttemptPaper, OnlineExamFile, PaperQuestion } from "../schemas";
import {
  clientDeadline,
  draftFrom,
  formatCountdown,
  isAnswered,
  sameDraft,
  toAnswerSave,
  toggleOption,
  wordCount,
  type AnswerDraft,
} from "../utils";
import { PORTAL_FEATURE, PORTAL_MODULE } from "./portal-online-exams";
import { AttachmentLink, SanitizedHtml } from "./shared";

const AUTOSAVE_DELAY_MS = 800;
const ATTACHMENT_ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp,.doc,.docx,.txt";
type SaveState = "idle" | "pending" | "saving" | "saved" | "error";

export function TakeExamPage({ examId, attemptId }: { examId: number; attemptId: number }) {
  const t = useTranslations("onlineExams.take");
  const me = useMe();
  return (
    <PortalSection title={t("title")} feature={PORTAL_FEATURE} module={PORTAL_MODULE}>
      {(studentId) =>
        me.user_type === "student" ? (
          <PaperLoader studentId={studentId} examId={examId} attemptId={attemptId} />
        ) : (
          <EmptyState title={t("students_only")} />
        )
      }
    </PortalSection>
  );
}

function PaperLoader(props: { studentId: number; examId: number; attemptId: number }) {
  const query = useAttemptPaper(props.studentId, props.examId, props.attemptId);
  const [receivedAt] = useState(() => Date.now());
  if (query.isPending) return <SectionSkeleton rows={6} />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.status !== "in_progress") return <Submitted examId={props.examId} />;
  return <ExamPaper {...props} paper={query.data} receivedAt={receivedAt} />;
}

function Submitted({ examId, auto = false }: { examId: number; auto?: boolean }) {
  const t = useTranslations("onlineExams.take");
  return (
    <EmptyState
      icon={CheckCircle2}
      title={auto ? t("auto_submitted_title") : t("submitted_title")}
      description={t("submitted_hint")}
      action={
        <Button asChild variant="outline">
          <Link href={`/portal/online-exams/${examId}`}>{t("back_to_exam")}</Link>
        </Button>
      }
    />
  );
}

function ExamPaper({
  studentId,
  examId,
  attemptId,
  paper,
  receivedAt,
}: {
  studentId: number;
  examId: number;
  attemptId: number;
  paper: AttemptPaper;
  receivedAt: number;
}) {
  const t = useTranslations("onlineExams.take");
  const tErrors = useTranslations("errors");
  const router = useRouter();
  const { submit } = useAttemptMutations(studentId, examId);
  const deadline = useMemo(
    () => clientDeadline(paper.remaining_seconds, receivedAt),
    [paper.remaining_seconds, receivedAt],
  );
  const [now, setNow] = useState(() => Date.now());
  const [drafts, setDrafts] = useState<Record<number, AnswerDraft>>(() =>
    Object.fromEntries(paper.questions.map((q) => [q.item_id, draftFrom(q)])),
  );
  const saved = useRef<Record<number, AnswerDraft>>(
    Object.fromEntries(paper.questions.map((q) => [q.item_id, draftFrom(q)])),
  );
  const [states, setStates] = useState<Record<number, SaveState>>({});
  const [errors, setErrors] = useState<Record<number, string>>({});
  const timers = useRef<Record<number, ReturnType<typeof setTimeout>>>({});
  const inflight = useRef<Set<Promise<unknown>>>(new Set());
  const [confirming, setConfirming] = useState(false);
  const [closed, setClosed] = useState<"submitted" | "auto" | null>(null);
  const submittingRef = useRef(false);
  const draftsRef = useRef(drafts);
  useEffect(() => {
    draftsRef.current = drafts;
  }, [drafts]);

  const byId = useMemo(
    () => Object.fromEntries(paper.questions.map((q) => [q.item_id, q])),
    [paper.questions],
  );

  const closeAttempt = useCallback((kind: "submitted" | "auto") => {
    setClosed(kind);
    Object.values(timers.current).forEach(clearTimeout);
  }, []);

  const save = useCallback(
    (itemId: number) => {
      const question = byId[itemId];
      const draft = draftsRef.current[itemId];
      if (!question || !draft) return Promise.resolve();
      const last = saved.current[itemId];
      if (last && sameDraft(last, draft)) {
        setStates((s) => ({ ...s, [itemId]: "saved" }));
        return Promise.resolve();
      }
      setStates((s) => ({ ...s, [itemId]: "saving" }));
      const request = onlineExamsApi
        .saveAnswer(
          studentId,
          examId,
          attemptId,
          itemId,
          toAnswerSave(question.question_type, draft),
        )
        .then(() => {
          saved.current[itemId] = draft;
          setStates((s) => ({
            ...s,
            [itemId]: sameDraft(draftsRef.current[itemId] ?? draft, draft) ? "saved" : "pending",
          }));
          setErrors((e) => {
            const { [itemId]: _drop, ...rest } = e;
            return rest;
          });
        })
        .catch((error: unknown) => {
          setStates((s) => ({ ...s, [itemId]: "error" }));
          if (isApiError(error) && error.status === 409) {
            closeAttempt(error.code === "attempt_expired" ? "auto" : "submitted");
            return;
          }
          setErrors((e) => ({
            ...e,
            [itemId]: isApiError(error) ? error.message : tErrors("network"),
          }));
        });
      inflight.current.add(request);
      void request.finally(() => inflight.current.delete(request));
      return request;
    },
    [attemptId, byId, closeAttempt, examId, studentId, tErrors],
  );

  const update = (itemId: number, next: AnswerDraft) => {
    setDrafts((d) => ({ ...d, [itemId]: next }));
    setStates((s) => ({ ...s, [itemId]: "pending" }));
    clearTimeout(timers.current[itemId]);
    timers.current[itemId] = setTimeout(() => void save(itemId), AUTOSAVE_DELAY_MS);
  };

  const flush = useCallback(async () => {
    const pending = Object.keys(timers.current).map(Number);
    pending.forEach((id) => clearTimeout(timers.current[id]));
    timers.current = {};
    await Promise.allSettled([...pending.map((id) => save(id)), ...inflight.current]);
  }, [save]);

  const doSubmit = useCallback(
    async (auto: boolean) => {
      if (submittingRef.current) return;
      submittingRef.current = true;
      await flush();
      submit.mutate(attemptId, {
        onSuccess: (result) => {
          closeAttempt(result.auto_submitted || auto ? "auto" : "submitted");
          toast.success(t("submitted_toast"));
        },
        onError: (error) => {
          submittingRef.current = false;
          toast.error(isApiError(error) ? error.message : tErrors("generic"));
        },
      });
    },
    [attemptId, closeAttempt, flush, submit, t, tErrors],
  );

  // Countdown; at zero the attempt is submitted automatically (the server enforces it too).
  useEffect(() => {
    if (closed) return;
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, [closed]);
  const remaining = Math.max(0, Math.round((deadline - now) / 1000));
  useEffect(() => {
    if (!closed && remaining === 0) void doSubmit(true);
  }, [closed, remaining, doSubmit]);

  // Warn before leaving with unsaved answers.
  useEffect(() => {
    const handler = (event: BeforeUnloadEvent) => {
      if (Object.values(states).some((s) => s === "pending" || s === "saving")) {
        event.preventDefault();
      }
    };
    window.addEventListener("beforeunload", handler);
    return () => window.removeEventListener("beforeunload", handler);
  }, [states]);

  useEffect(() => () => Object.values(timers.current).forEach(clearTimeout), []);

  if (closed) return <Submitted examId={examId} auto={closed === "auto"} />;

  const answered = paper.questions.filter((q) =>
    isAnswered(q.question_type, drafts[q.item_id] ?? draftFrom(q)),
  ).length;
  const unsaved = Object.values(states).some((s) => s === "pending" || s === "saving");
  const failed = Object.values(states).some((s) => s === "error");
  const lowTime = remaining <= 60;

  return (
    <div className="space-y-4">
      <div className="sticky top-0 z-10 flex flex-wrap items-center justify-between gap-3 rounded-lg border bg-background/95 p-3 shadow-sm backdrop-blur">
        <div className="min-w-0">
          <p className="truncate font-medium">{paper.exam_title}</p>
          <p className="text-xs text-muted-foreground">
            {t("answered_of", { answered, total: paper.questions.length })}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span className="text-xs text-muted-foreground" aria-live="polite">
            {failed ? (
              <span className="inline-flex items-center gap-1 text-destructive">
                <CloudOff className="size-3.5" aria-hidden />
                {t("save_failed")}
              </span>
            ) : unsaved ? (
              <span className="inline-flex items-center gap-1">
                <Loader2 className="size-3.5 animate-spin" aria-hidden />
                {t("saving")}
              </span>
            ) : (
              t("all_saved")
            )}
          </span>
          <span
            className={cn(
              "inline-flex items-center gap-1 rounded-md px-2 py-1 font-mono text-sm tabular-nums",
              lowTime ? "bg-destructive/10 text-destructive" : "bg-muted",
            )}
            role="timer"
            aria-label={t("time_left")}
          >
            <Timer className="size-4" aria-hidden />
            {formatCountdown(remaining)}
          </span>
          <Button onClick={() => setConfirming(true)} disabled={submit.isPending}>
            {submit.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Send aria-hidden />
            )}
            {t("submit")}
          </Button>
        </div>
      </div>
      {paper.negative_marking ? (
        <p className="flex items-center gap-2 rounded-md bg-amber-500/10 p-2 text-sm">
          <AlertTriangle className="size-4 shrink-0" aria-hidden />
          {t("negative_marking_notice")}
        </p>
      ) : null}
      <nav aria-label={t("navigator")} className="flex flex-wrap gap-1.5">
        {paper.questions.map((q) => {
          const done = isAnswered(q.question_type, drafts[q.item_id] ?? draftFrom(q));
          return (
            <a
              key={q.item_id}
              href={`#q-${q.item_id}`}
              className={cn(
                "flex size-8 items-center justify-center rounded-md border text-sm tabular-nums",
                done && "border-primary bg-primary text-primary-foreground",
                states[q.item_id] === "error" && "border-destructive",
              )}
              aria-label={t(done ? "go_to_answered" : "go_to_unanswered", { n: q.position })}
            >
              {q.position}
            </a>
          );
        })}
      </nav>
      <ol className="space-y-4">
        {paper.questions.map((question) => (
          <li key={question.item_id} id={`q-${question.item_id}`} className="scroll-mt-24">
            <QuestionCard
              question={question}
              draft={drafts[question.item_id] ?? draftFrom(question)}
              state={states[question.item_id] ?? "idle"}
              error={errors[question.item_id] ?? null}
              onChange={(next) => update(question.item_id, next)}
              onUpload={(file) =>
                onlineExamsApi.uploadAnswerFile(studentId, examId, attemptId, file)
              }
            />
          </li>
        ))}
      </ol>
      <div className="flex justify-end">
        <Button onClick={() => setConfirming(true)} disabled={submit.isPending}>
          <Send aria-hidden />
          {t("submit")}
        </Button>
      </div>
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={t("submit_title")}
        description={
          answered < paper.questions.length
            ? t("submit_unanswered", { count: paper.questions.length - answered })
            : t("submit_all_answered")
        }
        confirmLabel={t("submit")}
        pending={submit.isPending}
        onConfirm={() => {
          setConfirming(false);
          void doSubmit(false);
        }}
      />
      <p className="text-center text-xs text-muted-foreground">
        <button
          type="button"
          className="underline"
          onClick={() => router.push(`/portal/online-exams/${examId}`)}
        >
          {t("leave_and_resume_later")}
        </button>
      </p>
    </div>
  );
}

function QuestionCard({
  question,
  draft,
  state,
  error,
  onChange,
  onUpload,
}: {
  question: PaperQuestion;
  draft: AnswerDraft;
  state: SaveState;
  error: string | null;
  onChange: (next: AnswerDraft) => void;
  onUpload: (file: File) => Promise<OnlineExamFile>;
}) {
  const t = useTranslations("onlineExams.take");
  const tErrors = useTranslations("errors");
  const groupId = useId();
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const words = wordCount(draft.answer_text);
  const overLimit = question.word_limit !== null && words > question.word_limit;

  return (
    <Card className={cn(state === "error" && "border-destructive")}>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2">
        <CardTitle className="text-base" id={`${groupId}-title`}>
          {t("question_n", { n: question.position })}
        </CardTitle>
        <span className="text-xs text-muted-foreground">
          {t("marks_value", { marks: question.marks })}
          {Number(question.negative_marks) > 0
            ? ` · ${t("negative_value", { marks: question.negative_marks })}`
            : ""}
        </span>
      </CardHeader>
      <CardContent className="space-y-3">
        <SanitizedHtml html={question.question_html} />
        {question.image_url ? (
          // eslint-disable-next-line @next/next/no-img-element -- short-lived signed URL
          <img
            src={question.image_url}
            alt=""
            className="max-h-72 rounded-md border object-contain"
          />
        ) : null}
        {question.question_type === "multiple_choice" ? (
          <div role="group" aria-labelledby={`${groupId}-title`} className="grid gap-2">
            <p className="text-xs text-muted-foreground">{t("choose_all")}</p>
            {question.options.map((option) => (
              <label
                key={option.id}
                className="flex cursor-pointer items-center gap-3 rounded-md border p-3 text-sm hover:bg-muted/50"
              >
                <Checkbox
                  checked={draft.selected_option_ids.includes(option.id)}
                  onCheckedChange={() =>
                    onChange({
                      ...draft,
                      selected_option_ids: toggleOption(
                        "multiple_choice",
                        draft.selected_option_ids,
                        option.id,
                      ),
                    })
                  }
                />
                {/* Option text is plain text (escaped by React). */}
                <span>{option.text}</span>
              </label>
            ))}
          </div>
        ) : question.question_type === "descriptive" ? (
          <div className="grid gap-2">
            <Textarea
              rows={6}
              value={draft.answer_text}
              aria-labelledby={`${groupId}-title`}
              aria-invalid={overLimit}
              placeholder={t("write_answer")}
              onChange={(e) => onChange({ ...draft, answer_text: e.target.value })}
            />
            <p className={cn("text-xs", overLimit ? "text-destructive" : "text-muted-foreground")}>
              {question.word_limit
                ? t("words_of_limit", { words, limit: question.word_limit })
                : t("words", { words })}
            </p>
            <input
              ref={fileRef}
              type="file"
              accept={ATTACHMENT_ACCEPT}
              className="sr-only"
              aria-label={t("attach_file")}
              onChange={(event) => {
                const file = event.target.files?.[0];
                if (!file) return;
                setUploading(true);
                onUpload(file)
                  .then((stored) => onChange({ ...draft, attachment: stored }))
                  .catch((e: unknown) =>
                    toast.error(isApiError(e) ? e.message : tErrors("generic")),
                  )
                  .finally(() => {
                    setUploading(false);
                    if (fileRef.current) fileRef.current.value = "";
                  });
              }}
            />
            <div className="flex flex-wrap items-center gap-2">
              {draft.attachment ? (
                <>
                  <AttachmentLink file={draft.attachment} />
                  <Button
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label={t("remove_file")}
                    onClick={() => onChange({ ...draft, attachment: null })}
                  >
                    <X aria-hidden />
                  </Button>
                </>
              ) : (
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={uploading}
                  onClick={() => fileRef.current?.click()}
                >
                  {uploading ? (
                    <Loader2 className="animate-spin" aria-hidden />
                  ) : (
                    <Paperclip aria-hidden />
                  )}
                  {t("attach_file")}
                </Button>
              )}
            </div>
          </div>
        ) : (
          <RadioGroup
            aria-labelledby={`${groupId}-title`}
            value={
              draft.selected_option_ids[0] !== undefined ? String(draft.selected_option_ids[0]) : ""
            }
            onValueChange={(value) => onChange({ ...draft, selected_option_ids: [Number(value)] })}
            className="grid gap-2"
          >
            {question.options.map((option) => (
              <label
                key={option.id}
                className="flex cursor-pointer items-center gap-3 rounded-md border p-3 text-sm hover:bg-muted/50"
              >
                <RadioGroupItem value={String(option.id)} />
                <span>
                  {question.question_type === "true_false"
                    ? t(option.text === "True" ? "true" : "false")
                    : option.text}
                </span>
              </label>
            ))}
          </RadioGroup>
        )}
        {question.question_type !== "descriptive" && draft.selected_option_ids.length > 0 ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => onChange({ ...draft, selected_option_ids: [] })}
          >
            {t("clear_answer")}
          </Button>
        ) : null}
        {error ? (
          <p className="text-sm text-destructive" role="alert">
            {error}
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
