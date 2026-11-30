import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CategoriesPage } from "@/features/inventory/components/masters-pages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("inventory");
  return { title: t("categories.title") };
}

export default function Page() {
  return <CategoriesPage />;
}
