import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { BannersPage } from "@/features/cms/components/banners-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("cms_banners") };
}

export default function Page() {
  return <BannersPage />;
}
