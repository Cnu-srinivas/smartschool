import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AlumniPage } from "@/features/alumni/components/alumni-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("alumni");
  return { title: t("alumni_title") };
}

export default function Page() {
  return <AlumniPage />;
}
