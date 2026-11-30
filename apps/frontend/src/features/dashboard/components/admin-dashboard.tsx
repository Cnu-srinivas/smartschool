"use client";

import {
  AlertTriangle,
  Banknote,
  CalendarCheck,
  CalendarOff,
  GraduationCap,
  HandCoins,
  LayoutDashboard,
  Receipt,
  UserCheck,
  Users,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";

import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { StatCard } from "@/components/stat-card";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { NAVIGATION } from "@/config/navigation";
import { NoticeFeed } from "@/features/communications/components/notice-feed";
import { useFeatureFlags, useModuleEnabled } from "@/features/settings/api";
import { useMe } from "@/lib/auth/auth-provider";
import { filterNavigation } from "@/lib/navigation";
import { useCan } from "@/lib/permissions";
import { useFormatters } from "@/lib/use-formatters";
import { cn } from "@/lib/utils";

import { useDashboardWidgets } from "../api";
import type { DashboardWidget, WidgetData } from "../schemas";
import { BarChart } from "./bar-chart";
import { GroupedBarChart } from "./grouped-bar-chart";

const ICONS: Record<string, LucideIcon> = {
  student_count_widget: GraduationCap,
  staff_role_count_widget: Users,
  monthly_fees_collection_widget: Banknote,
  today_attendance_widget: CalendarCheck,
  fees_awaiting_payment_widget: HandCoins,
  monthly_expense_widget: Receipt,
  student_present_today_widget: UserCheck,
  staff_present_today_widget: UserCheck,
  student_approved_leave_widget: CalendarOff,
  staff_approved_leave_widget: CalendarOff,
};

function useFormatValue() {
  const { money } = useFormatters();
  return (value: number | string | undefined, format: WidgetData["format"]) => {
    if (value === undefined || value === null) return "—";
    if (format === "money") return money(value);
    if (format === "percent") return `${value}%`;
    return typeof value === "number" ? value.toLocaleString() : value;
  };
}

function widgetTitle(t: ReturnType<typeof useTranslations<"dashboard">>, w: DashboardWidget) {
  return t.has(`widgets.${w.key}`) ? t(`widgets.${w.key}`) : w.title;
}

function Widget({ widget }: { widget: DashboardWidget }) {
  const t = useTranslations("dashboard");
  const format = useFormatValue();
  const title = widgetTitle(t, widget);
  const data = widget.data ?? {};

  if (widget.error) {
    return (
      <Card className="gap-2">
        <CardHeader>
          <CardDescription>{title}</CardDescription>
        </CardHeader>
        <CardContent className="flex items-center gap-2 text-sm text-destructive">
          <AlertTriangle className="size-4" aria-hidden />
          {t("widget_failed")}
        </CardContent>
      </Card>
    );
  }
  if (widget.kind === "stat") {
    const hint =
      data.hint && t.has(`hints.${data.hint}`)
        ? t(`hints.${data.hint}`, { value: String(data.hint_value ?? "") })
        : undefined;
    return (
      <StatCard
        label={title}
        value={format(data.value, data.format)}
        icon={ICONS[widget.key] ?? LayoutDashboard}
        hint={hint}
      />
    );
  }
  const seriesLabel = (label: string) => (t.has(`series.${label}`) ? t(`series.${label}`) : label);
  const series = (data.series ?? []).map((point) => ({
    ...point,
    label: seriesLabel(point.label),
  }));
  const grouped = data.keys && data.keys.length > 0 ? data.keys : null;
  return (
    <Card
      className={cn(
        widget.size !== "sm" && "md:col-span-2",
        widget.size === "lg" && "xl:col-span-4",
      )}
    >
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
        {data.value !== undefined ? (
          <CardDescription>
            {t("total", { value: format(data.value, data.format) })}
          </CardDescription>
        ) : grouped && data.totals ? (
          <CardDescription>
            {grouped
              .map((key) => `${seriesLabel(key)}: ${format(data.totals?.[key], data.format)}`)
              .join(" · ")}
          </CardDescription>
        ) : null}
      </CardHeader>
      <CardContent>
        {series.length === 0 && !data.items?.length ? (
          <p className="text-sm text-muted-foreground">{t("no_data")}</p>
        ) : data.items ? (
          <ul className="grid gap-1 text-sm">
            {data.items.map((item) => (
              <li key={item.label} className="flex justify-between gap-2">
                {item.href ? (
                  <Link href={item.href} className="truncate hover:underline">
                    {item.label}
                  </Link>
                ) : (
                  <span className="truncate">{item.label}</span>
                )}
                <span className="font-medium tabular-nums">{item.value}</span>
              </li>
            ))}
          </ul>
        ) : grouped ? (
          <GroupedBarChart
            data={series}
            keys={grouped}
            label={title}
            keyLabel={seriesLabel}
            formatValue={(v) => format(v, data.format)}
          />
        ) : (
          <BarChart data={series} label={title} formatValue={(v) => format(v, data.format)} />
        )}
      </CardContent>
    </Card>
  );
}

/** Admin dashboard: permission-filtered widgets from GET /dashboard/widgets. */
export function AdminDashboard() {
  const t = useTranslations("dashboard");
  const tNav = useTranslations("nav");
  const me = useMe();
  const can = useCan();
  const isModuleEnabled = useModuleEnabled();
  const { attendanceMode } = useFeatureFlags();
  const query = useDashboardWidgets();

  const readyLinks = filterNavigation({ can, isModuleEnabled, attendanceMode }, NAVIGATION)
    .flatMap((group) => group.items.filter((item) => item.status === "ready"))
    .slice(0, 8);

  const widgets = query.data?.widgets ?? [];
  const stats = widgets.filter((w) => w.kind === "stat");
  const charts = widgets.filter((w) => w.kind !== "stat");

  return (
    <div className="space-y-6">
      <PageHeader
        title={t("welcome", { name: me.full_name })}
        description={
          me.academic_year ? t("current_year", { year: me.academic_year.name }) : undefined
        }
      />
      {query.isPending ? (
        <section aria-label={t("overview")} className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-28 w-full" />
          ))}
        </section>
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : widgets.length === 0 ? (
        <EmptyState
          icon={LayoutDashboard}
          title={t("no_widgets")}
          description={t("no_widgets_hint")}
        />
      ) : (
        <>
          {stats.length > 0 ? (
            <section
              aria-label={t("overview")}
              className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
            >
              {stats.map((w) => (
                <Widget key={w.key} widget={w} />
              ))}
            </section>
          ) : null}
          {charts.length > 0 ? (
            <section aria-label={t("charts")} className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
              {charts.map((w) => (
                <Widget key={w.key} widget={w} />
              ))}
            </section>
          ) : null}
        </>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>{t("notices")}</CardTitle>
            <CardDescription>{t("notices_description")}</CardDescription>
          </CardHeader>
          <CardContent>
            <NoticeFeed size={5} compact />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>{t("quick_links")}</CardTitle>
          </CardHeader>
          <CardContent>
            {readyLinks.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t("no_quick_links")}</p>
            ) : (
              <ul className="grid gap-1">
                {readyLinks.map((item) => (
                  <li key={item.key}>
                    <Link
                      href={item.href}
                      className="block rounded-md px-2 py-1.5 text-sm hover:bg-muted"
                    >
                      {tNav(`items.${item.key}`)}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
