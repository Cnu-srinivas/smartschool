import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalLibraryPage } from "@/features/library/components/portal-library-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("library");
  return { title: t("portal.title") };
}

export default function Page() {
  return <PortalLibraryPage />;
}
