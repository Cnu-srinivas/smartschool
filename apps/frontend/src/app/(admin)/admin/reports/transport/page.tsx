import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { TransportReportsPage } from "@/features/transport/components/transport-reports-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("transport");
  return { title: t("reports.title") };
}

export default function Page() {
  return <TransportReportsPage />;
}
