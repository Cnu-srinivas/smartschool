"use client";

import { FolderDown, PlayCircle } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { Card, CardContent } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";
import { SimplePager } from "@/features/portal/components/shared";

import { downloadsApi, usePortalShares, usePortalVideos } from "../api";
import type { PortalVideo } from "../schemas";
import { SharedItemCard } from "./shares-page";
import { VideoPlayerDialog, VideoThumb } from "./videos-page";

const PAGE_SIZE = 10;

function SharedTab({ studentId }: { studentId: number }) {
  const t = useTranslations("downloads.portal");
  const [page, setPage] = useState(1);
  const query = usePortalShares(studentId, { page, size: PAGE_SIZE });
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.items.length === 0)
    return <EmptyState icon={FolderDown} title={t("empty")} description={t("empty_hint")} />;
  return (
    <div className="space-y-3">
      {query.data.items.map((item) => (
        <SharedItemCard
          key={item.id}
          item={item}
          onDownload={(c) => downloadsApi.portalDownload(studentId, item.id, c)}
        />
      ))}
      <SimplePager page={page} size={PAGE_SIZE} total={query.data.total} onPageChange={setPage} />
    </div>
  );
}

function VideosTab({ studentId }: { studentId: number }) {
  const t = useTranslations("downloads.portal");
  const [page, setPage] = useState(1);
  const [playing, setPlaying] = useState<PortalVideo | null>(null);
  const query = usePortalVideos(studentId, { page, size: PAGE_SIZE });
  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.items.length === 0)
    return (
      <EmptyState icon={PlayCircle} title={t("no_videos")} description={t("no_videos_hint")} />
    );
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-2">
        {query.data.items.map((video) => (
          <Card key={video.id} className="gap-2 py-3">
            <CardContent>
              <button
                type="button"
                className="flex w-full items-center gap-3 text-start"
                onClick={() => setPlaying(video)}
              >
                <VideoThumb url={video.thumbnail_url} title={video.title} />
                <span className="min-w-0">
                  <span className="block font-medium hover:underline">{video.title}</span>
                  <span className="text-xs text-muted-foreground">
                    <DateText value={video.created_at} />
                  </span>
                </span>
              </button>
            </CardContent>
          </Card>
        ))}
      </div>
      <SimplePager page={page} size={PAGE_SIZE} total={query.data.total} onPageChange={setPage} />
      <VideoPlayerDialog video={playing} onOpenChange={(o) => !o && setPlaying(null)} />
    </div>
  );
}

export function PortalDownloadsPage() {
  const t = useTranslations("downloads.portal");
  const tPortal = useTranslations("portal");
  return (
    <PortalSection
      title={tPortal("nav.downloads")}
      description={t("description")}
      feature="download_center"
      module="download_center"
    >
      {(studentId) => (
        <Tabs defaultValue="content">
          <TabsList>
            <TabsTrigger value="content">{t("tab_content")}</TabsTrigger>
            <TabsTrigger value="videos">{t("tab_videos")}</TabsTrigger>
          </TabsList>
          <TabsContent value="content" className="pt-3">
            <SharedTab studentId={studentId} />
          </TabsContent>
          <TabsContent value="videos" className="pt-3">
            <VideosTab studentId={studentId} />
          </TabsContent>
        </Tabs>
      )}
    </PortalSection>
  );
}
