import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StudentsPage } from "@/features/students/components/students-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("students");
  return { title: t("disabled_students") };
}

export default function Page() {
  return <StudentsPage mode="disabled" />;
}
