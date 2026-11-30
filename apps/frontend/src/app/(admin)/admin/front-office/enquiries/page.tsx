import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { EnquiriesPage } from "@/features/front-office/components/enquiries-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("frontOffice");
  return { title: t("enquiries.title") };
}

export default function Page() {
  return <EnquiriesPage />;
}
