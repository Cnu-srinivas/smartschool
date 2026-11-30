"use client";

import { Paperclip } from "lucide-react";
import { useTranslations } from "next-intl";

import { DateText } from "@/components/date-text";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

import type { Notice } from "../schemas";

/** Renders a notice. `body_html` is sanitised by the backend allowlist before storage. */
export function NoticeBody({ notice }: { notice: Notice }) {
  const t = useTranslations("communications");
  return (
    <div className="space-y-4">
      <div
        className="text-sm leading-relaxed [&_a]:text-primary [&_a]:underline [&_ol]:list-decimal [&_ol]:ps-6 [&_p]:my-2 [&_ul]:list-disc [&_ul]:ps-6"
        // body_html is sanitised server-side with an allowlist before it is stored.
        dangerouslySetInnerHTML={{ __html: notice.body_html }}
      />
      {notice.attachments.length > 0 ? (
        <div>
          <p className="mb-1 text-sm font-medium">{t("attachments")}</p>
          <ul className="grid gap-1">
            {notice.attachments.map((a) => (
              <li key={a.file_id}>
                <a
                  href={a.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-sm text-primary underline"
                >
                  <Paperclip className="size-3.5" aria-hidden />
                  {a.name}
                </a>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export function NoticeReaderDialog({
  notice,
  onOpenChange,
}: {
  notice: Notice | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("communications");
  return (
    <Dialog open={notice !== null} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl">
        {notice ? (
          <>
            <DialogHeader>
              <DialogTitle>{notice.title}</DialogTitle>
              <DialogDescription>
                {t("published_on")} <DateText value={notice.publish_date} />
                {notice.created_by_name ? ` · ${notice.created_by_name}` : ""}
              </DialogDescription>
            </DialogHeader>
            <div className="max-h-[65vh] overflow-y-auto">
              <NoticeBody notice={notice} />
            </div>
          </>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
