"use client";

import { Megaphone } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";

import { useMarkNoticeRead, useNoticeFeed } from "../api";
import type { Notice } from "../schemas";
import { NoticeReaderDialog } from "./notice-reader";

/** Notices addressed to the current staff user (reader view, marks them read on open). */
export function NoticeFeed({ size = 10, compact = false }: { size?: number; compact?: boolean }) {
  const t = useTranslations("communications");
  const [page, setPage] = useState(1);
  const query = useNoticeFeed({ page, size });
  const markRead = useMarkNoticeRead();
  const [reading, setReading] = useState<Notice | null>(null);

  const open = (notice: Notice) => {
    setReading(notice);
    if (!notice.is_read) markRead.mutate(notice.id);
  };

  if (query.isPending) return <Skeleton className="h-40 w-full" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.items.length === 0)
    return (
      <EmptyState
        icon={Megaphone}
        title={t("no_notices_for_me")}
        className={compact ? "py-6" : undefined}
      />
    );

  const pages = Math.ceil(query.data.total / query.data.size);
  return (
    <div className="space-y-2">
      <ul className="divide-y rounded-md border">
        {query.data.items.map((notice) => (
          <li key={notice.id}>
            <button
              type="button"
              onClick={() => open(notice)}
              className="flex w-full items-start justify-between gap-3 p-3 text-start hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none"
            >
              <div className="min-w-0">
                <p className={notice.is_read ? "truncate" : "truncate font-semibold"}>
                  {notice.title}
                </p>
                <p className="text-xs text-muted-foreground">
                  <DateText value={notice.publish_date} />
                  {notice.created_by_name ? ` · ${notice.created_by_name}` : ""}
                </p>
              </div>
              {!notice.is_read ? <Badge>{t("new")}</Badge> : null}
            </button>
          </li>
        ))}
      </ul>
      {!compact && pages > 1 ? (
        <div className="flex justify-end gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={page <= 1}
            onClick={() => setPage(page - 1)}
          >
            {t("previous")}
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={page >= pages}
            onClick={() => setPage(page + 1)}
          >
            {t("next")}
          </Button>
        </div>
      ) : null}
      <NoticeReaderDialog notice={reading} onOpenChange={(o) => !o && setReading(null)} />
    </div>
  );
}
