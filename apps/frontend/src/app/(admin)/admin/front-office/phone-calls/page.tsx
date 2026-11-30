import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PhoneCallsPage } from "@/features/front-office/components/phone-calls-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("frontOffice");
  return { title: t("calls.title") };
}

export default function Page() {
  return <PhoneCallsPage />;
}
