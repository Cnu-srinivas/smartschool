import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { DevicesPage } from "@/features/attendance/components/devices-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("attendance");
  return { title: t("devices_title") };
}

export default function Page() {
  return <DevicesPage />;
}
