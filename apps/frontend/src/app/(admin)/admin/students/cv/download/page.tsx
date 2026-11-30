import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CvStudentsPage } from "@/features/student-cv/components/cv-students-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("studentCv");
  return { title: t("download_title") };
}

export default function Page() {
  return <CvStudentsPage mode="download" />;
}
