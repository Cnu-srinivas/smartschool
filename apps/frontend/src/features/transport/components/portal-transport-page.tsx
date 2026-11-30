"use client";

import { Bus, Clock, MapPin, Phone, User } from "lucide-react";
import { useTranslations } from "next-intl";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { Money } from "@/components/money";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";
import { cn } from "@/lib/utils";

import { usePortalTransport } from "../api";
import type { TransportPortalView } from "../schemas";
import { TimeText } from "./shared";

function Detail({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  );
}

function TransportView({ data }: { data: TransportPortalView }) {
  const t = useTranslations("transport");
  const assignment = data.assignment;
  if (!assignment)
    return (
      <EmptyState
        icon={Bus}
        title={t("portal.empty")}
        description={t("portal.empty_hint", { year: data.academic_year_name })}
      />
    );
  return (
    <div className="grid gap-4 lg:grid-cols-3">
      <Card className="lg:col-span-2">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <MapPin className="size-4" aria-hidden />
            {assignment.route_title}
          </CardTitle>
          <CardDescription>
            {t("portal.my_stop", { stop: assignment.pickup_point_name })}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <dl className="grid grid-cols-2 gap-4 sm:grid-cols-4">
            <Detail label={t("pickup_time")}>
              <TimeText value={assignment.pickup_time} />
            </Detail>
            <Detail label={t("drop_time")}>
              <TimeText value={assignment.drop_time} />
            </Detail>
            <Detail label={t("distance_km")}>
              <span className="tabular-nums">{assignment.distance_km ?? "—"}</span>
            </Detail>
            <Detail label={t("monthly_fee")}>
              {assignment.monthly_fee ? <Money value={assignment.monthly_fee} /> : "—"}
            </Detail>
            <Detail label={t("students.from")}>
              <DateText value={assignment.start_date} />
            </Detail>
            {assignment.end_date ? (
              <Detail label={t("students.to")}>
                <DateText value={assignment.end_date} />
              </Detail>
            ) : null}
          </dl>
          {assignment.pickup_point_address ? (
            <p className="text-sm text-muted-foreground">{assignment.pickup_point_address}</p>
          ) : null}
          <div className="space-y-2">
            <h3 className="text-sm font-medium">{t("portal.stops")}</h3>
            <ol className="space-y-2">
              {data.stops.map((stop) => (
                <li
                  key={stop.stop_order}
                  className={cn(
                    "flex items-center justify-between gap-3 rounded-md border p-3 text-sm",
                    stop.is_mine && "border-primary bg-primary/5",
                  )}
                  aria-current={stop.is_mine ? "location" : undefined}
                >
                  <span className="flex items-center gap-2">
                    <span className="flex size-6 items-center justify-center rounded-full bg-muted text-xs tabular-nums">
                      {stop.stop_order}
                    </span>
                    {stop.pickup_point_name}
                    {stop.is_mine ? (
                      <Badge variant="secondary">{t("portal.your_stop")}</Badge>
                    ) : null}
                  </span>
                  <span className="flex items-center gap-1 text-muted-foreground">
                    <Clock className="size-3" aria-hidden />
                    <TimeText value={stop.pickup_time} />
                    <span aria-hidden>/</span>
                    <TimeText value={stop.drop_time} />
                  </span>
                </li>
              ))}
            </ol>
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Bus className="size-4" aria-hidden />
            {t("portal.vehicle")}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {data.vehicles.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("portal.no_vehicle")}</p>
          ) : (
            <ul className="space-y-3">
              {data.vehicles.map((v) => (
                <li key={v.vehicle_no} className="space-y-1 rounded-md border p-3 text-sm">
                  <p className="font-medium">
                    {v.vehicle_no}
                    {v.model ? <span className="text-muted-foreground"> · {v.model}</span> : null}
                  </p>
                  {v.driver_name ? (
                    <p className="flex items-center gap-1">
                      <User className="size-3" aria-hidden />
                      {v.driver_name}
                    </p>
                  ) : null}
                  {v.driver_phone ? (
                    <a
                      href={`tel:${v.driver_phone}`}
                      className="flex items-center gap-1 text-primary underline-offset-4 hover:underline"
                    >
                      <Phone className="size-3" aria-hidden />
                      <span dir="ltr">{v.driver_phone}</span>
                    </a>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function TransportContent({ studentId }: { studentId: number }) {
  const query = usePortalTransport(studentId);
  if (query.isPending) return <SectionSkeleton rows={3} />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return <TransportView data={query.data} />;
}

export function PortalTransportPage() {
  const t = useTranslations("transport");
  return (
    <PortalSection title={t("portal.title")} feature="transport_routes" module="transport">
      {(studentId) => <TransportContent studentId={studentId} />}
    </PortalSection>
  );
}
