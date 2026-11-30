"use client";

import { Bell, CheckCheck } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { cn } from "@/lib/utils";

import {
  useMarkAllNotificationsRead,
  useMarkNotificationRead,
  usePortalNotifications,
} from "../api";
import type { PortalNotification } from "../schemas";
import { PortalErrorState, SectionSkeleton } from "./portal-section";
import { SimplePager } from "./shared";

const PAGE_SIZE = 15;

/** Only in-app paths are followed (a notification link is data, not a redirect target). */
function internalLink(link: string | null): string | null {
  return link && link.startsWith("/") && !link.startsWith("//") ? link : null;
}

function NotificationItem({ item }: { item: PortalNotification }) {
  const t = useTranslations("portal.notifications");
  const router = useRouter();
  const markRead = useMarkNotificationRead();
  const unread = item.read_at === null;
  const link = internalLink(item.link);

  const open = () => {
    if (unread) markRead.mutate(item.id);
    if (link) router.push(link);
  };

  return (
    <Card className={cn("py-4", unread && "border-primary/40 bg-primary/5")}>
      <CardContent className="flex items-start justify-between gap-3">
        <div className="min-w-0 space-y-1">
          <p className="flex items-center gap-2 font-medium">
            {unread ? (
              <span className="size-2 shrink-0 rounded-full bg-primary" aria-label={t("unread")} />
            ) : null}
            <span className="break-words">{item.title}</span>
          </p>
          {item.body ? (
            <p className="text-sm whitespace-pre-line text-muted-foreground">{item.body}</p>
          ) : null}
          <p className="text-xs text-muted-foreground">
            <DateText value={item.created_at} withTime />
          </p>
        </div>
        <div className="flex shrink-0 flex-col gap-2 sm:flex-row">
          {link ? (
            <Button variant="outline" size="sm" onClick={open}>
              {t("open")}
            </Button>
          ) : null}
          {unread ? (
            <Button
              variant="ghost"
              size="sm"
              disabled={markRead.isPending}
              onClick={() => markRead.mutate(item.id)}
            >
              {t("mark_read")}
            </Button>
          ) : null}
        </div>
      </CardContent>
    </Card>
  );
}

export function PortalNotificationsPage() {
  const t = useTranslations("portal");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [page, setPage] = useState(1);
  const query = usePortalNotifications({
    page,
    size: PAGE_SIZE,
    unread_only: unreadOnly || undefined,
  });
  const markAll = useMarkAllNotificationsRead();

  return (
    <div className="space-y-4">
      <PageHeader
        title={t("nav.notifications")}
        description={t("notifications.description")}
        actions={
          <Button
            variant="outline"
            disabled={markAll.isPending || query.data?.items.every((n) => n.read_at !== null)}
            onClick={() =>
              markAll.mutate(undefined, {
                onSuccess: (result) =>
                  toast.success(t("notifications.marked_all", { count: result.updated })),
              })
            }
          >
            <CheckCheck aria-hidden />
            {t("notifications.mark_all_read")}
          </Button>
        }
      />
      <div className="flex items-center gap-2">
        <Switch
          id="unread-only"
          checked={unreadOnly}
          onCheckedChange={(v) => {
            setUnreadOnly(v);
            setPage(1);
          }}
        />
        <Label htmlFor="unread-only">{t("notifications.unread_only")}</Label>
      </div>
      {query.isPending ? (
        <SectionSkeleton />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState
          icon={Bell}
          title={unreadOnly ? t("notifications.no_unread") : t("notifications.empty")}
        />
      ) : (
        <>
          <ul className="space-y-3">
            {query.data.items.map((item) => (
              <li key={item.id}>
                <NotificationItem item={item} />
              </li>
            ))}
          </ul>
          <SimplePager
            page={page}
            size={PAGE_SIZE}
            total={query.data.total}
            onPageChange={setPage}
          />
        </>
      )}
    </div>
  );
}
