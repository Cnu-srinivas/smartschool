import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { HomeworkPage } from "@/features/homework/components/homework-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("homework");
  return { title: t("homework") };
}

export default function Page() {
  return <HomeworkPage />;
}
