"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { OptionSelect } from "@/features/attendance/components/option-select";

import { useExamClassSections, useExamGroups, useExams } from "../api";
import type { Exam } from "../schemas";

export interface ExamSelection {
  groupId: number | null;
  exam: Exam | null;
  classSectionId: number | null;
}

/** Group -> exam -> class-section pickers used by results, print and report pages. */
export function useExamPicker(opts: { publishedOnly?: boolean } = {}) {
  const t = useTranslations("exams");
  const [groupId, setGroupId] = useState<number | null>(null);
  const [examId, setExamId] = useState<number | null>(null);
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const groups = useExamGroups({ page: 1, size: 100, sort: "name" });
  const exams = useExams(
    {
      exam_group_id: groupId ?? undefined,
      page: 1,
      size: 100,
      is_published: opts.publishedOnly ? true : undefined,
    },
    groupId !== null,
  );
  const sections = useExamClassSections();
  const exam = exams.data?.items.find((e) => e.id === examId) ?? null;

  const pickers = (
    <div className="mb-4 flex flex-wrap items-end gap-2">
      <OptionSelect
        label={t("exam_group")}
        options={groups.data?.items.map((g) => ({ id: g.id, label: g.name }))}
        value={groupId}
        onChange={(v) => {
          setGroupId(v);
          setExamId(null);
        }}
      />
      <OptionSelect
        label={t("exam")}
        options={exams.data?.items.map((e) => ({ id: e.id, label: e.name }))}
        value={examId}
        onChange={setExamId}
        disabled={groupId === null}
      />
      <OptionSelect
        label={t("class_section")}
        options={sections.data}
        value={classSectionId}
        onChange={setClassSectionId}
      />
    </div>
  );
  const selection: ExamSelection = { groupId, exam, classSectionId };
  return { pickers, selection };
}
