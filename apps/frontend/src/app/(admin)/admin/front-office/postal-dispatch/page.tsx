import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PostalPage } from "@/features/front-office/components/postal-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("frontOffice");
  return { title: t("postal.dispatch_title") };
}

export default function Page() {
  return <PostalPage kind="dispatch" />;
}
