"use client";

import { Copy, Download, KeyRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";

import { downloadCsv, toCsv } from "@/components/data-table";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

import type { Credential } from "../schemas";

interface Props {
  credentials: Credential[] | null;
  onClose: () => void;
}

/** Shows generated passwords once (they are never retrievable again). */
export function CredentialsDialog({ credentials, onClose }: Props) {
  const t = useTranslations("students");
  const tc = useTranslations("common");
  const shown = credentials?.filter((c) => c.password) ?? [];
  const existing = credentials?.filter((c) => !c.password) ?? [];

  const copy = (c: Credential) => {
    void navigator.clipboard
      ?.writeText(`${c.username} / ${c.password ?? ""}`)
      .then(() => toast.success(t("copied")))
      .catch(() => undefined);
  };

  return (
    <Dialog open={credentials !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{t("credentials_title")}</DialogTitle>
          <DialogDescription>{t("credentials_once")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          {shown.map((c) => (
            <div
              key={`${c.kind}-${c.user_id}`}
              className="flex items-center gap-3 rounded-md border p-3"
            >
              <KeyRound className="size-4 text-muted-foreground" aria-hidden />
              <div className="min-w-0 flex-1 text-sm">
                <p className="font-medium">
                  {c.kind === "student" ? t("student_login") : t("parent_login")}
                </p>
                <p className="font-mono" dir="ltr">
                  {c.username} · {c.password}
                </p>
                {c.emailed_to ? (
                  <p className="text-muted-foreground">
                    {t("emailed_to", { email: c.emailed_to })}
                  </p>
                ) : null}
              </div>
              <Button variant="ghost" size="icon-sm" aria-label={t("copy")} onClick={() => copy(c)}>
                <Copy aria-hidden />
              </Button>
            </div>
          ))}
          {existing.length > 0 ? (
            <Alert>
              <AlertDescription>
                {t("logins_existing", { names: existing.map((c) => c.username).join(", ") })}
              </AlertDescription>
            </Alert>
          ) : null}
        </div>
        <DialogFooter>
          {shown.length > 1 ? (
            <Button
              variant="outline"
              onClick={() =>
                downloadCsv(
                  "credentials",
                  toCsv(
                    [t("login_type"), t("username"), t("password")],
                    shown.map((c) => [c.kind, c.username, c.password ?? ""]),
                  ),
                )
              }
            >
              <Download data-icon="inline-start" aria-hidden />
              {t("download_csv")}
            </Button>
          ) : null}
          <Button onClick={onClose}>{tc("close")}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
