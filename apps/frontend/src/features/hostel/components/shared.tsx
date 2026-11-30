"use client";

import { useTranslations } from "next-intl";

import { StatusBadge } from "@/components/status-badge";
import { FilterSelect } from "@/features/transport/components/shared";

import { useHostelOptions } from "../api";
import type { AllocationStatus, HostelKind, HostelLineStatus, HostelSyncResult } from "../schemas";

const ALLOCATION_TONES = { active: "success", vacated: "neutral", transferred: "info" } as const;

export function AllocationStatusBadge({ status }: { status: AllocationStatus }) {
  const t = useTranslations("hostel");
  return (
    <StatusBadge
      status={status}
      label={t(`allocation_status.${status}`)}
      tone={ALLOCATION_TONES[status]}
    />
  );
}

export function LineStatusBadge({ status }: { status: HostelLineStatus }) {
  const t = useTranslations("hostel");
  return (
    <StatusBadge
      status={status === "void" ? "cancelled" : status}
      label={t(`line_status.${status}`)}
    />
  );
}

export function useKindLabel() {
  const t = useTranslations("hostel");
  return (kind: HostelKind) => t(`kinds.${kind}`);
}

export function HostelFilter({
  value,
  onChange,
}: {
  value: number | undefined;
  onChange: (value: number | undefined) => void;
}) {
  const t = useTranslations("hostel");
  const { data } = useHostelOptions();
  return (
    <FilterSelect
      label={t("hostel")}
      allLabel={t("all_hostels")}
      value={value ? String(value) : undefined}
      onChange={(v) => onChange(v ? Number(v) : undefined)}
      options={(data?.items ?? []).map((h) => ({ value: String(h.id), label: h.name }))}
    />
  );
}

export function useHostelSyncSummary() {
  const t = useTranslations("hostel");
  return (result: HostelSyncResult) =>
    t("sync_summary", {
      students: result.students,
      created: result.created,
      updated: result.updated,
      removed: result.removed,
      kept: result.kept_locked,
    });
}
