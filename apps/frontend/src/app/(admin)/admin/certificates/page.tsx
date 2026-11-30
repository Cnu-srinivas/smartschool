import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { CertificateTemplatesPage } from "@/features/certificates/components/certificate-templates-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("certificates");
  return { title: t("certificates_title") };
}

export default function Page() {
  return <CertificateTemplatesPage />;
}
