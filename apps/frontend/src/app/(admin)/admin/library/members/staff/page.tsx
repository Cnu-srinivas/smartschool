import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LibraryMembersPage } from "@/features/library/components/members-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("library");
  return { title: t("members.title_staff") };
}

export default function Page() {
  return <LibraryMembersPage memberType="staff" />;
}
