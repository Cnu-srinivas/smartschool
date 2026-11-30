import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { HostelsPage } from "@/features/hostel/components/hostels-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hostel");
  return { title: t("hostels.title") };
}

export default function Page() {
  return <HostelsPage />;
}
