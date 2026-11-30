import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PublicSharePage } from "@/features/downloads/components/public-share-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("downloads.public");
  return { title: t("page_title"), robots: { index: false, follow: false } };
}

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <PublicSharePage token={token} />;
}
