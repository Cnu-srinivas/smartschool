import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ComposePage } from "@/features/communications/components/compose-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("send_email") };
}

export default function Page() {
  return <ComposePage channel="email" />;
}
