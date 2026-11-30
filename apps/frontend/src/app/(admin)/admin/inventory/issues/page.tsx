import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { IssuesPage } from "@/features/inventory/components/issues-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("inventory");
  return { title: t("issues.title") };
}

export default function Page() {
  return <IssuesPage />;
}
