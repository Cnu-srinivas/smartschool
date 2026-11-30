import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PortalHostelPage } from "@/features/hostel/components/portal-hostel-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hostel");
  return { title: t("portal.title") };
}

export default function Page() {
  return <PortalHostelPage />;
}
