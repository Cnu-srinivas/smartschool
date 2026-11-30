"use client";

import { useTranslations } from "next-intl";

import {
  ClassSectionFilter,
  FilterSelect,
  SafeHtml,
  subjectOptions,
} from "@/features/homework/components/shared";
import { cn } from "@/lib/utils";

import { useLessonPlanSubjects } from "../api";

/** Class-section + subject filter pair (the subject list follows the class-section). */
export function ScopeFilters({
  classSectionId,
  subjectId,
  onChange,
}: {
  classSectionId: number | undefined;
  subjectId: number | undefined;
  onChange: (next: { classSectionId: number | undefined; subjectId: number | undefined }) => void;
}) {
  const t = useTranslations("lessonPlan");
  const subjects = useLessonPlanSubjects(classSectionId ?? null);
  return (
    <>
      <ClassSectionFilter
        label={t("class_section")}
        allLabel={t("all_classes")}
        value={classSectionId}
        onChange={(v) => onChange({ classSectionId: v, subjectId: undefined })}
      />
      <FilterSelect
        label={t("subject")}
        allLabel={t("all_subjects")}
        disabled={!classSectionId}
        value={subjectId ? String(subjectId) : undefined}
        onChange={(v) => onChange({ classSectionId, subjectId: v ? Number(v) : undefined })}
        options={subjectOptions(subjects.data)}
      />
    </>
  );
}

/** Completion bar (percentage is a decimal string such as "66.67"). */
export function PercentBar({
  value,
  label,
  className,
}: {
  value: string;
  label: string;
  className?: string;
}) {
  const pct = Math.min(100, Math.max(0, Number(value)));
  return (
    <div className={cn("flex items-center gap-2", className)}>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        className="h-2 flex-1 overflow-hidden rounded-full bg-muted"
      >
        <div className="h-full rounded-full bg-primary" style={{ width: `${pct}%` }} />
      </div>
      <span className="w-14 text-end text-xs tabular-nums">{value}%</span>
    </div>
  );
}

/** A labelled rich-text block (sanitised server-side); nothing when empty. */
export function HtmlBlock({ label, html }: { label: string; html: string | null }) {
  if (!html) return null;
  return (
    <section className="space-y-1">
      <h3 className="text-sm font-medium">{label}</h3>
      <SafeHtml html={html} />
    </section>
  );
}

/** Embedded YouTube / Vimeo player; the embed URL is derived by the server from an allowlist. */
export function VideoEmbed({ src, title }: { src: string | null; title: string }) {
  if (!src) return null;
  return (
    <div className="aspect-video w-full overflow-hidden rounded-md border bg-muted">
      <iframe
        src={src}
        title={title}
        className="size-full"
        loading="lazy"
        allow="accelerometer; encrypted-media; gyroscope; picture-in-picture; fullscreen"
        referrerPolicy="strict-origin-when-cross-origin"
        sandbox="allow-scripts allow-same-origin allow-presentation allow-popups"
      />
    </div>
  );
}

export function shortTime(value: string): string {
  return value.slice(0, 5);
}
