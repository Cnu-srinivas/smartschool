"use client";

import { Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";

import { homePathFor, useAuth } from "@/lib/auth/auth-provider";
import type { UserType } from "@/features/auth/schemas";

export function FullPageSpinner() {
  const t = useTranslations("common");
  return (
    <div className="flex min-h-svh items-center justify-center" role="status">
      <Loader2 className="size-6 animate-spin text-muted-foreground" aria-hidden />
      <span className="sr-only">{t("loading")}</span>
    </div>
  );
}

/**
 * Client-side session gate for a shell: waits for the refresh bootstrap, sends
 * anonymous users to /login and users of the wrong type to their own home.
 */
export function AuthGate({ allow, children }: { allow: readonly UserType[]; children: ReactNode }) {
  const { status, me } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const allowed = me ? allow.includes(me.user_type) : false;

  useEffect(() => {
    if (status === "unauthenticated") {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    } else if (status === "authenticated" && me && !allowed) {
      router.replace(homePathFor(me.user_type));
    }
  }, [status, me, allowed, router, pathname]);

  if (status !== "authenticated" || !allowed) return <FullPageSpinner />;
  return <>{children}</>;
}
