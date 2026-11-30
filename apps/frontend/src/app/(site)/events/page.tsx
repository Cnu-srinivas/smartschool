import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { fetchEvents, pageParam, type EventsWhen } from "@/features/cms/public-api";
import {
  Container,
  EmptyNotice,
  EventCard,
  PageHero,
  Pagination,
} from "@/features/cms/site/content";
import { cn } from "@/lib/utils";

export const revalidate = 60;

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("cmsSite");
  return { title: t("events"), alternates: { canonical: "/events" } };
}

export default async function EventsListPage({ searchParams }: Props) {
  const params = await searchParams;
  const when: EventsWhen = params.when === "past" ? "past" : "upcoming";
  const page = pageParam(params.page);
  const [t, data] = await Promise.all([getTranslations("cmsSite"), fetchEvents(when, page)]);
  if (!data) notFound();
  const pages = Math.max(1, Math.ceil(data.total / data.size));
  const base = when === "past" ? "/events?when=past" : "/events";
  const tab = (value: EventsWhen, label: string) => (
    <Link
      href={value === "past" ? "/events?when=past" : "/events"}
      aria-current={when === value ? "page" : undefined}
      className={cn(
        "rounded-full border px-4 py-1.5 text-sm",
        when === value
          ? "border-transparent bg-[var(--site-primary)] text-[var(--site-primary-fg)]"
          : "hover:bg-muted",
      )}
    >
      {label}
    </Link>
  );
  return (
    <>
      <PageHero title={t("events")} description={t("events_intro")}>
        <nav aria-label={t("event_filter")} className="mt-6 flex gap-2">
          {tab("upcoming", t("upcoming"))}
          {tab("past", t("past"))}
        </nav>
      </PageHero>
      <Container className="py-10">
        {data.items.length === 0 ? (
          <EmptyNotice>
            {when === "past" ? t("no_past_events") : t("no_upcoming_events")}
          </EmptyNotice>
        ) : (
          <ul className="grid gap-4 md:grid-cols-2">
            {data.items.map((item) => (
              <li key={item.slug}>
                <EventCard item={item} />
              </li>
            ))}
          </ul>
        )}
        <Pagination
          page={page}
          pages={pages}
          hrefFor={(p) => (p === 1 ? base : `${base}${base.includes("?") ? "&" : "?"}page=${p}`)}
        />
      </Container>
    </>
  );
}
