import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { TimetablePage } from "@/features/academics/components/timetable-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("academics");
  return { title: t("class_timetable") };
}

export default function Page() {
  return <TimetablePage />;
}
