"use client";

import { useTranslations } from "next-intl";

import { StatusBadge } from "@/components/status-badge";

import type { LeaveStatus } from "../schemas";

export function LeaveStatusBadge({ status }: { status: LeaveStatus }) {
  const t = useTranslations("hr");
  return <StatusBadge status={status} label={t(`leave_${status}`)} />;
}
