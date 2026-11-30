import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { StudentTransportPage } from "@/features/transport/components/student-transport-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("transport");
  return { title: t("students.title") };
}

export default function Page() {
  return <StudentTransportPage />;
}
