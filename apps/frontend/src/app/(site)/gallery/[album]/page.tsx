import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";
import { ChevronLeft } from "lucide-react";

import { fetchAlbum } from "@/features/cms/public-api";
import { contentMetadata } from "@/features/cms/site/metadata";
import { Container } from "@/features/cms/site/content";
import { GalleryGrid } from "@/features/cms/site/gallery-grid";

export const revalidate = 60;

type Props = { params: Promise<{ album: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { album: slug } = await params;
  const album = await fetchAlbum(slug);
  if (!album) return {};
  return contentMetadata({
    title: album.title,
    description: album.description,
    path: `/gallery/${album.slug}`,
    image: album.cover?.url,
  });
}

export default async function AlbumPage({ params }: Props) {
  const { album: slug } = await params;
  const album = await fetchAlbum(slug);
  if (!album) notFound();
  const t = await getTranslations("cmsSite");
  return (
    <Container className="py-10">
      <Link
        href="/gallery"
        className="inline-flex items-center gap-1 text-sm text-[var(--site-primary)] hover:underline"
      >
        <ChevronLeft className="size-4 rtl:rotate-180" aria-hidden />
        {t("all_albums")}
      </Link>
      <h1 className="mt-4 text-3xl font-bold tracking-tight sm:text-4xl">{album.title}</h1>
      {album.description ? (
        <p className="mt-3 max-w-3xl whitespace-pre-line text-muted-foreground">
          {album.description}
        </p>
      ) : null}
      <p className="mt-2 text-sm text-muted-foreground">
        {t("photo_count", { count: album.image_count })}
      </p>
      <div className="mt-8">
        <GalleryGrid album={album} />
      </div>
    </Container>
  );
}
