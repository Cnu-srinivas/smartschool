import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { AuditLogsPage } from "@/features/audit-logs/components/audit-logs-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("auditLogs");
  return { title: t("title") };
}

export default function Page() {
  return <AuditLogsPage />;
}
