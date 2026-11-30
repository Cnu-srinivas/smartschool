import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { TeacherTimetablePage } from "@/features/academics/components/teacher-timetable-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("academics");
  return { title: t("teacher_timetable") };
}

export default function Page() {
  return <TeacherTimetablePage />;
}
