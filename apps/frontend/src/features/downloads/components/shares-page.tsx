"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Copy, Download, ExternalLink, Eye, Link2, Link2Off, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { DatePicker } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { FilterSelect, SafeHtml } from "@/features/homework/components/shared";
import { fileSize } from "@/features/portal/utils";
import { isApiError } from "@/lib/api-client";
import { useCan } from "@/lib/permissions";

import { downloadsApi, useDownloadsMutation, useShare, useShares, useSharedWithMe } from "../api";
import type { PublicLink, Share, SharedContent, SharedItem, ShareState } from "../schemas";

const STATE_TONES = { upcoming: "info", active: "success", expired: "neutral" } as const;

export function ShareStateBadge({ state }: { state: ShareState }) {
  const t = useTranslations("downloads.states");
  return <StatusBadge status={state} label={t(state)} tone={STATE_TONES[state]} />;
}

function useToastErrors() {
  const tErrors = useTranslations("errors");
  return (promise: Promise<void>) =>
    void promise.catch((error: unknown) =>
      toast.error(isApiError(error) ? error.message : tErrors("generic")),
    );
}

/** Shared contents with download / open buttons (portal, public page, "shared with me"). */
export function SharedContents({
  contents,
  onDownload,
}: {
  contents: readonly SharedContent[];
  onDownload: (content: SharedContent) => Promise<void>;
}) {
  const t = useTranslations("downloads");
  const run = useToastErrors();
  return (
    <ul className="space-y-1">
      {contents.map((c) => (
        <li
          key={c.id}
          className="flex flex-wrap items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm"
        >
          <span className="min-w-0">
            <span className="font-medium">{c.title}</span>{" "}
            <span className="text-xs text-muted-foreground">
              {c.content_type_name}
              {c.size_bytes ? ` · ${fileSize(c.size_bytes)}` : ""}
            </span>
            {c.description ? (
              <span className="block text-xs whitespace-pre-line text-muted-foreground">
                {c.description}
              </span>
            ) : null}
          </span>
          {c.kind === "link" && c.external_url ? (
            <Button asChild variant="outline" size="sm">
              <a href={c.external_url} target="_blank" rel="noopener noreferrer nofollow">
                <ExternalLink aria-hidden />
                {t("open_link")}
              </a>
            </Button>
          ) : (
            <Button variant="outline" size="sm" onClick={() => run(onDownload(c))}>
              <Download aria-hidden />
              {t("download")}
            </Button>
          )}
        </li>
      ))}
    </ul>
  );
}

