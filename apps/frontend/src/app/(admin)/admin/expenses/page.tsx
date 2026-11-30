import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { EntriesPage } from "@/features/finance/components/ledger-pages";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("finance");
  return { title: t("expense_manage.title") };
}

export default function Page() {
  return <EntriesPage kind="expense" mode="manage" />;
}
