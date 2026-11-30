import Link from "next/link";
import { getTranslations } from "next-intl/server";

import { Button } from "@/components/ui/button";
import { Container } from "@/features/cms/site/content";

export default async function SiteNotFound() {
  const t = await getTranslations("cmsSite");
  return (
    <Container className="flex flex-col items-center gap-4 py-24 text-center">
      <p className="text-5xl font-bold text-muted-foreground">404</p>
      <h1 className="text-2xl font-semibold">{t("not_found_title")}</h1>
      <p className="text-muted-foreground">{t("not_found_description")}</p>
      <Button asChild variant="outline">
        <Link href="/">{t("back_home")}</Link>
      </Button>
    </Container>
  );
}
