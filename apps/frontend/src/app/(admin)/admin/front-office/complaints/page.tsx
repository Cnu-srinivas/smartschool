import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ComplaintsPage } from "@/features/front-office/components/complaints-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("frontOffice");
  return { title: t("complaints.title") };
}

export default function Page() {
  return <ComplaintsPage />;
}
