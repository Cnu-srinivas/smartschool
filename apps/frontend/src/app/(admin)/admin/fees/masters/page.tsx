import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StructuresPage } from "@/features/fees/components/structures-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("fees");
  return { title: t("structures.title") };
}

export default function Page() {
  return <StructuresPage />;
}