function PublicLinkDialog({
  share,
  onOpenChange,
}: {
  share: Share | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("downloads");
  const inWeek = new Date(Date.now() + 7 * 86_400_000).toISOString().slice(0, 10);
  const [expires, setExpires] = useState<string>(inWeek);
  const [link, setLink] = useState<PublicLink | null>(null);
  const create = useDownloadsMutation(({ id, at }: { id: number; at: string }) =>
    downloadsApi.createPublicLink(id, at),
  );
  const revoke = useDownloadsMutation((id: number) => downloadsApi.revokePublicLink(id));
  const close = (open: boolean) => {
    if (!open) setLink(null);
    onOpenChange(open);
  };
  return (
    <Dialog open={share !== null} onOpenChange={close}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{t("public_link")}</DialogTitle>
          <DialogDescription>{t("public_link_description")}</DialogDescription>
        </DialogHeader>
        {link ? (
          <div className="space-y-2">
            <p className="text-sm">{t("public_link_once")}</p>
            <div className="flex gap-2">
              <Input readOnly value={link.url} dir="ltr" aria-label={t("public_link")} />
              <Button
                variant="outline"
                size="icon"
                aria-label={t("copy_link")}
                onClick={() =>
                  void navigator.clipboard
                    ?.writeText(link.url)
                    .then(() => toast.success(t("link_copied")))
                }
              >
                <Copy aria-hidden />
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">
              {t("expires_at")} <DateText value={link.expires_at} withTime />
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {share?.public_link_active && share.public_expires_at ? (
              <p className="text-sm">
                {t("public_link_active_until")}{" "}
                <DateText value={share.public_expires_at} withTime />
              </p>
            ) : null}
            <div className="space-y-1">
              <label htmlFor="public-link-expiry" className="text-sm font-medium">
                {t("link_expires_on")}
              </label>
              <DatePicker
                id="public-link-expiry"
                value={expires}
                onChange={(v) => setExpires(v ?? inWeek)}
                clearable={false}
              />
              <p className="text-xs text-muted-foreground">{t("link_expiry_hint")}</p>
            </div>
          </div>
        )}
        <DialogFooter>
          {share?.public_link_active && !link ? (
            <Button
              variant="outline"
              disabled={revoke.isPending}
              onClick={() =>
                revoke.mutate(share.id, {
                  onSuccess: () => {
                    toast.success(t("link_revoked"));
                    close(false);
                  },
                })
              }
            >
              <Link2Off aria-hidden />
              {t("revoke_link")}
            </Button>
          ) : null}
          {!link ? (
            <Button
              disabled={create.isPending || !share}
              onClick={() =>
                share &&
                create.mutate(
                  // End of the chosen day in the user's timezone.
                  { id: share.id, at: new Date(`${expires}T23:59:59`).toISOString() },
                  { onSuccess: setLink },
                )
              }
            >
              <Link2 aria-hidden />
              {share?.public_link_active ? t("regenerate_link") : t("create_link")}
            </Button>
          ) : null}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ShareDetailSheet({
  shareId,
  onOpenChange,
}: {
  shareId: number | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("downloads");
  const query = useShare(shareId);
  const share = query.data;
  const run = useToastErrors();
  return (
    <Sheet open={shareId !== null} onOpenChange={onOpenChange}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader>
          <SheetTitle>{share?.title ?? t("share")}</SheetTitle>
          {share ? (
            <SheetDescription>
              <DateText value={share.share_date} />
              {share.valid_until ? (
                <>
                  {" – "}
                  <DateText value={share.valid_until} />
                </>
              ) : null}
            </SheetDescription>
          ) : null}
        </SheetHeader>
        <div className="space-y-4 px-4 pb-6">
          {query.isPending ? (
            <Skeleton className="h-40 w-full" />
          ) : query.isError ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : share ? (
            <>
              <ShareStateBadge state={share.state} />
              <SafeHtml html={share.description} />
              <section className="space-y-1">
                <h3 className="text-sm font-medium">{t("audiences")}</h3>
                <ul className="flex flex-wrap gap-1">
                  {share.audiences.map((a, i) => (
                    <li key={i}>
                      <Badge variant="secondary">
                        {a.kind === "all_students" || a.kind === "all_parents"
                          ? t(`audience.${a.kind}`)
                          : `${t(`audience.${a.kind}`)}: ${a.label}`}
                      </Badge>
                    </li>
                  ))}
                </ul>
              </section>
              <section className="space-y-1">
                <h3 className="text-sm font-medium">{t("contents")}</h3>
                <ul className="space-y-1">
                  {share.contents.map((c) => (
                    <li
                      key={c.id}
                      className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm"
                    >
                      <span>
                        {c.title}{" "}
                        <span className="text-xs text-muted-foreground">{c.content_type.name}</span>
                      </span>
                      {c.kind === "link" && c.external_url ? (
                        <Button asChild variant="ghost" size="sm">
                          <a href={c.external_url} target="_blank" rel="noopener noreferrer">
                            <ExternalLink aria-hidden />
                            {t("open_link")}
                          </a>
                        </Button>
                      ) : (
                        <Button
                          variant="ghost"
                          size="sm"
                          onClick={() => run(downloadsApi.downloadShared(share.id, c))}
                        >
                          <Download aria-hidden />
                          {t("download")}
                        </Button>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            </>
          ) : null}
        </div>
      </SheetContent>
    </Sheet>
  );
}

function ShareListTab() {
  const t = useTranslations("downloads");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-share_date" });
  const [state, setState] = useState<ShareState | undefined>();
  const query = useShares({ ...table.params, state });
  const [viewing, setViewing] = useState<number | null>(null);
  const [linking, setLinking] = useState<Share | null>(null);
  const [deleting, setDeleting] = useState<Share | null>(null);
  const remove = useDownloadsMutation((id: number) => downloadsApi.deleteShare(id));

  const columns = useMemo<ColumnDef<Share>[]>(
    () => [
      {
        accessorKey: "title",
        header: t("title"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <button
            type="button"
            className="text-start font-medium hover:underline"
            onClick={() => setViewing(row.original.id)}
          >
            {row.original.title}
          </button>
        ),
      },
      {
        id: "contents",
        header: t("contents"),
        accessorFn: (row) => row.contents.map((c) => c.title).join(", "),
        cell: ({ row }) => (
          <span className="line-clamp-2 text-sm">
            {row.original.contents.map((c) => c.title).join(", ")}
          </span>
        ),
      },
      {
        id: "audiences",
        header: t("audiences"),
        accessorFn: (row) =>
          row.audiences
            .map((a) => (a.kind === "all_students" || a.kind === "all_parents" ? a.kind : a.label))
            .join(", "),
        cell: ({ row }) => (
          <span className="line-clamp-2 text-sm">
            {row.original.audiences
              .map((a) =>
                a.kind === "all_students" || a.kind === "all_parents"
                  ? t(`audience.${a.kind}`)
                  : a.label,
              )
              .join(", ")}
          </span>
        ),
      },
      {
        accessorKey: "share_date",
        header: t("share_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.share_date} />,
      },
      {
        accessorKey: "valid_until",
        header: t("valid_until"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.valid_until ? <DateText value={row.original.valid_until} /> : "—",
      },
      {
        accessorKey: "state",
        header: t("status"),
        meta: { csv: (row: Share) => t(`states.${row.state}`) },
        cell: ({ row }) => (
          <span className="flex items-center gap-1">
            <ShareStateBadge state={row.original.state} />
            {row.original.public_link_active ? (
              <Link2 className="size-4 text-muted-foreground" aria-label={t("public_link")} />
            ) : null}
          </span>
        ),
      },
    ],
    [t],
  );

  return (
    <>
      <DataTable
        label={t("content_share_list")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="content-shares"
        toolbar={
          <FilterSelect
            label={t("status")}
            allLabel={t("all_statuses")}
            value={state}
            onChange={(v) => {
              setState(v as ShareState | undefined);
              table.resetPage();
            }}
            options={(["active", "upcoming", "expired"] as const).map((s) => ({
              value: s,
              label: t(`states.${s}`),
            }))}
          />
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("view"), icon: Eye, onSelect: () => setViewing(row.id) },
              {
                label: t("public_link"),
                icon: Link2,
                onSelect: () => setLinking(row),
                hidden: !can("content:add"),
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("content_share:delete"),
              },
            ]}
          />
        )}
      />
      <ShareDetailSheet shareId={viewing} onOpenChange={(o) => !o && setViewing(null)} />
      <PublicLinkDialog share={linking} onOpenChange={(o) => !o && setLinking(null)} />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(o) => !o && setDeleting(null)}
          title={t("delete_share_title", { name: deleting.title })}
          description={t("delete_share_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </>
  );
}

export function SharedItemCard({
  item,
  onDownload,
}: {
  item: SharedItem;
  onDownload: (content: SharedContent) => Promise<void>;
}) {
  const t = useTranslations("downloads");
  return (
    <Card className="gap-2 py-4">
      <CardContent className="space-y-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-medium">{item.title}</p>
          <span className="text-xs text-muted-foreground">
            {t("shared_on")} <DateText value={item.share_date} />
            {item.valid_until ? (
              <>
                {" · "}
                {t("until")} <DateText value={item.valid_until} />
              </>
            ) : null}
          </span>
        </div>
        <SafeHtml html={item.description} />
        <SharedContents contents={item.contents} onDownload={onDownload} />
      </CardContent>
    </Card>
  );
}

function SharedWithMeTab() {
  const t = useTranslations("downloads");
  const [page, setPage] = useState(1);
  const query = useSharedWithMe({ page, size: 20 });
  if (query.isPending) return <Skeleton className="h-40 w-full" />;
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.items.length === 0)
    return <EmptyState title={t("nothing_shared")} description={t("nothing_shared_hint")} />;
  return (
    <div className="space-y-3">
      {query.data.items.map((item) => (
        <SharedItemCard
          key={item.id}
          item={item}
          onDownload={(c) => downloadsApi.downloadSharedWithMe(item.id, c)}
        />
      ))}
      {query.data.total > page * 20 ? (
        <Button variant="outline" onClick={() => setPage(page + 1)}>
          {t("more")}
        </Button>
      ) : null}
    </div>
  );
}

export function SharesPage() {
  const t = useTranslations("downloads");
  const can = useCan();
  const canList = can("content_share:view");
  return (
    <div>
      <PageHeader title={t("content_share_list")} description={t("share_list_description")} />
      <Tabs defaultValue={canList ? "all" : "mine"} className="space-y-4">
        <TabsList>
          {canList ? <TabsTrigger value="all">{t("all_shares")}</TabsTrigger> : null}
          <TabsTrigger value="mine">{t("shared_with_me")}</TabsTrigger>
        </TabsList>
        {canList ? (
          <TabsContent value="all">
            <ShareListTab />
          </TabsContent>
        ) : null}
        <TabsContent value="mine">
          <SharedWithMeTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}
