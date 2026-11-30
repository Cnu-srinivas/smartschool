"use client";

import { Download, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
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

import { hrApi, useStaffMutation } from "../api";
import type { StaffImportReport } from "../schemas";

export function StaffImportPage() {
  const t = useTranslations("hr");
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<StaffImportReport | null>(null);
  const run = useStaffMutation(({ file: f, dryRun }: { file: File; dryRun: boolean }) =>
    hrApi.importStaff(f, dryRun),
  );

  const submit = (dryRun: boolean) =>
    file &&
    run.mutate(
      { file, dryRun },
      {
        onSuccess: (result) => {
          setReport(result);
          if (!dryRun && result.created > 0)
            toast.success(t("import_done", { count: result.created }));
        },
      },
    );

  return (
    <RequirePermission perm="staff:add">
      <PageHeader
        title={t("import_staff")}
        description={t("import_description")}
        actions={
          <Button variant="outline" onClick={() => void hrApi.importTemplate()}>
            <Download className="size-4" aria-hidden />
            {t("download_template")}
          </Button>
        }
      />
      <Card>
        <CardContent className="flex flex-col gap-3 pt-6 sm:flex-row sm:items-end">
          <div className="flex-1 space-y-1">
            <Label htmlFor="import-file">{t("csv_file")}</Label>
            <Input
              id="import-file"
              type="file"
              accept=".csv,text/csv"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null);
                setReport(null);
              }}
            />
          </div>
          <Button variant="outline" disabled={!file || run.isPending} onClick={() => submit(true)}>
            {t("validate")}
          </Button>
          <Button disabled={!file || run.isPending} onClick={() => submit(false)}>
            <Upload className="size-4" aria-hidden />
            {t("import")}
          </Button>
        </CardContent>
      </Card>
      {report ? (
        <div className="mt-4 space-y-4">
          <Alert variant={report.errors.length && !report.created ? "destructive" : "default"}>
            <AlertTitle>{report.dry_run ? t("validation_report") : t("import_report")}</AlertTitle>
            <AlertDescription>
              {t("import_summary", {
                total: report.total_rows,
                valid: report.valid_rows,
                created: report.created,
                errors: report.errors.length,
              })}
            </AlertDescription>
          </Alert>
          {report.errors.length ? (
            <div className="overflow-x-auto rounded-md border">
              <Table aria-label={t("import_errors")}>
                <TableHeader>
                  <TableRow>
                    <TableHead>{t("row")}</TableHead>
                    <TableHead>{t("column")}</TableHead>
                    <TableHead>{t("message")}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {report.errors.map((e, i) => (
                    <TableRow key={i}>
                      <TableCell className="tabular-nums">{e.row}</TableCell>
                      <TableCell>{e.field ?? "—"}</TableCell>
                      <TableCell>{e.message}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          ) : null}
        </div>
      ) : null}
    </RequirePermission>
  );
}
