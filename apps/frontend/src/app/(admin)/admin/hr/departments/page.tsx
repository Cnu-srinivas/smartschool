import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { MastersPage } from "@/features/hr/components/masters-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("departments") };
}

export default function Page() {
  return <MastersPage kind="departments" />;
}
