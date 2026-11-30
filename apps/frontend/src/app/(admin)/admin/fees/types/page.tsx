import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { FeeTypesPage } from "@/features/fees/components/setup-pages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("fees");
  return { title: t("types.title") };
}

export default function Page() {
  return <FeeTypesPage />;
}
