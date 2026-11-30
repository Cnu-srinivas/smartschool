import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AcademicYearsPage } from "@/features/academic-years/components/academic-years-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("academicYears");
  return { title: t("title") };
}

export default function Page() {
  return <AcademicYearsPage />;
}
