"use client";

import { Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { usePublicSettings } from "@/features/settings/api";
import { Can, useCan } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import {
  calendarApi,
  staffTodoApi,
  useCalendarEvent,
  useCalendarFeed,
  useCalendarMutation,
} from "../api";
import { eventBody, type CalendarEvent, type FeedItem } from "../schemas";
import { shiftAnchor, todayIso, viewRange, type CalendarView } from "../utils";
import { AgendaView, CalendarLegend, CalendarToolbar, MonthView, WeekView } from "./calendar-views";
import { EventFormSheet, ItemDetailsDialog } from "./event-dialogs";
import { TodoPanel } from "./todo-panel";

/** Staff calendar: month / week / agenda of visible events, the annual calendar and my to-dos. */
export function CalendarPage() {
  const t = useTranslations("calendar");
  const tCommon = useTranslations("common");
  const can = useCan();
  const { data: settings } = usePublicSettings();
  const weekStart = settings?.week_start_day ?? 0;
  const today = todayIso();
  const [view, setView] = useState<CalendarView>("month");
  const [anchor, setAnchor] = useState(today);
  const range = viewRange(view, anchor, weekStart);
  const feed = useCalendarFeed(range.start, range.end);
  const [selected, setSelected] = useState<FeedItem | null>(null);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [creatingOn, setCreatingOn] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<FeedItem | null>(null);
  const editing = useCalendarEvent(editingId);
  const save = useCalendarMutation(
    ({ id, body }: { id: number | null; body: Record<string, unknown> }) =>
      id ? calendarApi.updateEvent(id, body) : calendarApi.createEvent(body),
  );
  const remove = useCalendarMutation((id: number) => calendarApi.deleteEvent(id));

  const formOpen = creatingOn !== null || (editingId !== null && editing.data !== undefined);
  const editingEvent: CalendarEvent | null = editingId !== null ? (editing.data ?? null) : null;
  const items = feed.data?.items ?? [];
  const canAdd = can("calendar_todo:add");

  const openItem = (item: FeedItem) => setSelected(item);

  return (
    <RequirePermission perm="calendar_todo:view">
      <PageHeader
        title={t("title")}
        description={t("page_description")}
        actions={
          <Can perm="calendar_todo:add">
            <Button onClick={() => setCreatingOn(anchor >= today ? anchor : today)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("events.add")}
            </Button>
          </Can>
        }
      />
      <div className="grid gap-4 xl:grid-cols-[1fr_20rem]">
        <Card>
          <CardContent className="space-y-4">
            <CalendarToolbar
              view={view}
              anchor={anchor}
              range={range}
              onViewChange={setView}
              onMove={(delta) => setAnchor(shiftAnchor(view, anchor, delta))}
              onToday={() => setAnchor(today)}
            />
            {feed.isPending ? (
              <Skeleton className="h-96 w-full" />
            ) : feed.isError ? (
              <ErrorState error={feed.error} onRetry={() => void feed.refetch()} />
            ) : (
              <div className={cn(feed.isFetching && "opacity-60")}>
                {view === "month" ? (
                  <MonthView
                    items={items}
                    range={range}
                    anchor={anchor}
                    weekStart={weekStart}
                    today={today}
                    onSelectItem={openItem}
                    onSelectDay={canAdd ? (day) => setCreatingOn(day) : undefined}
                  />
                ) : view === "week" ? (
                  <WeekView
                    items={items}
                    range={range}
                    today={today}
                    onSelectItem={openItem}
                    onSelectDay={canAdd ? (day) => setCreatingOn(day) : undefined}
                  />
                ) : (
                  <AgendaView items={items} range={range} today={today} onSelectItem={openItem} />
                )}
              </div>
            )}
            <CalendarLegend />
          </CardContent>
        </Card>
        <TodoPanel
          todoApi={staffTodoApi}
          canAdd={canAdd}
          canEdit={can("calendar_todo:edit")}
          canDelete={can("calendar_todo:delete")}
        />
      </div>

      <EventFormSheet
        open={formOpen}
        event={editingEvent}
        defaultDay={creatingOn ?? today}
        pending={save.isPending}
        onOpenChange={(open) => {
          if (!open) {
            setCreatingOn(null);
            setEditingId(null);
          }
        }}
        onSubmit={(values, setError) =>
          save.mutate(
            { id: editingEvent?.id ?? null, body: eventBody(values) },
            {
              onSuccess: () => {
                toast.success(editingEvent ? t("saved") : t("created"));
                setCreatingOn(null);
                setEditingId(null);
              },
              onError: setError,
            },
          )
        }
      />
      <ItemDetailsDialog
        item={selected}
        onOpenChange={(open) => !open && setSelected(null)}
        actions={
          selected?.kind === "holiday" && can("annual_calendar:edit") ? (
            <Button asChild variant="outline">
              <Link href="/admin/academics/annual-calendar">
                <Pencil data-icon="inline-start" aria-hidden />
                {t("open_annual_calendar")}
              </Link>
            </Button>
          ) : selected?.kind === "event" && selected.can_edit ? (
            <>
              {can("calendar_todo:delete") ? (
                <Button
                  variant="destructive"
                  onClick={() => {
                    setDeleting(selected);
                    setSelected(null);
                  }}
                >
                  <Trash2 data-icon="inline-start" aria-hidden />
                  {tCommon("delete")}
                </Button>
              ) : null}
              <Button
                variant="outline"
                onClick={() => {
                  setEditingId(selected.id);
                  setSelected(null);
                }}
              >
                <Pencil data-icon="inline-start" aria-hidden />
                {tCommon("edit")}
              </Button>
            </>
          ) : null
        }
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.title })}
          description={t("delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}
