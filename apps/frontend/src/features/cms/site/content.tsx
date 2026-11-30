import { CalendarDays, ChevronLeft, ChevronRight, ImageIcon, MapPin } from "lucide-react";
import Link from "next/link";
import { getFormatter, getTranslations } from "next-intl/server";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";

import type {
  PublicCmsAlbumCard,
  PublicCmsEventCard,
  PublicCmsMedia,
  PublicCmsNewsCard,
} from "../schemas";

/**
 * CMS HTML. It was sanitised by the API with an allowlist (no scripts, event handlers or
 * unsafe URLs), so it is rendered as-is with typographic styles.
 */
export function RichContent({ html, className }: { html: string; className?: string }) {
  if (!html.trim()) return null;
  return (
    <div
      className={cn(
        "max-w-none leading-7 text-foreground",
        "[&_a]:font-medium [&_a]:text-[var(--site-primary)] [&_a]:underline [&_a]:underline-offset-2",
        "[&_blockquote]:my-4 [&_blockquote]:border-s-4 [&_blockquote]:ps-4 [&_blockquote]:italic",
        "[&_h1]:mt-8 [&_h1]:mb-3 [&_h1]:text-3xl [&_h1]:font-bold",
        "[&_h2]:mt-8 [&_h2]:mb-3 [&_h2]:text-2xl [&_h2]:font-semibold",
        "[&_h3]:mt-6 [&_h3]:mb-2 [&_h3]:text-xl [&_h3]:font-semibold",
        "[&_h4]:mt-4 [&_h4]:mb-2 [&_h4]:font-semibold",
        "[&_hr]:my-6 [&_img]:my-4 [&_img]:h-auto [&_img]:max-w-full [&_img]:rounded-lg",
        "[&_ol]:my-3 [&_ol]:list-decimal [&_ol]:ps-6 [&_ul]:my-3 [&_ul]:list-disc [&_ul]:ps-6",
        "[&_p]:my-3 [&_pre]:my-4 [&_pre]:overflow-x-auto [&_pre]:rounded [&_pre]:bg-muted [&_pre]:p-3",
        "[&_table]:my-4 [&_table]:w-full [&_table]:border-collapse [&_td]:border [&_td]:p-2 [&_th]:border [&_th]:bg-muted [&_th]:p-2",
        className,
      )}
      // Sanitised server-side (communications allowlist sanitiser).
      dangerouslySetInnerHTML={{ __html: html }}
    />
  );
}

export function PageHero({
  title,
  description,
  children,
}: {
  title: string;
  description?: string | null;
  children?: ReactNode;
}) {
  return (
    <div className="border-b bg-gradient-to-b from-[var(--site-primary)]/10 to-transparent">
      <div className="mx-auto max-w-6xl px-4 py-10 sm:py-14">
        <h1 className="text-3xl font-bold tracking-tight sm:text-4xl">{title}</h1>
        {description ? (
          <p className="mt-3 max-w-3xl text-lg text-muted-foreground">{description}</p>
        ) : null}
        {children}
      </div>
    </div>
  );
}

export function Container({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cn("mx-auto max-w-6xl px-4", className)}>{children}</div>;
}

function CardImage({ image, className }: { image: PublicCmsMedia | null; className?: string }) {
  return (
    <div className={cn("aspect-[16/10] overflow-hidden bg-muted", className)}>
      {image ? (
        // eslint-disable-next-line @next/next/no-img-element -- API-served public file
        <img
          src={image.url}
          alt={image.title ?? ""}
          loading="lazy"
          className="size-full object-cover transition-transform duration-300 group-hover:scale-105"
        />
      ) : (
        <div className="flex size-full items-center justify-center">
          <ImageIcon className="size-8 text-muted-foreground" aria-hidden />
        </div>
      )}
    </div>
  );
}

const CARD =
  "group flex h-full flex-col overflow-hidden rounded-xl border bg-card shadow-sm outline-none transition-shadow hover:shadow-md focus-visible:ring-2 focus-visible:ring-[var(--site-primary)]";

export async function NewsCard({ item }: { item: PublicCmsNewsCard }) {
  const format = await getFormatter();
  return (
    <Link href={`/news/${item.slug}`} className={CARD}>
      <CardImage image={item.image} />
      <div className="flex flex-1 flex-col gap-2 p-4">
        {item.published_at ? (
          <time dateTime={item.published_at} className="text-xs text-muted-foreground">
            {format.dateTime(new Date(item.published_at), { dateStyle: "long" })}
          </time>
        ) : null}
        <h3 className="text-lg leading-snug font-semibold">{item.title}</h3>
        {item.summary ? (
          <p className="line-clamp-3 text-sm text-muted-foreground">{item.summary}</p>
        ) : null}
      </div>
    </Link>
  );
}

