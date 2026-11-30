"use client";

import { useMutation } from "@tanstack/react-query";
import { ArrowLeft, Download, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { ErrorState } from "@/components/error-state";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { usePermission } from "@/lib/permissions";

import { cvApi, useCvMutation, useCvSettings, useStudentCv } from "../api";
import { CV_SECTIONS, type CvData } from "../schemas";
import { CvEditor, applyCvErrors } from "./cv-editor";

export function CvBuilderPage({ studentId }: { studentId: number }) {
  const t = useTranslations("studentCv");
  const query = useStudentCv(studentId);
  const settings = useCvSettings();
  const canSave = usePermission("cv_build", "add");
  const canDelete = usePermission("cv_build", "delete");
  const canDownload = usePermission("cv_download", "view");
  const [confirm, setConfirm] = useState(false);
  const save = useCvMutation((body: CvData) => cvApi.save(studentId, body));
  const remove = useCvMutation(() => cvApi.remove(studentId));
  const download = useMutation({ mutationFn: () => cvApi.download(studentId) });

  return (
    <RequirePermission perm="cv_build:view">
      <Button asChild variant="ghost" size="sm" className="mb-2">
        <Link href="/admin/students/cv">
          <ArrowLeft className="rtl:rotate-180" aria-hidden />
          {t("back_to_list")}
        </Link>
      </Button>
      {query.isPending ? (
        <Skeleton className="h-96 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <>
          <PageHeader
            title={t("cv_of", { name: query.data.student.full_name })}
            description={
              <span>
                {query.data.student.admission_no}
                {query.data.student.class_section_label
                  ? ` · ${query.data.student.class_section_label}`
                  : ""}
                {query.data.updated_at ? (
                  <>
                    {" · "}
                    {t("last_updated")} <DateText value={query.data.updated_at} withTime />
                  </>
                ) : null}
              </span>
            }
            actions={
              <>
                {canDownload ? (
                  <Button
                    variant="outline"
                    disabled={download.isPending}
                    onClick={() => download.mutate()}
                  >
                    <Download aria-hidden />
                    {t("download_pdf")}
                  </Button>
                ) : null}
                {canDelete && query.data.exists ? (
                  <Button variant="outline" onClick={() => setConfirm(true)}>
                    <Trash2 aria-hidden />
                    {t("delete_cv")}
                  </Button>
                ) : null}
              </>
            }
          />
          <CvEditor
            initial={query.data}
            printedSections={settings.data?.sections ?? CV_SECTIONS}
            readOnly={!canSave}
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
          <ConfirmDialog
            open={confirm}
            onOpenChange={setConfirm}
            title={t("delete_cv_title")}
            description={t("delete_cv_description")}
            confirmLabel={t("delete")}
            destructive
            pending={remove.isPending}
            onConfirm={() =>
              remove.mutate(undefined, {
                onSuccess: () => {
                  toast.success(t("cv_deleted"));
                  setConfirm(false);
                },
                onError: () => setConfirm(false),
              })
            }
          />
        </>
      )}
    </RequirePermission>
  );
}
