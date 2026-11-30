import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { VehiclesPage } from "@/features/transport/components/vehicles-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("transport");
  return { title: t("vehicles.title") };
}

export default function Page() {
  return <VehiclesPage />;
}
