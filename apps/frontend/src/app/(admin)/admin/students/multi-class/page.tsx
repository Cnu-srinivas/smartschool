import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { MultiClassPage } from "@/features/multi-class/components/multi-class-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("multiClass");
  return { title: t("title") };
}

export default function Page() {
  return <MultiClassPage />;
}
