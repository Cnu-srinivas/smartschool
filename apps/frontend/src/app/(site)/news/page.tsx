import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { fetchNewsList, pageParam } from "@/features/cms/public-api";
import {
  Container,
  EmptyNotice,
  NewsCard,
  PageHero,
  Pagination,
} from "@/features/cms/site/content";

export const revalidate = 60;

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("cmsSite");
  return { title: t("news"), alternates: { canonical: "/news" } };
}

export default async function NewsListPage({ searchParams }: Props) {
  const page = pageParam((await searchParams).page);
  const [t, data] = await Promise.all([getTranslations("cmsSite"), fetchNewsList(page)]);
  if (!data) notFound();
  const pages = Math.max(1, Math.ceil(data.total / data.size));
  return (
    <>
      <PageHero title={t("news")} description={t("news_intro")} />
      <Container className="py-10">
        {data.items.length === 0 ? (
          <EmptyNotice>{t("no_news")}</EmptyNotice>
        ) : (
          <ul className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {data.items.map((item) => (
              <li key={item.slug}>
                <NewsCard item={item} />
              </li>
            ))}
          </ul>
        )}
        <Pagination
          page={page}
          pages={pages}
          hrefFor={(p) => (p === 1 ? "/news" : `/news?page=${p}`)}
        />
      </Container>
    </>
  );
}
