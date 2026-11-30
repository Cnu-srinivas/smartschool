import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AdminDashboard } from "@/features/dashboard/components/admin-dashboard";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("dashboard") };
}

export default function AdminHomePage() {
  return <AdminDashboard />;
}
