import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { TemplatesPage } from "@/features/communications/components/templates-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("email_templates") };
}

export default function Page() {
  return <TemplatesPage channel="email" />;
}
