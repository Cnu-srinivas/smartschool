import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { fetchAlbums, pageParam } from "@/features/cms/public-api";
import {
  AlbumCard,
  Container,
  EmptyNotice,
  PageHero,
  Pagination,
} from "@/features/cms/site/content";

export const revalidate = 60;

type Props = { searchParams: Promise<Record<string, string | string[] | undefined>> };

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("cmsSite");
  return { title: t("gallery"), alternates: { canonical: "/gallery" } };
}

export default async function GalleryPage({ searchParams }: Props) {
  const page = pageParam((await searchParams).page);
  const [t, data] = await Promise.all([getTranslations("cmsSite"), fetchAlbums(page)]);
  if (!data) notFound();
  const pages = Math.max(1, Math.ceil(data.total / data.size));
  return (
    <>
      <PageHero title={t("gallery")} description={t("gallery_intro")} />
      <Container className="py-10">
        {data.items.length === 0 ? (
          <EmptyNotice>{t("no_albums")}</EmptyNotice>
        ) : (
          <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
            {data.items.map((item) => (
              <li key={item.slug}>
                <AlbumCard item={item} />
              </li>
            ))}
          </ul>
        )}
        <Pagination
          page={page}
          pages={pages}
          hrefFor={(p) => (p === 1 ? "/gallery" : `/gallery?page=${p}`)}
        />
      </Container>
    </>
  );
}
