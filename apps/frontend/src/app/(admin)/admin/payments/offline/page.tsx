import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { OfflinePaymentsPage } from "@/features/payments/components/offline-payments-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("payments");
  return { title: t("offline.title") };
}

export default function Page() {
  return <OfflinePaymentsPage />;
}
