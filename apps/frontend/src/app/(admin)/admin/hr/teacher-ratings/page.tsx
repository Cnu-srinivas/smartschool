import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { TeacherRatingsPage } from "@/features/teacher-ratings/components/teacher-ratings-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("teacherRatings");
  return { title: t("title") };
}

export default function Page() {
  return <TeacherRatingsPage />;
}
