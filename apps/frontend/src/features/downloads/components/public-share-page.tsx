"use client";

import { LinkIcon } from "lucide-react";
import { useTranslations } from "next-intl";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { SafeHtml } from "@/features/homework/components/shared";

import { downloadsApi, usePublicShare } from "../api";
import { SharedContents } from "./shares-page";

/** Anonymous view of a public share link (`/share/<token>`). */
export function PublicSharePage({ token }: { token: string }) {
  const t = useTranslations("downloads.public");
  const query = usePublicShare(token);
  if (query.isPending) return <Skeleton className="h-64 w-full max-w-2xl" />;
  if (query.isError || !query.data)
    return (
      <div className="w-full max-w-2xl">
        <EmptyState
          icon={LinkIcon}
          title={t("invalid_title")}
          description={t("invalid_description")}
        />
      </div>
    );
  const share = query.data;
  return (
    <Card className="w-full max-w-2xl">
      <CardHeader>
        <CardTitle className="text-xl">{share.title}</CardTitle>
        <p className="text-sm text-muted-foreground">
          {t("shared_on")} <DateText value={share.share_date} /> · {t("link_expires")}{" "}
          <DateText value={share.expires_at} withTime />
        </p>
      </CardHeader>
      <CardContent className="space-y-4">
        <SafeHtml html={share.description} />
        <SharedContents
          contents={share.contents}
          onDownload={(c) => downloadsApi.publicDownload(token, c)}
        />
      </CardContent>
    </Card>
  );
}
