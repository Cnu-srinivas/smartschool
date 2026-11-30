import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";

import { fetchPage } from "@/features/cms/public-api";
import { contentMetadata } from "@/features/cms/site/metadata";
import { Container, PageHero, RichContent } from "@/features/cms/site/content";

export const revalidate = 60;

type Props = { params: Promise<{ slug: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { slug } = await params;
  const page = await fetchPage(slug);
  if (!page) return {};
  return contentMetadata({
    title: page.seo_title ?? page.title,
    description: page.seo_description,
    path: `/p/${page.slug}`,
    image: page.image?.url,
  });
}

export default async function CmsPage({ params }: Props) {
  const { slug } = await params;
  const page = await fetchPage(slug);
  if (!page) notFound();
  if (page.system_key === "home") redirect("/");
  if (page.system_key === "contact") redirect("/contact");
  return (
    <article>
      <PageHero title={page.title} description={page.seo_description} />
      <Container className="py-10">
        {page.image ? (
          // eslint-disable-next-line @next/next/no-img-element -- API-served public file
          <img
            src={page.image.url}
            alt={page.image.title ?? ""}
            className="mb-8 max-h-[28rem] w-full rounded-xl object-cover"
          />
        ) : null}
        <RichContent html={page.body_html} className="mx-auto max-w-3xl" />
      </Container>
    </article>
  );
}
