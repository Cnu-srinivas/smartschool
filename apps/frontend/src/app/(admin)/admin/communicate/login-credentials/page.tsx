import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { LoginCredentialsPage } from "@/features/communications/components/login-credentials-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("nav.items");
  return { title: t("login_credentials_send") };
}

export default function Page() {
  return <LoginCredentialsPage />;
}
