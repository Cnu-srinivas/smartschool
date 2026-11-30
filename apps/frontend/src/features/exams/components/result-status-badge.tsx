"use client";

import { useTranslations } from "next-intl";

import { StatusBadge } from "@/components/status-badge";

import type { ResultStatus } from "../schemas";

export function ResultStatusBadge({ status }: { status: ResultStatus }) {
  const t = useTranslations("exams");
  return (
    <StatusBadge
      status={status}
      label={t(`result_${status}`)}
      tone={status === "pass" ? "success" : status === "fail" ? "danger" : "neutral"}
    />
  );
}
