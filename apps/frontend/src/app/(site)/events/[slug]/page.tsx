import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { CalendarDays, ChevronLeft, MapPin } from "lucide-react";

import { fetchEvent } from "@/features/cms/public-api";
import { contentMetadata } from "@/features/cms/site/metadata";
import { Container, EventDates, RichContent } from "@/features/cms/site/content";

export const revalidate = 60;

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const item = await fetchEvent(slug);
  if (!item) return {};
  return contentMetadata({
    title: item.title,
    description: item.summary,
    path: `/events/${item.slug}`,
    image: item.image?.url,
  });
}

export default async function EventPage({ params }: Props) {
  const { slug } = await params;
  const item = await fetchEvent(slug);
  if (!item) notFound();
  const t = await getTranslations("cmsSite");
  return (
    <article>
      <Container className="max-w-3xl py-10">
        <Link
          href="/events"
          className="inline-flex items-center gap-1 text-sm text-[var(--site-primary)] hover:underline"
        >
          <ChevronLeft className="size-4 rtl:rotate-180" aria-hidden />
          {t("all_events")}
        </Link>
        <h1 className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl">{item.title}</h1>
        <dl className="mt-4 grid gap-2 text-sm">
          <div className="flex items-center gap-2">
            <dt>
              <CalendarDays className="size-4" aria-hidden />
              <span className="sr-only">{t("when")}</span>
            </dt>
            <dd>
              <EventDates start={item.start_date} end={item.end_date} />
            </dd>
          </div>
          {item.venue ? (
            <div className="flex items-center gap-2">
              <dt>
                <MapPin className="size-4" aria-hidden />
                <span className="sr-only">{t("where")}</span>
              </dt>
              <dd>{item.venue}</dd>
            </div>
          ) : null}
        </dl>
        {item.summary ? <p className="mt-4 text-lg text-muted-foreground">{item.summary}</p> : null}
        {item.image ? (
          // eslint-disable-next-line @next/next/no-img-element -- API-served public file
          <img
            src={item.image.url}
            alt={item.image.title ?? ""}
            className="mt-6 max-h-[28rem] w-full rounded-xl object-cover"
          />
        ) : null}
        <RichContent html={item.body_html} className="mt-6" />
      </Container>
    </article>
  );
}
