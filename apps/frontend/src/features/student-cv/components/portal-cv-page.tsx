"use client";

import { useMutation } from "@tanstack/react-query";
import { Download, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";

import { cvApi, useCvMutation, usePortalCv } from "../api";
import type { CvData } from "../schemas";
import { CvEditor, applyCvErrors } from "./cv-editor";

function PortalCv({ studentId }: { studentId: number }) {
  const t = useTranslations("studentCv");
  const query = usePortalCv(studentId);
  const save = useCvMutation((body: CvData) => cvApi.portalSave(studentId, body));
  const download = useMutation({ mutationFn: () => cvApi.portalDownload(studentId) });

  if (query.isPending) return <SectionSkeleton />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const { cv, sections, can_edit: canEdit, can_download: canDownload } = query.data;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          {canEdit ? t("portal_page_edit_hint") : t("portal_page_read_only_hint")}
        </p>
        {canDownload ? (
          <Button variant="outline" disabled={download.isPending} onClick={() => download.mutate()}>
            {download.isPending ? (
              <Loader2 className="animate-spin" aria-hidden />
            ) : (
              <Download aria-hidden />
            )}
            {t("download_pdf")}
          </Button>
        ) : null}
      </div>
      <CvEditor
        initial={cv}
        printedSections={sections}
        readOnly={!canEdit}
        pending={save.isPending}
        onSubmit={(body, form) =>
          save.mutate(body, {
            onSuccess: () => toast.success(t("cv_saved")),
            onError: (error) => {
              applyCvErrors(error, form);
            },
          })
        }
      />
    </div>
  );
}

/** /portal/cv: the student's CV (edit/download when the school allows it). */
export function PortalCvPage() {
  const t = useTranslations("studentCv");
  return (
    <PortalSection title={t("portal_title")} feature={null} module="student_cv">
      {(studentId) => <PortalCv studentId={studentId} />}
    </PortalSection>
  );
}
