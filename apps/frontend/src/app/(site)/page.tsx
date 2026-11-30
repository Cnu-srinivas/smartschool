import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { Button } from "@/components/ui/button";
import { fetchHome, fetchSite } from "@/features/cms/public-api";
import { BannerCarousel } from "@/features/cms/site/banner-carousel";
import {
  AlbumCard,
  Container,
  EventCard,
  NewsCard,
  RichContent,
  SectionHeading,
} from "@/features/cms/site/content";

export const revalidate = 60;

export async function generateMetadata(): Promise<Metadata> {
  const [site, home] = await Promise.all([fetchSite(), fetchHome().catch(() => null)]);
  if (!site?.enabled) return {};
  const description = home?.page?.seo_description ?? site.seo_description;
  return {
    title: { absolute: home?.page?.seo_title ?? site.school_name },
    ...(description ? { description } : {}),
    alternates: { canonical: "/" },
  };
}

export default async function HomePage() {
  const [site, home] = await Promise.all([fetchSite(), fetchHome()]);
  if (!site?.enabled || !home) redirect("/login");
  const t = await getTranslations("cmsSite");
  const intro = home.page;

  return (
    <>
      {home.sections.banners && home.banners.length > 0 ? (
        <BannerCarousel banners={home.banners} />
      ) : (
        <div className="border-b bg-gradient-to-b from-[var(--site-primary)]/15 to-transparent">
          <Container className="py-16 sm:py-24">
            <h1 className="text-4xl font-bold tracking-tight sm:text-5xl">{site.school_name}</h1>
            {site.seo_description ? (
              <p className="mt-4 max-w-2xl text-lg text-muted-foreground">{site.seo_description}</p>
            ) : null}
          </Container>
        </div>
      )}

      {intro && intro.body_html.trim() ? (
        <Container className="py-12">
          <RichContent html={intro.body_html} className="mx-auto max-w-3xl text-lg" />
        </Container>
      ) : null}

      {home.sections.news && home.news.length > 0 ? (
        <Container className="py-10">
          <section aria-labelledby="home-news">
            <SectionHeading
              id="home-news"
              title={t("latest_news")}
              href="/news"
              linkLabel={t("all_news")}
            />
            <ul className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
              {home.news.map((item) => (
                <li key={item.slug}>
                  <NewsCard item={item} />
                </li>
              ))}
            </ul>
          </section>
        </Container>
      ) : null}

      {home.sections.events && home.events.length > 0 ? (
        <div className="bg-muted/40 py-10">
          <Container>
            <section aria-labelledby="home-events">
              <SectionHeading
                id="home-events"
                title={t("upcoming_events")}
                href="/events"
                linkLabel={t("all_events")}
              />
              <ul className="grid gap-4 md:grid-cols-3">
                {home.events.map((item) => (
                  <li key={item.slug}>
                    <EventCard item={item} />
                  </li>
                ))}
              </ul>
            </section>
          </Container>
        </div>
      ) : null}

      {home.sections.gallery && home.gallery.length > 0 ? (
        <Container className="py-10">
          <section aria-labelledby="home-gallery">
            <SectionHeading
              id="home-gallery"
              title={t("gallery")}
              href="/gallery"
              linkLabel={t("all_albums")}
            />
            <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
              {home.gallery.map((item) => (
                <li key={item.slug}>
                  <AlbumCard item={item} />
                </li>
              ))}
            </ul>
          </section>
        </Container>
      ) : null}

      <Container className="py-10">
        <div className="flex flex-col items-start gap-4 rounded-2xl bg-[var(--site-primary)] p-8 text-[var(--site-primary-fg)] sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-2xl font-bold">{t("cta_title")}</h2>
            <p className="mt-1 opacity-90">{t("cta_description")}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {site.show_apply_link ? (
              <Button
                asChild
                className="bg-[var(--site-accent)] text-[var(--site-accent-fg)] hover:bg-[var(--site-accent)]/90"
              >
                <Link href="/apply">{t("apply_online")}</Link>
              </Button>
            ) : null}
            <Button asChild variant="secondary">
              <Link href="/contact">{t("contact_us")}</Link>
            </Button>
          </div>
        </div>
      </Container>
    </>
  );
}
