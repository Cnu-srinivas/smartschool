"use client";

import { CheckCircle2, ChevronLeft, ChevronRight, Circle } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import type { ReactNode } from "react";

import { EmptyState } from "@/components/empty-state";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import type { FeedItem } from "../schemas";
import {
  agendaGroups,
  datesIn,
  dayLabel,
  itemsOnDay,
  monthTitle,
  shortTime,
  type CalendarView,
  weekdayNames,
} from "../utils";

const MAX_IN_CELL = 3;

/** Prev / today / next, the period title and the month / week / agenda switch. */
export function CalendarToolbar({
  view,
  views = ["month", "week", "agenda"],
  anchor,
  range,
  onViewChange,
  onMove,
  onToday,
  actions,
}: {
  view: CalendarView;
  views?: readonly CalendarView[];
  anchor: string;
  range: { start: string; end: string };
  onViewChange: (view: CalendarView) => void;
  onMove: (delta: number) => void;
  onToday: () => void;
  actions?: ReactNode;
}) {
  const t = useTranslations("calendar");
  const locale = useLocale();
  const title =
    view === "month"
      ? monthTitle(anchor, locale)
      : `${dayLabel(range.start, locale, { day: "numeric", month: "short" })} – ${dayLabel(
          range.end,
          locale,
          { day: "numeric", month: "short", year: "numeric" },
        )}`;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <div className="flex items-center gap-1">
        <Button variant="outline" size="icon" aria-label={t("previous")} onClick={() => onMove(-1)}>
          <ChevronLeft className="rtl:rotate-180" aria-hidden />
        </Button>
        <Button variant="outline" onClick={onToday}>
          {t("today")}
        </Button>
        <Button variant="outline" size="icon" aria-label={t("next")} onClick={() => onMove(1)}>
          <ChevronRight className="rtl:rotate-180" aria-hidden />
        </Button>
      </div>
      <h2 className="text-lg font-semibold" aria-live="polite">
        {title}
      </h2>
      <div className="ms-auto flex flex-wrap items-center gap-2">
        <div role="group" aria-label={t("view")} className="inline-flex rounded-md border p-0.5">
          {views.map((v) => (
            <Button
              key={v}
              size="sm"
              variant={v === view ? "secondary" : "ghost"}
              aria-pressed={v === view}
              onClick={() => onViewChange(v)}
            >
              {t(`views.${v}`)}
            </Button>
          ))}
        </div>
        {actions}
      </div>
    </div>
  );
}

function ItemChip({
  item,
  onSelect,
  compact = false,
}: {
  item: FeedItem;
  onSelect: (item: FeedItem) => void;
  compact?: boolean;
}) {
  const t = useTranslations("calendar");
  const time = item.start_time ? shortTime(item.start_time) : null;
  const label = `${t(`kinds.${item.kind}`)}: ${item.title}${time ? ` (${time})` : ""}`;
  return (
    <button
      type="button"
      onClick={(event) => {
        event.stopPropagation();
        onSelect(item);
      }}
      title={label}
      aria-label={label}
      className={cn(
        "flex w-full min-w-0 items-center gap-1 rounded px-1.5 text-start text-xs leading-5 hover:opacity-80",
        item.kind === "holiday" ? "text-white" : "border bg-background",
        item.kind === "todo" && item.is_done && "line-through opacity-60",
        compact ? "py-0" : "py-0.5",
      )}
      style={
        item.kind === "holiday"
          ? { backgroundColor: item.color }
          : { borderInlineStartColor: item.color, borderInlineStartWidth: 3 }
      }
    >
      {item.kind === "todo" ? (
        item.is_done ? (
          <CheckCircle2 className="size-3 shrink-0" aria-hidden />
        ) : (
          <Circle className="size-3 shrink-0" aria-hidden />
        )
      ) : null}
      {time ? (
        <span className="shrink-0 tabular-nums" dir="ltr">
          {time}
        </span>
      ) : null}
      <span className="truncate">{item.title}</span>
    </button>
  );
}

