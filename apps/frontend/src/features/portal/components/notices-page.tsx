"use client";

import { ArrowLeft, ChevronRight, Megaphone, Paperclip, Search } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useDebouncedValue } from "@/lib/use-debounced-value";

import { useMarkNoticeRead, usePortalNotice, usePortalNotices } from "../api";
import type { Notice } from "../schemas";
import { fileSize } from "../utils";
import {
  FeatureDisabled,
  PortalErrorState,
  SectionSkeleton,
  usePortalFeature,
} from "./portal-section";
import { SimplePager } from "./shared";

const PAGE_SIZE = 10;

function NoticeList() {
  const t = useTranslations("portal.notices");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const q = useDebouncedValue(search, 300);
  const query = usePortalNotices({ page, size: PAGE_SIZE, q: q || undefined });

  return (
    <div className="space-y-4">
      <div className="relative max-w-sm">
        <Search
          className="pointer-events-none absolute start-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          aria-hidden
        />
        <Input
          type="search"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setPage(1);
          }}
          placeholder={t("search")}
          aria-label={t("search")}
          className="ps-8"
        />
      </div>
      {query.isPending ? (
        <SectionSkeleton />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState icon={Megaphone} title={q ? t("no_match") : t("empty")} />
      ) : (
        <>
          <ul className="space-y-3">
            {query.data.items.map((notice) => (
              <li key={notice.id}>
                <Link
                  href={`/portal/notices/${notice.id}`}
                  className="block rounded-xl focus-visible:ring-2 focus-visible:outline-none"
                >
                  <Card className="gap-1 py-4 transition-colors hover:bg-muted/50">
                    <CardContent className="flex items-center justify-between gap-3">
                      <div className="min-w-0 space-y-1">
                        <p className="flex items-center gap-2 font-medium">
                          <span className="truncate">{notice.title}</span>
                          {notice.is_read === false ? (
                            <Badge variant="secondary">{t("new")}</Badge>
                          ) : null}
                        </p>
                        <p className="flex items-center gap-2 text-xs text-muted-foreground">
                          <DateText value={notice.publish_date} />
                          {notice.attachments.length > 0 ? (
                            <span className="flex items-center gap-1">
                              <Paperclip className="size-3" aria-hidden />
                              {notice.attachments.length}
                            </span>
                          ) : null}
                        </p>
                      </div>
                      <ChevronRight
                        className="size-4 shrink-0 text-muted-foreground rtl:rotate-180"
                        aria-hidden
                      />
                    </CardContent>
                  </Card>
                </Link>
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

export function PortalNoticesPage() {
  const t = useTranslations("portal");
  const enabled = usePortalFeature("notice_board", "communicate");
  if (enabled === undefined) return <SectionSkeleton />;
  if (!enabled) return <FeatureDisabled title={t("nav.notices")} />;
  return (
    <div className="space-y-4">
      <PageHeader title={t("nav.notices")} description={t("notices.description")} />
      <NoticeList />
    </div>
  );
}

function NoticeDetail({ notice }: { notice: Notice }) {
  const t = useTranslations("portal.notices");
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-xl">{notice.title}</CardTitle>
        <p className="text-sm text-muted-foreground">
          <DateText value={notice.publish_date} />
          {notice.created_by_name ? ` · ${notice.created_by_name}` : null}
        </p>
      </CardHeader>
      <CardContent className="space-y-6">
        {/* body_html is sanitised server-side with an allowlist (communications module). */}
        <div
          className="prose prose-sm dark:prose-invert max-w-none [&_a]:underline [&_ol]:list-decimal [&_ol]:ps-5 [&_p]:my-2 [&_ul]:list-disc [&_ul]:ps-5"
          dangerouslySetInnerHTML={{ __html: notice.body_html }}
        />
        {notice.attachments.length > 0 ? (
          <section aria-label={t("attachments")} className="space-y-2">
            <h2 className="text-sm font-medium">{t("attachments")}</h2>
            <ul className="space-y-2">
              {notice.attachments.map((file) => (
                <li key={file.file_id}>
                  <a
                    href={file.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="flex items-center gap-2 rounded-md border px-3 py-2 text-sm hover:bg-muted"
                  >
                    <Paperclip className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                    <span className="truncate">{file.name}</span>
                    <span className="ms-auto shrink-0 text-xs text-muted-foreground">
                      {fileSize(file.size_bytes)}
                    </span>
                  </a>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </CardContent>
    </Card>
  );
}

function NoticeContent({ noticeId }: { noticeId: number }) {
  const query = usePortalNotice(noticeId);
  const markRead = useMarkNoticeRead();
  const marked = useRef(false);

  useEffect(() => {
    if (query.data && query.data.is_read === false && !marked.current) {
      marked.current = true;
      markRead.mutate(noticeId);
    }
  }, [query.data, noticeId, markRead]);

  if (query.isPending) return <SectionSkeleton rows={3} />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  return <NoticeDetail notice={query.data} />;
}

export function PortalNoticeDetailPage({ noticeId }: { noticeId: number }) {
  const t = useTranslations("portal");
  const enabled = usePortalFeature("notice_board", "communicate");
  if (enabled === undefined) return <SectionSkeleton />;
  if (!enabled) return <FeatureDisabled title={t("nav.notices")} />;
  return (
    <div className="space-y-4">
      <Button asChild variant="ghost" size="sm">
        <Link href="/portal/notices">
          <ArrowLeft className="rtl:rotate-180" aria-hidden />
          {t("notices.back")}
        </Link>
      </Button>
      <NoticeContent noticeId={noticeId} />
    </div>
  );
}
