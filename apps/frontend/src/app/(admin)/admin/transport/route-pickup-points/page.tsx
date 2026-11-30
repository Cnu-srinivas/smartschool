import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { RouteStopsPage } from "@/features/transport/components/route-stops-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("transport");
  return { title: t("stops.title") };
}

export default function Page() {
  return <RouteStopsPage />;
}
