import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";

import { GenerateCertificatePage } from "@/features/certificates/components/generate-certificate-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("certificates");
  return { title: t("generate_title") };
}

export default function Page() {
  return <GenerateCertificatePage />;
}
