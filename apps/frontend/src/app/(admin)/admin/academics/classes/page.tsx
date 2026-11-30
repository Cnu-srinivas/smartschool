import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ClassesPage } from "@/features/academics/components/classes-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("academics");
  return { title: t("classes") };
}

export default function Page() {
  return <ClassesPage />;
}
