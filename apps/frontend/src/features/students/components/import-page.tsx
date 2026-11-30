"use client";

import { CheckCircle2, Download, FileCheck2, Loader2, Upload } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ClassSectionPicker } from "@/features/academics/components/pickers";
import { Can } from "@/lib/permissions";

import { studentsApi, useStudentMutation } from "../api";
import type { ImportReport } from "../schemas";
import { CredentialsDialog } from "./credentials-dialog";

type Step = "upload" | "review" | "done";

export function ImportPage() {
  const t = useTranslations("students");
  const [step, setStep] = useState<Step>("upload");
  const [classSectionId, setClassSectionId] = useState<number | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [allOrNothing, setAllOrNothing] = useState(true);
  const [createLogins, setCreateLogins] = useState(false);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [showCredentials, setShowCredentials] = useState(false);
  const run = useStudentMutation((mode: "validate" | "commit") =>
    studentsApi.importFile(mode, file as File, {
      class_section_id: classSectionId ?? 0,
      all_or_nothing: allOrNothing,
      create_logins: createLogins,
    }),
  );

  const downloadTemplate = async () => {
    try {
      await studentsApi.importTemplate();
    } catch {
      toast.error(t("template_failed"));
    }
  };

  const validate = () =>
    run.mutate("validate", {
      onSuccess: (r) => {
        setReport(r);
        setStep("review");
      },
    });
  const commit = () =>
    run.mutate("commit", {
      onSuccess: (r) => {
        setReport(r);
        if (r.committed) {
          setStep("done");
          toast.success(t("import_done", { count: r.created }));
          if (r.credentials.length > 0) setShowCredentials(true);
        } else toast.error(t("import_refused"));
      },
    });
  const restart = () => {
    setStep("upload");
    setReport(null);
    setFile(null);
  };

  const canImport =
    report !== null && report.valid_rows > 0 && (!allOrNothing || report.errors.length === 0);

  return (
    <RequirePermission perm="student_import:view">
      <PageHeader
        title={t("import_title")}
        description={t("import_description")}
        actions={
          <Button variant="outline" onClick={() => void downloadTemplate()}>
            <Download data-icon="inline-start" aria-hidden />
            {t("download_template")}
          </Button>
        }
      />
      <ol className="mb-4 flex flex-wrap gap-2 text-sm" aria-label={t("steps")}>
        {(["upload", "review", "done"] as const).map((s, i) => (
          <li
            key={s}
            aria-current={step === s ? "step" : undefined}
            className={
              step === s
                ? "rounded-full bg-primary px-3 py-1 text-primary-foreground"
                : "rounded-full bg-muted px-3 py-1"
            }
          >
            {i + 1}. {t(`step_${s}`)}
          </li>
        ))}
      </ol>

      {step === "upload" ? (
        <Card>
          <CardHeader>
            <CardTitle>{t("step_upload")}</CardTitle>
            <CardDescription>{t("import_rules")}</CardDescription>
          </CardHeader>
          <CardContent className="grid max-w-xl gap-4">
            <div className="grid gap-1">
              <Label>{t("class_section")}</Label>
              <ClassSectionPicker value={classSectionId} onChange={setClassSectionId} />
            </div>
            <div className="grid gap-1">
              <Label htmlFor="import-file">{t("csv_file")}</Label>
              <Input
                id="import-file"
                type="file"
                accept=".csv,text/csv"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </div>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={allOrNothing}
                onCheckedChange={(v) => setAllOrNothing(v === true)}
              />
              {t("all_or_nothing")}
            </label>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={createLogins}
                onCheckedChange={(v) => setCreateLogins(v === true)}
              />
              {t("import_create_logins")}
            </label>
            <div>
              <Button onClick={validate} disabled={!file || !classSectionId || run.isPending}>
                {run.isPending ? (
                  <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
                ) : (
                  <FileCheck2 data-icon="inline-start" aria-hidden />
                )}
                {t("validate_file")}
              </Button>
            </div>
          </CardContent>
        </Card>
      ) : null}

      {step !== "upload" && report ? (
        <div className="space-y-4">
          <Alert
            variant={report.errors.length > 0 && step === "review" ? "destructive" : "default"}
          >
            <CheckCircle2 aria-hidden />
            <AlertTitle>
              {step === "done"
                ? t("import_done", { count: report.created })
                : t("validation_summary", { valid: report.valid_rows, total: report.total_rows })}
            </AlertTitle>
            <AlertDescription>
              {report.errors.length > 0
                ? t("errors_count", { count: report.errors.length })
                : t("no_errors")}
            </AlertDescription>
          </Alert>
          {report.errors.length > 0 ? (
            <Table aria-label={t("validation_report")}>
              <TableHeader>
                <TableRow>
                  <TableHead className="w-20">{t("line")}</TableHead>
                  <TableHead className="w-48">{t("column")}</TableHead>
                  <TableHead>{t("problem")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {report.errors.map((e, i) => (
                  <TableRow key={`${e.row}-${e.column ?? ""}-${i}`}>
                    <TableCell>{e.row}</TableCell>
                    <TableCell className="font-mono">{e.column ?? "—"}</TableCell>
                    <TableCell>{e.message}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          ) : null}
          <div className="flex flex-wrap gap-2">
            {step === "review" ? (
              <Can perm="student_import:add">
                <Button onClick={commit} disabled={!canImport || run.isPending}>
                  {run.isPending ? (
                    <Loader2 className="animate-spin" data-icon="inline-start" aria-hidden />
                  ) : (
                    <Upload data-icon="inline-start" aria-hidden />
                  )}
                  {t("confirm_import", { count: report.valid_rows })}
                </Button>
              </Can>
            ) : (
              <Button asChild>
                <Link href="/admin/students">{t("go_to_students")}</Link>
              </Button>
            )}
            {step === "done" && report.credentials.length > 0 ? (
              <Button variant="outline" onClick={() => setShowCredentials(true)}>
                {t("show_credentials")}
              </Button>
            ) : null}
            <Button variant="outline" onClick={restart}>
              {t("start_over")}
            </Button>
          </div>
          {step === "review" && allOrNothing && report.errors.length > 0 ? (
            <p className="text-sm text-muted-foreground">{t("fix_errors_hint")}</p>
          ) : null}
        </div>
      ) : null}
      <CredentialsDialog
        credentials={showCredentials && report ? report.credentials : null}
        onClose={() => setShowCredentials(false)}
      />
    </RequirePermission>
  );
}