export async function EventDates({ start, end }: { start: string; end: string }) {
  const format = await getFormatter();
  const startText = format.dateTime(new Date(start), { dateStyle: "long" });
  if (start === end) return <time dateTime={start}>{startText}</time>;
  return (
    <span>
      <time dateTime={start}>{startText}</time>
      {" – "}
      <time dateTime={end}>{format.dateTime(new Date(end), { dateStyle: "long" })}</time>
    </span>
  );
}

export async function EventCard({ item }: { item: PublicCmsEventCard }) {
  const format = await getFormatter();
  const start = new Date(item.start_date);
  return (
    <Link href={`/events/${item.slug}`} className={cn(CARD, "flex-row")}>
      <div className="flex w-20 shrink-0 flex-col items-center justify-center bg-[var(--site-primary)] text-[var(--site-primary-fg)]">
        <span className="text-2xl leading-none font-bold">
          {format.dateTime(start, { day: "numeric" })}
        </span>
        <span className="text-xs uppercase">{format.dateTime(start, { month: "short" })}</span>
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1 p-4">
        <h3 className="leading-snug font-semibold">{item.title}</h3>
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <CalendarDays className="size-3.5" aria-hidden />
          <EventDates start={item.start_date} end={item.end_date} />
        </p>
        {item.venue ? (
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <MapPin className="size-3.5" aria-hidden />
            {item.venue}
          </p>
        ) : null}
        {item.summary ? (
          <p className="line-clamp-2 text-sm text-muted-foreground">{item.summary}</p>
        ) : null}
      </div>
    </Link>
  );
}

export async function AlbumCard({ item }: { item: PublicCmsAlbumCard }) {
  const t = await getTranslations("cmsSite");
  return (
    <Link href={`/gallery/${item.slug}`} className={CARD}>
      <CardImage image={item.cover} className="aspect-square" />
      <div className="flex flex-1 flex-col gap-1 p-4">
        <h3 className="leading-snug font-semibold">{item.title}</h3>
        <p className="text-xs text-muted-foreground">
          {t("photo_count", { count: item.image_count })}
        </p>
      </div>
    </Link>
  );
}

export async function Pagination({
  page,
  pages,
  hrefFor,
}: {
  page: number;
  pages: number;
  hrefFor: (page: number) => string;
}) {
  if (pages <= 1) return null;
  const t = await getTranslations("cmsSite");
  const link =
    "inline-flex items-center gap-1 rounded-md border px-3 py-2 text-sm hover:bg-muted aria-disabled:pointer-events-none aria-disabled:opacity-50";
  return (
    <nav aria-label={t("pagination")} className="mt-10 flex items-center justify-between">
      {page > 1 ? (
        <Link href={hrefFor(page - 1)} className={link} rel="prev">
          <ChevronLeft className="size-4 rtl:rotate-180" aria-hidden />
          {t("newer")}
        </Link>
      ) : (
        <span className={link} aria-disabled>
          <ChevronLeft className="size-4 rtl:rotate-180" aria-hidden />
          {t("newer")}
        </span>
      )}
      <span className="text-sm text-muted-foreground">{t("page_of", { page, pages })}</span>
      {page < pages ? (
        <Link href={hrefFor(page + 1)} className={link} rel="next">
          {t("older")}
          <ChevronRight className="size-4 rtl:rotate-180" aria-hidden />
        </Link>
      ) : (
        <span className={link} aria-disabled>
          {t("older")}
          <ChevronRight className="size-4 rtl:rotate-180" aria-hidden />
        </span>
      )}
    </nav>
  );
}

export function SectionHeading({
  id,
  title,
  href,
  linkLabel,
}: {
  id?: string;
  title: string;
  href?: string;
  linkLabel?: string;
}) {
  return (
    <div className="mb-6 flex items-end justify-between gap-4">
      <h2 id={id} className="text-2xl font-bold tracking-tight">
        {title}
      </h2>
      {href && linkLabel ? (
        <Link
          href={href}
          className="inline-flex items-center gap-1 text-sm font-medium text-[var(--site-primary)] hover:underline"
        >
          {linkLabel}
          <ChevronRight className="size-4 rtl:rotate-180" aria-hidden />
        </Link>
      ) : null}
    </div>
  );
}

export function EmptyNotice({ children }: { children: ReactNode }) {
  return (
    <p className="rounded-xl border border-dashed px-6 py-12 text-center text-muted-foreground">
      {children}
    </p>
  );
}
