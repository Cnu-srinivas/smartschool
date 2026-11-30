import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PrintTemplatesPage } from "@/features/system-config/components/print-templates-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("print_header_footer") };
}

export default function Page() {
  return <PrintTemplatesPage />;
}
