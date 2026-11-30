import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { VisitorsPage } from "@/features/front-office/components/visitors-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("frontOffice");
  return { title: t("visitors.title") };
}

export default function Page() {
  return <VisitorsPage />;
}
