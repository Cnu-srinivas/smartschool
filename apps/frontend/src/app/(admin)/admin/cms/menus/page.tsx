import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { MenusPage } from "@/features/cms/components/menus-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("cms_menus") };
}

export default function Page() {
  return <MenusPage />;
}
