import { useTranslations } from "next-intl";
import Link from "next/link";

import { Button } from "@/components/ui/button";

export default function NotFound() {
  const t = useTranslations("errors");
  return (
    <main className="flex min-h-svh flex-col items-center justify-center gap-4 p-6 text-center">
      <p className="text-5xl font-bold text-muted-foreground">404</p>
      <h1 className="text-xl font-semibold">{t("not_found_title")}</h1>
      <p className="text-sm text-muted-foreground">{t("not_found_description")}</p>
      <Button asChild variant="outline">
        <Link href="/">{t("back_home")}</Link>
      </Button>
    </main>
  );
}
