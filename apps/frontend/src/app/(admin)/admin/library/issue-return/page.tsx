import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { IssueReturnPage } from "@/features/library/components/issue-return-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("library");
  return { title: t("desk.title") };
}

export default function Page() {
  return <IssueReturnPage />;
}
