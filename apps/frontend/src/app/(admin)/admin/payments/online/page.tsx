import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { OnlinePaymentsPage } from "@/features/payments/components/online-payments-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("payments");
  return { title: t("online.title") };
}

export default function Page() {
  return <OnlinePaymentsPage />;
}
