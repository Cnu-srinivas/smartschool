"use client";

import { BedDouble, Building2, Phone, User, Users } from "lucide-react";
import { useTranslations } from "next-intl";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { Money } from "@/components/money";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";

import { usePortalHostel } from "../api";
import type { HostelPortalView } from "../schemas";
import { useKindLabel } from "./shared";

function Detail({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  );
}

function HostelView({ data }: { data: HostelPortalView }) {
  const t = useTranslations("hostel");
  const kindLabel = useKindLabel();
  const a = data.allocation;
  if (!a)
    return (
      <EmptyState
        icon={BedDouble}
        title={t("portal.empty")}
        description={t("portal.empty_hint", { year: data.academic_year_name })}
      />
    );
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="lg:col-span-2">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <BedDouble className="size-4" aria-hidden />
            {t("portal.room", { room: a.room_no })}
          </CardTitle>
          <CardDescription>
            {a.hostel_name} · {kindLabel(a.hostel_kind)}
          </CardDescription>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            <Detail label={t("rooms.room_type")}>{a.room_type_name}</Detail>
            <Detail label={t("rooms.floor")}>{a.floor ?? "—"}</Detail>
            <Detail label={t("students.bed_label")}>{a.bed_label ?? "—"}</Detail>
            <Detail label={t("rooms.beds")}>
              <span className="tabular-nums">{a.beds}</span>
            </Detail>
            <Detail label={t("portal.roommates")}>
              <span className="inline-flex items-center gap-1 tabular-nums">
                <Users className="size-3" aria-hidden />
                {a.roommates}
              </span>
            </Detail>
            <Detail label={t("rooms.cost_per_bed")}>
              <Money value={a.cost_per_bed} />
            </Detail>
            <Detail label={t("students.from")}>
              <DateText value={a.start_date} />
            </Detail>
            {a.end_date ? (
              <Detail label={t("students.to")}>
                <DateText value={a.end_date} />
              </Detail>
            ) : null}
          </dl>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Building2 className="size-4" aria-hidden />
            {a.hostel_name}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 text-sm">
          {a.hostel_address ? <p className="text-muted-foreground">{a.hostel_address}</p> : null}
          {a.warden_name ? (
            <p className="flex items-center gap-1">
              <User className="size-3" aria-hidden />
              {t("portal.warden", { name: a.warden_name })}
            </p>
          ) : null}
          {a.hostel_phone ? (
            <a
              href={`tel:${a.hostel_phone}`}
              className="flex items-center gap-1 text-primary underline-offset-4 hover:underline"
            >
              <Phone className="size-3" aria-hidden />
              <span dir="ltr">{a.hostel_phone}</span>
            </a>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}

function HostelContent({ studentId }: { studentId: number }) {
  const query = usePortalHostel(studentId);
  if (query.isPending) return <SectionSkeleton rows={3} />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return <HostelView data={query.data} />;
}

export function PortalHostelPage() {
  const t = useTranslations("hostel");
  return (
    <PortalSection title={t("portal.title")} feature="hostel_rooms" module="hostel">
      {(studentId) => <HostelContent studentId={studentId} />}
    </PortalSection>
  );
}