/** Month grid (whole weeks); click a day to add, an item to open it. */
export function MonthView({
  items,
  range,
  anchor,
  weekStart,
  today,
  onSelectItem,
  onSelectDay,
}: {
  items: FeedItem[];
  range: { start: string; end: string };
  anchor: string;
  weekStart: number;
  today: string;
  onSelectItem: (item: FeedItem) => void;
  onSelectDay?: (day: string) => void;
}) {
  const t = useTranslations("calendar");
  const locale = useLocale();
  const days = datesIn(range.start, range.end);
  const month = anchor.slice(0, 7);
  const names = weekdayNames(weekStart, locale);
  const longNames = weekdayNames(weekStart, locale, "long");

  return (
    <div role="table" aria-label={monthTitle(anchor, locale)} className="space-y-1">
      <div role="row" className="grid grid-cols-7 gap-1">
        {names.map((name, i) => (
          <div
            role="columnheader"
            key={name}
            className="py-1 text-center text-xs font-medium text-muted-foreground"
          >
            <abbr title={longNames[i]} className="no-underline">
              {name}
            </abbr>
          </div>
        ))}
      </div>
      {Array.from({ length: days.length / 7 }, (_, week) => (
        <div role="row" key={week} className="grid grid-cols-7 gap-1">
          {days.slice(week * 7, week * 7 + 7).map((day) => {
            const dayItems = itemsOnDay(items, day);
            const extra = dayItems.length - MAX_IN_CELL;
            const offDay = dayItems.some((i) => i.kind === "holiday" && i.counts_as_holiday);
            return (
              <div
                role="cell"
                key={day}
                aria-label={dayLabel(day, locale, {
                  weekday: "long",
                  day: "numeric",
                  month: "long",
                })}
                className={cn(
                  "flex min-h-24 flex-col gap-0.5 rounded-md border p-1",
                  day.slice(0, 7) !== month && "bg-muted/40 text-muted-foreground",
                  offDay && "bg-destructive/5",
                )}
              >
                {onSelectDay ? (
                  <button
                    type="button"
                    onClick={() => onSelectDay(day)}
                    aria-label={t("add_on", { day: dayLabel(day, locale) })}
                    className={cn(
                      "self-end rounded-full px-1.5 text-xs tabular-nums hover:bg-accent",
                      day === today && "bg-primary font-semibold text-primary-foreground",
                    )}
                  >
                    {Number(day.slice(8, 10))}
                  </button>
                ) : (
                  <span
                    className={cn(
                      "self-end rounded-full px-1.5 text-xs tabular-nums",
                      day === today && "bg-primary font-semibold text-primary-foreground",
                    )}
                  >
                    {Number(day.slice(8, 10))}
                  </span>
                )}
                {dayItems.slice(0, MAX_IN_CELL).map((item) => (
                  <ItemChip
                    key={`${item.kind}-${item.id}`}
                    item={item}
                    onSelect={onSelectItem}
                    compact
                  />
                ))}
                {extra > 0 ? (
                  <span className="px-1 text-xs text-muted-foreground">
                    {t("more", { count: extra })}
                  </span>
                ) : null}
              </div>
            );
          })}
        </div>
      ))}
    </div>
  );
}

/** Seven day columns with every item listed (all-day first, then by time). */
export function WeekView({
  items,
  range,
  today,
  onSelectItem,
  onSelectDay,
}: {
  items: FeedItem[];
  range: { start: string; end: string };
  today: string;
  onSelectItem: (item: FeedItem) => void;
  onSelectDay?: (day: string) => void;
}) {
  const t = useTranslations("calendar");
  const locale = useLocale();
  return (
    <div className="grid gap-2 md:grid-cols-7">
      {datesIn(range.start, range.end).map((day) => {
        const dayItems = itemsOnDay(items, day);
        return (
          <section
            key={day}
            aria-label={dayLabel(day, locale, { weekday: "long", day: "numeric", month: "long" })}
            className={cn("min-h-32 rounded-md border p-2", day === today && "border-primary")}
          >
            <header className="mb-2 flex items-center justify-between gap-1">
              <span className={cn("text-sm font-medium", day === today && "text-primary")}>
                {dayLabel(day, locale)}
              </span>
              {onSelectDay ? (
                <Button
                  size="icon-xs"
                  variant="ghost"
                  aria-label={t("add_on", { day: dayLabel(day, locale) })}
                  onClick={() => onSelectDay(day)}
                >
                  +
                </Button>
              ) : null}
            </header>
            <div className="space-y-1">
              {dayItems.length === 0 ? (
                <p className="text-xs text-muted-foreground">{t("nothing")}</p>
              ) : (
                dayItems.map((item) => (
                  <ItemChip key={`${item.kind}-${item.id}`} item={item} onSelect={onSelectItem} />
                ))
              )}
            </div>
          </section>
        );
      })}
    </div>
  );
}

/** Upcoming days that have something on them. */
export function AgendaView({
  items,
  range,
  today,
  onSelectItem,
}: {
  items: FeedItem[];
  range: { start: string; end: string };
  today: string;
  onSelectItem: (item: FeedItem) => void;
}) {
  const t = useTranslations("calendar");
  const locale = useLocale();
  const groups = agendaGroups(items, range.start, range.end);
  if (groups.length === 0) return <EmptyState title={t("agenda_empty")} />;
  return (
    <ol className="divide-y rounded-md border">
      {groups.map((group) => (
        <li key={group.date} className="grid gap-2 p-3 sm:grid-cols-[10rem_1fr]">
          <span className={cn("text-sm font-medium", group.date === today && "text-primary")}>
            {dayLabel(group.date, locale, { weekday: "long", day: "numeric", month: "short" })}
          </span>
          <ul className="space-y-1">
            {group.items.map((item) => (
              <li key={`${item.kind}-${item.id}`} className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <ItemChip item={item} onSelect={onSelectItem} />
                </div>
                <span className="shrink-0 text-xs text-muted-foreground">
                  {item.kind === "holiday"
                    ? item.holiday_type
                    : item.kind === "event" && item.audience
                      ? t(`audiences.${item.audience}`)
                      : t("kinds.todo")}
                </span>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ol>
  );
}

/** Colour legend for the kinds of items shown. */
export function CalendarLegend() {
  const t = useTranslations("calendar");
  return (
    <ul className="flex flex-wrap gap-3 text-xs text-muted-foreground" aria-label={t("legend")}>
      <li className="flex items-center gap-1.5">
        <span className="inline-block size-3 rounded bg-destructive/70" aria-hidden />
        {t("legend_holiday")}
      </li>
      <li className="flex items-center gap-1.5">
        <span
          className="inline-block size-3 rounded border-s-4 border-s-primary bg-background"
          aria-hidden
        />
        {t("legend_event")}
      </li>
      <li className="flex items-center gap-1.5">
        <Circle className="size-3" aria-hidden />
        {t("legend_todo")}
      </li>
    </ul>
  );
}
