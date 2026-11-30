"use client";

import { FileIcon } from "lucide-react";
import { useTranslations } from "next-intl";

import { StatusBadge } from "@/components/status-badge";
import { cn } from "@/lib/utils";

import type {
  OnlineExamFile,
  OnlineExamStatus,
  PortalExamState,
  QuestionType,
  StudentResultStatus,
} from "../schemas";
import { EXAM_STATUS_TONE, PORTAL_STATE_TONE, RESULT_STATUS_TONE } from "../utils";

/**
 * Question / instruction rich text. The backend stores it only after its allowlist
 * sanitiser (no scripts, event handlers or javascript: URLs), so it is rendered as HTML.
 * Everything typed by students (answers, chat) is rendered as plain text instead.
 */
export function SanitizedHtml({ html, className }: { html: string; className?: string }) {
  return (
    <div
      className={cn(
        "text-sm leading-relaxed [&_a]:text-primary [&_a]:underline [&_img]:max-h-80 [&_img]:max-w-full [&_ol]:list-decimal [&_ol]:ps-6 [&_p]:my-1 [&_ul]:list-disc [&_ul]:ps-6",
        className,
      )}
      // Sanitised server-side (communications.sanitizer allowlist) before it is stored.
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

export function ExamStatusBadge({ status }: { status: OnlineExamStatus }) {
  const t = useTranslations("onlineExams");
  return (
    <StatusBadge status={status} label={t(`status.${status}`)} tone={EXAM_STATUS_TONE[status]} />
  );
}

export function ResultStatusBadge({ status }: { status: StudentResultStatus }) {
  const t = useTranslations("onlineExams");
  return (
    <StatusBadge
      status={status}
      label={t(`result_status.${status}`)}
      tone={RESULT_STATUS_TONE[status]}
    />
  );
}

export function PortalStateBadge({ state }: { state: PortalExamState }) {
  const t = useTranslations("onlineExams");
  return (
    <StatusBadge
      status={state}
      label={t(`portal_state.${state}`)}
      tone={PORTAL_STATE_TONE[state]}
    />
  );
}

export function QuestionTypeLabel({ type }: { type: QuestionType }) {
  const t = useTranslations("onlineExams");
  return <>{t(`type.${type}`)}</>;
}

export function AttachmentLink({ file }: { file: OnlineExamFile }) {
  return (
    <a
      href={file.url ?? undefined}
      target="_blank"
      rel="noopener noreferrer"
      className="inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-sm hover:bg-muted"
    >
      <FileIcon className="size-4 shrink-0" aria-hidden />
      <span className="truncate">{file.original_name}</span>
    </a>
  );
}
