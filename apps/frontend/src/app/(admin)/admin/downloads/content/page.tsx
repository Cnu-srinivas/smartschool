import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ContentsPage } from "@/features/downloads/components/contents-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("downloads");
  return { title: t("upload_content") };
}

export default function Page() {
  return <ContentsPage />;
}
