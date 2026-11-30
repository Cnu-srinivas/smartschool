import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { VideosPage } from "@/features/downloads/components/videos-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("downloads");
  return { title: t("video_tutorials") };
}

export default function Page() {
  return <VideosPage />;
}
