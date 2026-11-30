import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { ClassTeachersPage } from "@/features/academics/components/class-teachers-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("academics");
  return { title: t("class_teachers") };
}

export default function Page() {
  return <ClassTeachersPage />;
}
