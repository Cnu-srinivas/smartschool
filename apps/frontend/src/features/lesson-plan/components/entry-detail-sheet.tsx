"use client";

import { Loader2, Send, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { ErrorState } from "@/components/error-state";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { FileList } from "@/features/homework/components/shared";
import { usePermission } from "@/lib/permissions";

import { lessonPlanApi, useComments, useEntry, useLessonPlanMutation } from "../api";
import type { LessonPlanComment, LessonPlanFile } from "../schemas";
import { HtmlBlock, VideoEmbed, shortTime } from "./shared";

/** A comment thread (used by the staff sheet and the portal dialog). */
export function CommentThread({
  comments,
  canAdd,
  canDelete,
  onAdd,
  onDelete,
  adding,
}: {
  comments: readonly LessonPlanComment[];
  canAdd: boolean;
  canDelete: (comment: LessonPlanComment) => boolean;
  onAdd: (message: string, done: () => void) => void;
  onDelete: (comment: LessonPlanComment) => void;
  adding: boolean;
}) {
  const t = useTranslations("lessonPlan");
  const [message, setMessage] = useState("");
  return (
    <section className="space-y-3" aria-label={t("comments")}>
      <h3 className="text-sm font-medium">{t("comments_count", { count: comments.length })}</h3>
      {comments.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("no_comments")}</p>
      ) : (
        <ul className="space-y-2">
          {comments.map((c) => (
            <li key={c.id} className="rounded-md border p-2 text-sm">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium">
                  {c.author_name}{" "}
                  <span className="text-xs font-normal text-muted-foreground">
                    {t(`author.${c.author_kind}`)} · <DateText value={c.created_at} withTime />
                  </span>
                </span>
                {canDelete(c) ? (
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={t("delete_comment")}
                    onClick={() => onDelete(c)}
                  >
                    <Trash2 aria-hidden />
                  </Button>
                ) : null}
              </div>
              <p className="whitespace-pre-line">{c.message}</p>
            </li>
          ))}
        </ul>
      )}
      {canAdd ? (
        <div className="space-y-2">
          <label htmlFor="lesson-plan-comment" className="sr-only">
            {t("add_comment")}
          </label>
          <Textarea
            id="lesson-plan-comment"
            rows={3}
            maxLength={2000}
            value={message}
            placeholder={t("comment_placeholder")}
            onChange={(e) => setMessage(e.target.value)}
          />
          <div className="flex justify-end">
            <Button
              size="sm"
              disabled={adding || message.trim() === ""}
              onClick={() => onAdd(message.trim(), () => setMessage(""))}
            >
              {adding ? <Loader2 className="animate-spin" aria-hidden /> : <Send aria-hidden />}
              {t("add_comment")}
            </Button>
          </div>
        </div>
      ) : null}
    </section>
  );
}

/** The plan's fields (shared by the staff sheet and the portal dialog). */
export function PlanBody({
  plan,
  onDownload,
}: {
  plan: {
    sub_topic: string | null;
    general_objectives: string | null;
    teaching_method: string | null;
    previous_knowledge: string | null;
    comprehensive_questions: string | null;
    presentation: string | null;
    lecture_video_embed_url: string | null;
    topic_name: string;
    attachments: LessonPlanFile[];
  };
  onDownload: (file: LessonPlanFile) => Promise<void>;
}) {
  const t = useTranslations("lessonPlan");
  return (
    <div className="space-y-4">
      {plan.sub_topic ? (
        <p className="text-sm">
          <span className="font-medium">{t("sub_topic")}:</span> {plan.sub_topic}
        </p>
      ) : null}
      <HtmlBlock label={t("general_objectives")} html={plan.general_objectives} />
      <HtmlBlock label={t("teaching_method")} html={plan.teaching_method} />
      <HtmlBlock label={t("previous_knowledge")} html={plan.previous_knowledge} />
      <HtmlBlock label={t("comprehensive_questions")} html={plan.comprehensive_questions} />
      <HtmlBlock label={t("presentation")} html={plan.presentation} />
      <VideoEmbed
        src={plan.lecture_video_embed_url}
        title={t("lecture_video_of", { topic: plan.topic_name })}
      />
      {plan.attachments.length > 0 ? (
        <section className="space-y-1">
          <h3 className="text-sm font-medium">{t("attachments")}</h3>
          <FileList files={plan.attachments} onDownload={onDownload} />
        </section>
      ) : null}
    </div>
  );
}

export function EntryDetailSheet({
  entryId,
  onOpenChange,
}: {
  entryId: number | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("lessonPlan");
  const canView = usePermission("lesson_plan_comment", "view");
  const canAdd = usePermission("lesson_plan_comment", "add");
  const canDelete = usePermission("lesson_plan_comment", "delete");
  const query = useEntry(entryId);
  const comments = useComments(entryId, canView);
  const add = useLessonPlanMutation(({ id, message }: { id: number; message: string }) =>
    lessonPlanApi.addComment(id, message),
  );
  const remove = useLessonPlanMutation((id: number) => lessonPlanApi.deleteComment(id));
  const entry = query.data;

  return (
    <Sheet open={entryId !== null} onOpenChange={onOpenChange}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle>
            {entry ? `${entry.lesson_name} — ${entry.topic_name}` : t("lesson_plan")}
          </SheetTitle>
          {entry ? (
            <SheetDescription>
              {entry.class_section.label} · {entry.subject.name} ·{" "}
              <DateText value={entry.plan_date} /> {shortTime(entry.time_from)}–
              {shortTime(entry.time_to)}
              {entry.staff ? ` · ${entry.staff.name}` : ""}
            </SheetDescription>
          ) : null}
        </SheetHeader>
        <div className="space-y-6 px-4 pb-6">
          {query.isPending ? (
            <Skeleton className="h-48 w-full" />
          ) : query.isError ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : entry ? (
            <>
              <PlanBody
                plan={entry}
                onDownload={(file) => lessonPlanApi.downloadAttachment(entry.id, file)}
              />
              {canView ? (
                comments.isPending ? (
                  <Skeleton className="h-24 w-full" />
                ) : comments.isError ? (
                  <ErrorState error={comments.error} onRetry={() => void comments.refetch()} />
                ) : (
                  <CommentThread
                    comments={comments.data.items}
                    canAdd={canAdd}
                    canDelete={() => canDelete}
                    adding={add.isPending}
                    onAdd={(message, done) =>
                      add.mutate(
                        { id: entry.id, message },
                        {
                          onSuccess: () => {
                            toast.success(t("comment_added"));
                            done();
                          },
                        },
                      )
                    }
                    onDelete={(c) =>
                      remove.mutate(c.id, { onSuccess: () => toast.success(t("comment_deleted")) })
                    }
                  />
                )
              ) : null}
            </>
          ) : null}
        </div>
      </SheetContent>
    </Sheet>
  );
}
