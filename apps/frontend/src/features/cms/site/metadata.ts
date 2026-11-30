import type { Metadata } from "next";

/** Page metadata for the public site. Missing descriptions are left out (not `undefined`),
 * so the site-wide description from the `(site)` layout still applies. */
export function contentMetadata({
  title,
  description,
  path,
  image,
  article,
}: {
  title: string;
  description?: string | null;
  path: string;
  image?: string | null;
  article?: { publishedTime?: string | null };
}): Metadata {
  return {
    title,
    ...(description ? { description } : {}),
    alternates: { canonical: path },
    openGraph: {
      title,
      url: path,
      ...(description ? { description } : {}),
      ...(image ? { images: [image] } : {}),
      ...(article
        ? {
            type: "article" as const,
            ...(article.publishedTime ? { publishedTime: article.publishedTime } : {}),
          }
        : {}),
    },
  };
}
