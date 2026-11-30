import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PickupPointsPage } from "@/features/transport/components/masters-pages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("transport");
  return { title: t("points.title") };
}

export default function Page() {
  return <PickupPointsPage />;
}
