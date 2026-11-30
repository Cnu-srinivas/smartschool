import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LibraryReportsPage } from "@/features/library/components/library-reports-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("library");
  return { title: t("reports.title") };
}

export default function Page() {
  return <LibraryReportsPage />;
}
