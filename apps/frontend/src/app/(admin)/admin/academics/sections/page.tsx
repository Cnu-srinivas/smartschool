import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SectionsPage } from "@/features/academics/components/sections-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("academics");
  return { title: t("sections") };
}

export default function Page() {
  return <SectionsPage />;
}
