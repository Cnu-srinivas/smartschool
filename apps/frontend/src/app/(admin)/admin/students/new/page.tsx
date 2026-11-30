import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StudentCreatePage } from "@/features/students/components/student-create-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("students");
  return { title: t("admit_student") };
}

export default function Page() {
  return <StudentCreatePage />;
}
