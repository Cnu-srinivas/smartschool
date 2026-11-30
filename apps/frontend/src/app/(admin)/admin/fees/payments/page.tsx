import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PaymentsPage } from "@/features/fees/components/payments-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("fees");
  return { title: t("payments.title") };
}

export default function Page() {
  return <PaymentsPage />;
}
