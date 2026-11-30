"use client";

import { Languages } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useTransition } from "react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { setLocaleAction } from "@/i18n/actions";
import { LOCALES } from "@/i18n/config";
import { useAuth } from "@/lib/auth/auth-provider";
import { hasPermission } from "@/lib/permissions";

import { useEnabledLanguages, useMyLanguage, useSetMyLanguage } from "../api";

const APPLIED_KEY = "ss_language_applied";

function readApplied(): string | null {
  try {
    return window.sessionStorage.getItem(APPLIED_KEY);
  } catch {
    return null;
  }
}

function writeApplied(value: string): void {
  try {
    window.sessionStorage.setItem(APPLIED_KEY, value);
  } catch {
    // private mode: the preference is simply re-applied next time
  }
}

/**
 * The header language switcher: the languages enabled in System Settings -> Languages
 * (bundled ones when the API is unreachable). Signed-in users' choice is saved to their
 * account (staff need `language_switcher:view`, as in legacy) and re-applied at sign-in.
 */
export function LanguageSwitcher() {
  const t = useTranslations("shell");
  const locale = useLocale();
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const { status, me } = useAuth();
  const languages = useEnabledLanguages();
  const preference = useMyLanguage();
  const savePreference = useSetMyLanguage();
  const signedIn = status === "authenticated" && me !== null;
  const canChoose =
    !signedIn || me.user_type !== "staff" || hasPermission(me, "language_switcher:view");

  const items = useMemo(
    () =>
      languages.data?.items.map((item) => ({
        code: item.code,
        label: item.native_name ?? item.name,
      })) ?? LOCALES.map((code) => ({ code: code as string, label: t(`locale_${code}`) })),
    [languages.data, t],
  );

  // Re-apply the account's language once per browser session (e.g. right after sign-in).
  const stored = preference.data?.locale ?? null;
  useEffect(() => {
    if (!signedIn || !stored || stored === locale) return;
    if (!items.some((item) => item.code === stored)) return;
    const marker = `${me.id}:${stored}`;
    if (readApplied() === marker) return;
    writeApplied(marker);
    startTransition(async () => {
      await setLocaleAction(stored);
      router.refresh();
    });
  }, [signedIn, stored, locale, items, me, router]);

  if (!canChoose || items.length < 2) return null;

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" size="icon" aria-label={t("language")} disabled={pending}>
          <Languages aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuRadioGroup
          value={locale}
          onValueChange={(next) =>
            startTransition(async () => {
              if (signedIn) {
                writeApplied(`${me.id}:${next}`);
                await savePreference.mutateAsync(next).catch(() => undefined);
              }
              await setLocaleAction(next);
              router.refresh();
            })
          }
        >
          {items.map((item) => (
            <DropdownMenuRadioItem key={item.code} value={item.code}>
              {item.label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
