import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { PayrollPage } from "@/features/hr/components/payroll-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("hr");
  return { title: t("payroll") };
}

export default function Page() {
  return <PayrollPage />;
}
