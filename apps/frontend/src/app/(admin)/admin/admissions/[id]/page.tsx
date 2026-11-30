import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getTranslations } from "next-intl/server";

import { AdmissionReviewPage } from "@/features/admissions/components/admission-review-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("admissions");
  return { title: t("review") };
}

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const value = Number(id);
  if (!Number.isInteger(value) || value <= 0) notFound();
  return <AdmissionReviewPage admissionId={value} />;
}
