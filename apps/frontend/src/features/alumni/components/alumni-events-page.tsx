"use client";

import type { ColumnDef } from "@tanstack/react-table";
import { Images, Loader2, Pencil, Plus, Send, Trash2, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useRef, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Can, usePermission } from "@/lib/permissions";

import { alumniApi, useAlumniEvents, useAlumniMutation } from "../api";
import type { AlumniEvent, AlumniNotifyResult } from "../schemas";
import { AlumniEventSheet } from "./alumni-event-sheet";

type Channel = "email" | "sms";

export function NotifyDialog({
  event,
  onOpenChange,
}: {
  event: AlumniEvent | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("alumni");
  const [channels, setChannels] = useState<Channel[]>(["email"]);
  const [resend, setResend] = useState(false);
  const [result, setResult] = useState<AlumniNotifyResult | null>(null);
  const notify = useAlumniMutation((id: number) => alumniApi.notify(id, { channels, resend }));
  const toggle = (channel: Channel, on: boolean) =>
    setChannels((prev) =>
      on ? [...new Set([...prev, channel])] : prev.filter((c) => c !== channel),
    );
  const close = (open: boolean) => {
    if (!open) {
      setResult(null);
      setResend(false);
    }
    onOpenChange(open);
  };
  return (
    <Dialog open={event !== null} onOpenChange={close}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t("notify_title", { title: event?.title ?? "" })}</DialogTitle>
          <DialogDescription>{t("notify_description")}</DialogDescription>
        </DialogHeader>
        {result ? (
          <dl className="grid grid-cols-2 gap-2 text-sm" role="status">
            <dt>{t("notify_recipients")}</dt>
            <dd className="text-end font-medium">{result.recipients}</dd>
            <dt>{t("notify_queued")}</dt>
            <dd className="text-end font-medium">{result.queued}</dd>
            <dt>{t("notify_skipped")}</dt>
            <dd className="text-end font-medium">{result.skipped}</dd>
            <dt>{t("notify_duplicates")}</dt>
            <dd className="text-end font-medium">{result.duplicates}</dd>
            <dt>{t("notify_failed")}</dt>
            <dd className="text-end font-medium">{result.failed}</dd>
          </dl>
        ) : (
          <div className="space-y-3">
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">{t("channels")}</legend>
              {(["email", "sms"] as const).map((channel) => (
                <div key={channel} className="flex items-center gap-2">
                  <Checkbox
                    id={`notify-${channel}`}
                    checked={channels.includes(channel)}
                    onCheckedChange={(on) => toggle(channel, on === true)}
                  />
                  <Label htmlFor={`notify-${channel}`} className="font-normal">
                    {t(`channel_${channel}`)}
                  </Label>
                </div>
              ))}
            </fieldset>
            {event && event.notification_round > 0 ? (
              <div className="flex items-center justify-between gap-3 rounded-md border p-3">
                <div>
                  <Label htmlFor="notify-resend">{t("resend")}</Label>
                  <p className="text-xs text-muted-foreground">{t("resend_hint")}</p>
                </div>
                <Switch id="notify-resend" checked={resend} onCheckedChange={setResend} />
              </div>
            ) : null}
            <p className="text-xs text-muted-foreground">{t("notify_settings_hint")}</p>
          </div>
        )}
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => close(false)}>
            {t("close")}
          </Button>
          {result ? null : (
            <Button
              disabled={!event || channels.length === 0 || notify.isPending}
              onClick={() =>
                event &&
                notify.mutate(event.id, {
                  onSuccess: (r) => {
                    setResult(r);
                    toast.success(t("notified", { count: r.queued }));
                  },
                })
              }
            >
              {notify.isPending ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <Send aria-hidden />
              )}
              {t("send")}
            </Button>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function PhotosDialog({
  event,
  onOpenChange,
}: {
  event: AlumniEvent | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("alumni");
  const canEdit = usePermission("alumni_event", "edit");
  const inputRef = useRef<HTMLInputElement>(null);
  const [caption, setCaption] = useState("");
  const add = useAlumniMutation((file: File) => alumniApi.addPhoto(event?.id ?? 0, file, caption));
  const remove = useAlumniMutation((photoId: number) =>
    alumniApi.removeEventPhoto(event?.id ?? 0, photoId),
  );
  const current = remove.data ?? add.data ?? event;
  const photos = current?.id === event?.id ? (current?.photos ?? []) : (event?.photos ?? []);
  return (
    <Dialog
      open={event !== null}
      onOpenChange={(open) => {
        if (!open) {
          add.reset();
          remove.reset();
        }
        onOpenChange(open);
      }}
    >
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t("photos_title", { title: event?.title ?? "" })}</DialogTitle>
          <DialogDescription>{t("photos_description")}</DialogDescription>
        </DialogHeader>
        {photos.length === 0 ? (
          <EmptyState icon={Images} title={t("no_photos")} />
        ) : (
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            {photos.map((p) => (
              <li key={p.id} className="space-y-1">
                {/* eslint-disable-next-line @next/next/no-img-element -- signed private URL */}
                <img
                  src={p.url}
                  alt={p.caption ?? ""}
                  className="aspect-video w-full rounded-md border object-cover"
                />
                <div className="flex items-center justify-between gap-1 text-xs">
                  <span className="truncate">{p.caption}</span>
                  {canEdit ? (
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label={t("remove_photo")}
                      disabled={remove.isPending}
                      onClick={() => remove.mutate(p.id)}
                    >
                      <Trash2 aria-hidden />
                    </Button>
                  ) : null}
                </div>
              </li>
            ))}
          </ul>
        )}
        {canEdit ? (
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div className="flex-1 space-y-1">
              <Label htmlFor="photo-caption">{t("caption")}</Label>
              <Input
                id="photo-caption"
                maxLength={200}
                value={caption}
                onChange={(e) => setCaption(e.target.value)}
              />
            </div>
            <input
              ref={inputRef}
              type="file"
              accept="image/png,image/jpeg,image/webp,image/gif"
              className="sr-only"
              aria-label={t("add_photo")}
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file)
                  add.mutate(file, {
                    onSuccess: () => {
                      setCaption("");
                      toast.success(t("photo_added"));
                    },
                  });
                e.target.value = "";
              }}
            />
            <Button
              type="button"
              disabled={add.isPending}
              onClick={() => inputRef.current?.click()}
            >
              {add.isPending ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <Upload aria-hidden />
              )}
              {t("add_photo")}
            </Button>
          </div>
        ) : null}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            {t("close")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function AlumniEventsPage() {
  const t = useTranslations("alumni");
  const table = useDataTableState({ defaultSort: "-event_date" });
  const [when, setWhen] = useState<"all" | "upcoming" | "past">("all");
  const query = useAlumniEvents({ ...table.params, when: when === "all" ? undefined : when });
  const canEdit = usePermission("alumni_event", "edit");
  const canDelete = usePermission("alumni_event", "delete");
  const [editing, setEditing] = useState<AlumniEvent | null>(null);
  const [open, setOpen] = useState(false);
  const [photos, setPhotos] = useState<AlumniEvent | null>(null);
  const [notifying, setNotifying] = useState<AlumniEvent | null>(null);
  const [deleting, setDeleting] = useState<AlumniEvent | null>(null);
  const remove = useAlumniMutation((id: number) => alumniApi.deleteEvent(id));

  const columns = useMemo<ColumnDef<AlumniEvent>[]>(
    () => [
      { accessorKey: "title", header: t("event_title"), enableSorting: true, enableHiding: false },
      {
        accessorKey: "event_date",
        header: t("event_date"),
        enableSorting: true,
        cell: ({ row }) => (
          <span>
            <DateText value={row.original.event_date} />
            {row.original.end_date && row.original.end_date !== row.original.event_date ? (
              <>
                {" – "}
                <DateText value={row.original.end_date} />
              </>
            ) : null}
          </span>
        ),
      },
      { accessorKey: "venue", header: t("venue") },
      {
        id: "audience",
        header: t("audience"),
        meta: {
          csv: (row) =>
            row.audience === "all"
              ? t("all_alumni")
              : [row.pass_out_year, row.class_name].filter(Boolean).join(" / "),
        },
        cell: ({ row }) =>
          row.original.audience === "all"
            ? t("all_alumni")
            : [row.original.pass_out_year, row.original.class_name].filter(Boolean).join(" / "),
      },
      {
        id: "photos",
        header: t("photos"),
        cell: ({ row }) => row.original.photos.length,
      },
      {
        accessorKey: "notified_at",
        header: t("notified_at"),
        cell: ({ row }) =>
          row.original.notified_at ? <DateText value={row.original.notified_at} withTime /> : "-",
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row) => (row.is_active ? t("active") : t("inactive")) },
        cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="alumni_event:view">
      <PageHeader
        title={t("events_title")}
        description={t("events_description")}
        actions={
          <Can perm="alumni_event:add">
            <Button
              onClick={() => {
                setEditing(null);
                setOpen(true);
              }}
            >
              <Plus aria-hidden />
              {t("add_event")}
            </Button>
          </Can>
        }
      />
      <DataTable
        label={t("events_title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName="alumni-events"
        toolbar={
          <Select
            value={when}
            onValueChange={(v) => {
              setWhen(v as "all" | "upcoming" | "past");
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-36" aria-label={t("when")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all_events")}</SelectItem>
              <SelectItem value="upcoming">{t("upcoming")}</SelectItem>
              <SelectItem value="past">{t("past")}</SelectItem>
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("edit"),
                icon: Pencil,
                hidden: !canEdit,
                onSelect: () => {
                  setEditing(row);
                  setOpen(true);
                },
              },
              { label: t("photos"), icon: Images, onSelect: () => setPhotos(row) },
              {
                label: t("notify"),
                icon: Send,
                hidden: !canEdit || !row.is_active,
                onSelect: () => setNotifying(row),
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <AlumniEventSheet event={editing} open={open} onOpenChange={setOpen} />
      <PhotosDialog event={photos} onOpenChange={(o) => !o && setPhotos(null)} />
      <NotifyDialog event={notifying} onOpenChange={(o) => !o && setNotifying(null)} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(value) => !value && setDeleting(null)}
        title={t("delete_event_title", { title: deleting?.title ?? "" })}
        description={t("delete_event_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("event_deleted"));
              setDeleting(null);
            },
            onError: () => setDeleting(null),
          })
        }
      />
    </RequirePermission>
  );
}
