import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { RouteVehiclesPage } from "@/features/transport/components/route-vehicles-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("transport");
  return { title: t("route_vehicles.title") };
}

export default function Page() {
  return <RouteVehiclesPage />;
}
