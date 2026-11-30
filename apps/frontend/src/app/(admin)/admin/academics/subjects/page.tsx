import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SubjectsPage } from "@/features/academics/components/subjects-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("academics");
  return { title: t("subjects") };
}

export default function Page() {
  return <SubjectsPage />;
}
