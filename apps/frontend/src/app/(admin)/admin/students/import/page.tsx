import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ImportPage } from "@/features/students/components/import-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("students");
  return { title: t("import_title") };
}

export default function Page() {
  return <ImportPage />;
}
