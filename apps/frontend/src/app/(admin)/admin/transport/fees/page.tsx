import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { FeeMasterPage } from "@/features/transport/components/fee-master-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("transport");
  return { title: t("fee_master.title") };
}

export default function Page() {
  return <FeeMasterPage />;
}
