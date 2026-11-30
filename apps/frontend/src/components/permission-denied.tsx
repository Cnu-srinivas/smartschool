import { ShieldX } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface PermissionDeniedProps {
  className?: string;
  /** Where the "back" button goes. */
  homeHref?: string;
}

export function PermissionDenied({ className, homeHref = "/admin" }: PermissionDeniedProps) {
  const t = useTranslations("errors");
  return (
    <div
      role="alert"
      className={cn(
        "flex flex-col items-center justify-center gap-3 px-6 py-16 text-center",
        className,
      )}
    >
      <div className="flex size-14 items-center justify-center rounded-full bg-destructive/10">
        <ShieldX className="size-7 text-destructive" aria-hidden />
      </div>
      <h2 className="text-lg font-semibold">{t("forbidden_title")}</h2>
      <p className="max-w-md text-sm text-muted-foreground">{t("forbidden_description")}</p>
      <Button asChild variant="outline">
        <Link href={homeHref}>{t("back_home")}</Link>
      </Button>
    </div>
  );
}
