"use client";

import { useTranslations } from "next-intl";
import { useState } from "react";

import { Card, CardContent } from "@/components/ui/card";
import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";
import { usePublicSettings } from "@/features/settings/api";
import { cn } from "@/lib/utils";

import { portalTodoApi, usePortalCalendarFeed } from "../api";
import type { FeedItem } from "../schemas";
import { shiftAnchor, todayIso, viewRange, type CalendarView } from "../utils";
import { AgendaView, CalendarLegend, CalendarToolbar, MonthView } from "./calendar-views";
import { ItemDetailsDialog } from "./event-dialogs";
import { TodoPanel } from "./todo-panel";

const PORTAL_VIEWS: readonly CalendarView[] = ["month", "agenda"];

function PortalCalendar({ studentId }: { studentId: number }) {
  const { data: settings } = usePublicSettings();
  const weekStart = settings?.week_start_day ?? 0;
  const today = todayIso();
  const [view, setView] = useState<CalendarView>("month");
  const [anchor, setAnchor] = useState(today);
  const [selected, setSelected] = useState<FeedItem | null>(null);
  const range = viewRange(view, anchor, weekStart);
  const feed = usePortalCalendarFeed(studentId, range.start, range.end);
  const items = feed.data?.items ?? [];

  return (
    <div className="grid gap-4 xl:grid-cols-[1fr_20rem]">
      <Card>
        <CardContent className="space-y-4">
          <CalendarToolbar
            view={view}
            views={PORTAL_VIEWS}
            anchor={anchor}
            range={range}
            onViewChange={setView}
            onMove={(delta) => setAnchor(shiftAnchor(view, anchor, delta))}
            onToday={() => setAnchor(today)}
          />
          {feed.isPending ? (
            <SectionSkeleton rows={4} />
          ) : feed.isError ? (
            <PortalErrorState error={feed.error} onRetry={() => void feed.refetch()} />
          ) : (
            <div className={cn(feed.isFetching && "opacity-60")}>
              {view === "month" ? (
                <MonthView
                  items={items}
                  range={range}
                  anchor={anchor}
                  weekStart={weekStart}
                  today={today}
                  onSelectItem={setSelected}
                />
              ) : (
                <AgendaView items={items} range={range} today={today} onSelectItem={setSelected} />
              )}
            </div>
          )}
          <CalendarLegend />
        </CardContent>
      </Card>
      <TodoPanel todoApi={portalTodoApi} canAdd canEdit canDelete />
      <ItemDetailsDialog item={selected} onOpenChange={(open) => !open && setSelected(null)} />
    </div>
  );
}

/** Portal calendar: school events and holidays for the student's class, plus my to-dos. */
export function PortalCalendarPage() {
  const t = useTranslations("portal");
  const tc = useTranslations("calendar");
  return (
    <PortalSection
      title={t("nav.calendar")}
      description={tc("portal_description")}
      feature="calendar_to_do_list"
      module="calendar_to_do_list"
    >
      {(studentId) => <PortalCalendar studentId={studentId} />}
    </PortalSection>
  );
}
