import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getFormatter, getTranslations } from "next-intl/server";
import { ChevronLeft } from "lucide-react";

import { fetchNews } from "@/features/cms/public-api";
import { contentMetadata } from "@/features/cms/site/metadata";
import { Container, RichContent } from "@/features/cms/site/content";

export const revalidate = 60;

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const item = await fetchNews(slug);
  if (!item) return {};
  return contentMetadata({
    title: item.title,
    description: item.summary,
    path: `/news/${item.slug}`,
    image: item.image?.url,
    article: { publishedTime: item.published_at },
  });
}

export default async function NewsArticlePage({ params }: Props) {
  const { slug } = await params;
  const item = await fetchNews(slug);
  if (!item) notFound();
  const [t, format] = await Promise.all([getTranslations("cmsSite"), getFormatter()]);
  return (
    <article>
      <Container className="max-w-3xl py-10">
        <Link
          href="/news"
          className="inline-flex items-center gap-1 text-sm text-[var(--site-primary)] hover:underline"
        >
          <ChevronLeft className="size-4 rtl:rotate-180" aria-hidden />
          {t("all_news")}
        </Link>
        <h1 className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl">{item.title}</h1>
        {item.published_at ? (
          <p className="mt-2 text-sm text-muted-foreground">
            {t("published_on", {
              date: format.dateTime(new Date(item.published_at), { dateStyle: "long" }),
            })}
          </p>
        ) : null}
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
