import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CustomFieldsPage } from "@/features/custom-fields/components/custom-fields-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("customFields");
  return { title: t("title") };
}

export default function Page() {
  return <CustomFieldsPage />;
}
