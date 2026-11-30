import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { SubjectGroupsPage } from "@/features/academics/components/subject-groups-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("academics");
  return { title: t("subject_groups") };
}

export default function Page() {
  return <SubjectGroupsPage />;
}
