"use client";

import { Download, Paperclip, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { usePermission } from "@/lib/permissions";

import {
  hrApi,
  openSignedUrl,
  useStaffDocuments,
  useStaffMutation,
  useStaffTimeline,
} from "../api";
import type { StaffDocument, TimelineEntry } from "../schemas";

function ListSkeleton() {
  return (
    <div className="space-y-2">
      <Skeleton className="h-12 w-full" />
      <Skeleton className="h-12 w-full" />
    </div>
  );
}

export function StaffDocumentsTab({ staffId }: { staffId: number }) {
  const t = useTranslations("hr");
  const query = useStaffDocuments(staffId);
  const canEdit = usePermission("staff", "edit");
  const [title, setTitle] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [deleting, setDeleting] = useState<StaffDocument | null>(null);
  const add = useStaffMutation((args: { title: string; file: File }) =>
    hrApi.addDocument(staffId, args.title, args.file),
  );
  const remove = useStaffMutation((docId: number) => hrApi.deleteDocument(staffId, docId));

  return (
    <div className="space-y-4">
      {canEdit ? (
        <Card>
          <CardContent className="flex flex-col gap-3 pt-6 sm:flex-row sm:items-end">
            <div className="flex-1 space-y-1">
              <Label htmlFor="doc-title">{t("document_title")}</Label>
              <Input
                id="doc-title"
                value={title}
                maxLength={150}
                onChange={(e) => setTitle(e.target.value)}
              />
            </div>
            <div className="flex-1 space-y-1">
              <Label htmlFor="doc-file">{t("file")}</Label>
              <Input
                id="doc-file"
                ref={inputRef}
                type="file"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </div>
            <Button
              disabled={!title.trim() || !file || add.isPending}
              onClick={() =>
                file &&
                add.mutate(
                  { title: title.trim(), file },
                  {
                    onSuccess: () => {
                      toast.success(t("document_uploaded"));
                      setTitle("");
                      setFile(null);
                      if (inputRef.current) inputRef.current.value = "";
                    },
                  },
                )
              }
            >
              <Plus className="size-4" aria-hidden />
              {t("upload")}
            </Button>
          </CardContent>
        </Card>
      ) : null}
      {query.isPending ? (
        <ListSkeleton />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.length === 0 ? (
        <EmptyState title={t("no_documents")} icon={Paperclip} />
      ) : (
        <ul className="divide-y rounded-md border">
          {query.data.map((doc) => (
            <li key={doc.id} className="flex items-center justify-between gap-2 p-3">
              <div className="min-w-0">
                <p className="truncate font-medium">{doc.title}</p>
                <p className="truncate text-xs text-muted-foreground">
                  {doc.original_name} · <DateText value={doc.created_at} />
                </p>
              </div>
              <div className="flex gap-1">
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label={t("download")}
                  onClick={() => void openSignedUrl(() => hrApi.documentUrl(staffId, doc.id))}
                >
                  <Download className="size-4" aria-hidden />
                </Button>
                {canEdit ? (
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={t("delete")}
                    onClick={() => setDeleting(doc)}
                  >
                    <Trash2 className="size-4" aria-hidden />
                  </Button>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_title", { name: deleting?.title ?? "" })}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("deleted"));
              setDeleting(null);
            },
          })
        }
      />
    </div>
  );
}

export function StaffTimelineTab({ staffId }: { staffId: number }) {
  const t = useTranslations("hr");
  const query = useStaffTimeline(staffId);
  const canAdd = usePermission("staff_timeline", "add");
  const canDelete = usePermission("staff_timeline", "delete");
  const [draft, setDraft] = useState({
    title: "",
    entry_date: "",
    description: "",
    visible_to_staff: false,
  });
  const [file, setFile] = useState<File | null>(null);
  const [deleting, setDeleting] = useState<TimelineEntry | null>(null);
  const add = useStaffMutation(() => hrApi.addTimeline(staffId, draft, file));
  const remove = useStaffMutation((entryId: number) => hrApi.deleteTimeline(staffId, entryId));

  return (
    <div className="space-y-4">
      {canAdd ? (
        <Card>
          <CardContent className="grid gap-3 pt-6 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="tl-title">{t("title")}</Label>
              <Input
                id="tl-title"
                value={draft.title}
                maxLength={200}
                onChange={(e) => setDraft({ ...draft, title: e.target.value })}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="tl-date">{t("date")}</Label>
              <Input
                id="tl-date"
                type="date"
                value={draft.entry_date}
                onChange={(e) => setDraft({ ...draft, entry_date: e.target.value })}
              />
            </div>
            <div className="space-y-1 sm:col-span-2">
              <Label htmlFor="tl-desc">{t("description")}</Label>
              <Textarea
                id="tl-desc"
                value={draft.description}
                maxLength={5000}
                onChange={(e) => setDraft({ ...draft, description: e.target.value })}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="tl-file">{t("attachment")}</Label>
              <Input
                id="tl-file"
                type="file"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </div>
            <div className="flex items-center gap-2 pt-6">
              <Checkbox
                id="tl-visible"
                checked={draft.visible_to_staff}
                onCheckedChange={(v) => setDraft({ ...draft, visible_to_staff: v === true })}
              />
              <Label htmlFor="tl-visible">{t("visible_to_staff")}</Label>
            </div>
            <div className="sm:col-span-2">
              <Button
                disabled={!draft.title.trim() || !draft.entry_date || add.isPending}
                onClick={() =>
                  add.mutate(undefined, {
                    onSuccess: () => {
                      toast.success(t("saved"));
                      setDraft({
                        title: "",
                        entry_date: "",
                        description: "",
                        visible_to_staff: false,
                      });
                      setFile(null);
                    },
                  })
                }
              >
                <Plus className="size-4" aria-hidden />
                {t("add_timeline_entry")}
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : null}
      {query.isPending ? (
        <ListSkeleton />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.length === 0 ? (
        <EmptyState title={t("no_timeline")} />
      ) : (
        <ol className="space-y-3 border-s ps-4">
          {query.data.map((entry) => (
            <li key={entry.id} className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm text-muted-foreground">
                  <DateText value={entry.entry_date} />
                </span>
                <span className="font-medium">{entry.title}</span>
                {entry.visible_to_staff ? (
                  <Badge variant="outline">{t("visible_to_staff")}</Badge>
                ) : null}
                {entry.file_id ? (
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={t("download")}
                    onClick={() =>
                      void openSignedUrl(() => hrApi.timelineFileUrl(staffId, entry.id))
                    }
                  >
                    <Download className="size-4" aria-hidden />
                  </Button>
                ) : null}
                {canDelete ? (
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={t("delete")}
                    onClick={() => setDeleting(entry)}
                  >
                    <Trash2 className="size-4" aria-hidden />
                  </Button>
                ) : null}
              </div>
              {entry.description ? (
                <p className="text-sm whitespace-pre-line">{entry.description}</p>
              ) : null}
            </li>
          ))}
        </ol>
      )}
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_title", { name: deleting?.title ?? "" })}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("deleted"));
              setDeleting(null);
            },
          })
        }
      />
    </div>
  );
}
