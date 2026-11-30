import { Construction } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/page-header";

interface ComingSoonProps {
  title: string;
  groupLabel?: string;
  backHref: string;
}

/** Generic placeholder for navigation items whose status is "planned". */
export function ComingSoon({ title, groupLabel, backHref }: ComingSoonProps) {
  const t = useTranslations("placeholder");
  return (
    <div>
      <PageHeader title={title} description={groupLabel} />
      <div className="flex flex-col items-center justify-center gap-4 rounded-lg border border-dashed px-6 py-16 text-center">
        <div className="flex size-14 items-center justify-center rounded-full bg-muted">
          <Construction className="size-7 text-muted-foreground" aria-hidden />
        </div>
        <div className="space-y-1">
          <h2 className="text-lg font-semibold">{t("title")}</h2>
          <p className="max-w-md text-sm text-muted-foreground">{t("description")}</p>
        </div>
        <Button asChild variant="outline">
          <Link href={backHref}>{t("back")}</Link>
        </Button>
      </div>
    </div>
  );
}
