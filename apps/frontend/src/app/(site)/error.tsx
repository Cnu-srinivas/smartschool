"use client";

import { useTranslations } from "next-intl";

import { Button } from "@/components/ui/button";

export default function SiteError({ reset }: { error: Error; reset: () => void }) {
  const t = useTranslations("cmsSite");
  return (
    <div className="mx-auto flex max-w-6xl flex-col items-center gap-4 px-4 py-24 text-center">
      <h1 className="text-2xl font-semibold">{t("error_title")}</h1>
      <p className="text-muted-foreground">{t("error_description")}</p>
      <Button variant="outline" onClick={reset}>
        {t("try_again")}
      </Button>
    </div>
  );
}
