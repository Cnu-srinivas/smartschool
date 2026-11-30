"use client";

import { Copy, Eye, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  FilterSelect,
  subjectOptions,
  useClassSectionOptions,
} from "@/features/homework/components/shared";
import { Can } from "@/lib/permissions";

import { lessonPlanApi, useCopyYears, useLessonPlanMutation, useLessonPlanSubjects } from "../api";
import type { LessonCopyRequest, LessonCopyResult } from "../schemas";

const ACTION_TONES = { create: "success", merge: "info", skip: "neutral" } as const;

function Picker({
  label,
  value,
  onChange,
  options,
  disabled,
}: {
  label: string;
  value: number | undefined;
  onChange: (value: number | undefined) => void;
  options: { value: string; label: string }[];
  disabled?: boolean;
}) {
  const t = useTranslations("lessonPlan");
  return (
    <div className="space-y-1">
      <span className="text-sm font-medium">{label}</span>
      <FilterSelect
        className="sm:w-full"
        label={label}
        allLabel={t("choose")}
        value={value ? String(value) : undefined}
        onChange={(v) => onChange(v ? Number(v) : undefined)}
        options={options}
        disabled={disabled}
      />
    </div>
  );
}

function Preview({ result }: { result: LessonCopyResult }) {
  const t = useTranslations("lessonPlan");
  if (result.lessons.length === 0)
    return <EmptyState title={t("copy_nothing")} description={t("copy_nothing_hint")} />;
  return (
    <div className="space-y-3">
      <p className="text-sm">
        {t("copy_summary", {
          lessons: result.lessons_to_create,
          topics: result.topics_to_create,
        })}
      </p>
      <ul className="space-y-2">
        {result.lessons.map((lesson) => (
          <li key={lesson.source_lesson_id} className="rounded-md border p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium">{lesson.name}</span>
              <StatusBadge
                status={lesson.action}
                label={t(`copy_action.${lesson.action}`)}
                tone={ACTION_TONES[lesson.action]}
              />
            </div>
            {lesson.topics.length > 0 ? (
              <ul className="mt-2 flex flex-wrap gap-1">
                {lesson.topics.map((topic) => (
                  <li key={topic.name}>
                    <StatusBadge
                      status={topic.action}
                      label={topic.name}
                      tone={topic.action === "create" ? "success" : "neutral"}
                    />
                  </li>
                ))}
              </ul>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function CopyLessonsPage() {
  const t = useTranslations("lessonPlan");
  const years = useCopyYears();
  const classSections = useClassSectionOptions();
  const [sourceYear, setSourceYear] = useState<number | undefined>();
  const [sourceCs, setSourceCs] = useState<number | undefined>();
  const [sourceSubject, setSourceSubject] = useState<number | undefined>();
  const [targetCs, setTargetCs] = useState<number | undefined>();
  const [targetSubject, setTargetSubject] = useState<number | undefined>();
  const [result, setResult] = useState<LessonCopyResult | null>(null);
  const sourceSubjects = useLessonPlanSubjects(sourceYear ? sourceCs : null, sourceYear);
  const targetSubjects = useLessonPlanSubjects(targetCs ?? null);
  const preview = useLessonPlanMutation(lessonPlanApi.copyPreview);
  const apply = useLessonPlanMutation(lessonPlanApi.copyApply);

  const ready = Boolean(sourceYear && sourceCs && sourceSubject && targetCs && targetSubject);
  const body = (): LessonCopyRequest => ({
    source_academic_year_id: sourceYear ?? 0,
    source_class_section_id: sourceCs ?? 0,
    source_subject_id: sourceSubject ?? 0,
    target_class_section_id: targetCs ?? 0,
    target_subject_id: targetSubject ?? 0,
  });
  const reset = () => setResult(null);

  return (
    <RequirePermission perm="copy_old_lesson:view">
      <PageHeader title={t("copy_old_lessons")} description={t("copy_description")} />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t("copy_from")}</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3">
            <Picker
              label={t("academic_year")}
              value={sourceYear}
              onChange={(v) => {
                setSourceYear(v);
                setSourceSubject(undefined);
                reset();
              }}
              options={(years.data ?? []).map((y) => ({ value: String(y.id), label: y.name }))}
            />
            <Picker
              label={t("class_section")}
              value={sourceCs}
              onChange={(v) => {
                setSourceCs(v);
                setSourceSubject(undefined);
                reset();
              }}
              options={classSections}
            />
            <Picker
              label={t("subject")}
              value={sourceSubject}
              disabled={!sourceYear || !sourceCs}
              onChange={(v) => {
                setSourceSubject(v);
                reset();
              }}
              options={subjectOptions(sourceSubjects.data)}
            />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle className="text-base">{t("copy_to")}</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3">
            <p className="text-sm text-muted-foreground">{t("copy_to_hint")}</p>
            <Picker
              label={t("class_section")}
              value={targetCs}
              onChange={(v) => {
                setTargetCs(v);
                setTargetSubject(undefined);
                reset();
              }}
              options={classSections}
            />
            <Picker
              label={t("subject")}
              value={targetSubject}
              disabled={!targetCs}
              onChange={(v) => {
                setTargetSubject(v);
                reset();
              }}
              options={subjectOptions(targetSubjects.data)}
            />
          </CardContent>
        </Card>
      </div>
      <div className="my-4 flex flex-wrap justify-end gap-2">
        <Button
          variant="outline"
          disabled={!ready || preview.isPending}
          onClick={() => preview.mutate(body(), { onSuccess: setResult })}
        >
          {preview.isPending ? (
            <Loader2 className="animate-spin" aria-hidden />
          ) : (
            <Eye aria-hidden />
          )}
          {t("preview")}
        </Button>
        <Can perm="copy_old_lesson:add">
          <Button
            disabled={!ready || result === null || result.applied || apply.isPending}
            onClick={() =>
              apply.mutate(body(), {
                onSuccess: (applied) => {
                  setResult(applied);
                  toast.success(
                    t("copy_done", {
                      lessons: applied.lessons_to_create,
                      topics: applied.topics_to_create,
                    }),
                  );
                },
              })
            }
          >
            {apply.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Copy aria-hidden />
            )}
            {t("copy_apply")}
          </Button>
        </Can>
      </div>
      {result ? (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              {result.applied ? t("copy_result") : t("copy_preview")}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <Preview result={result} />
          </CardContent>
        </Card>
      ) : null}
    </RequirePermission>
  );
}
