import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { CvBuilderPage } from "@/features/student-cv/components/cv-builder-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("studentCv");
  return { title: t("build_title") };
}

export default async function Page({ params }: { params: Promise<{ studentId: string }> }) {
  const { studentId } = await params;
  const value = Number(studentId);
  if (!Number.isInteger(value) || value <= 0) notFound();
  return <CvBuilderPage studentId={value} />;
}
