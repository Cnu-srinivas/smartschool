import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { FrontOfficeSetupPage } from "@/features/front-office/components/setup-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("frontOffice");
  return { title: t("setup.title") };
}

export default function Page() {
  return <FrontOfficeSetupPage />;
}
