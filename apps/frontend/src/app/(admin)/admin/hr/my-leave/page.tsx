import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { MyLeavePage } from "@/features/hr/components/leave-requests-pages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("my_leave") };
}

export default function Page() {
  return <MyLeavePage />;
}
