import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PaymentReturnPage } from "@/features/portal/components/payment-return-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("portal");
  return { title: t("payment.title") };
}

export default function Page() {
  return <PaymentReturnPage />;
}
