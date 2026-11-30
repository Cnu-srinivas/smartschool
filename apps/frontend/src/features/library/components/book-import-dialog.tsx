"use client";

import { Download, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import { useId, useState } from "react";
import { toast } from "sonner";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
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
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

import { libraryApi, useLibraryMutation } from "../api";
import type { BookImportReport } from "../schemas";

/** CSV import: validate (dry run) first, then import all-or-nothing; shows the row report. */
export function BookImportDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("library.import");
  const inputId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<BookImportReport | null>(null);
  const run = useLibraryMutation(({ file: f, dryRun }: { file: File; dryRun: boolean }) =>
    libraryApi.importBooks(f, dryRun),
  );

  const submit = (dryRun: boolean) => {
    if (!file) return;
    run.mutate(
      { file, dryRun },
      {
        onSuccess: (result) => {
          setReport(result);
          if (!dryRun && result.created > 0)
            toast.success(t("done", { count: result.created, copies: result.copies_created }));
        },
      },
    );
  };

  const close = (next: boolean) => {
    if (run.isPending) return;
    if (!next) {
      setFile(null);
      setReport(null);
    }
    onOpenChange(next);
  };

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{t("title")}</DialogTitle>
          <DialogDescription>{t("description")}</DialogDescription>
        </DialogHeader>
        <div className="space-y-4">
          <Button variant="outline" size="sm" onClick={() => void libraryApi.importTemplate()}>
            <Download data-icon="inline-start" aria-hidden />
            {t("template")}
          </Button>
          <div className="space-y-1">
            <Label htmlFor={inputId}>{t("file")}</Label>
            <Input
              id={inputId}
              type="file"
              accept=".csv,text/csv"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setReport(null);
              }}
            />
          </div>
          {report ? (
            <div className="space-y-3">
              <Alert variant={report.errors.length && !report.created ? "destructive" : "default"}>
                <AlertTitle>
                  {report.dry_run ? t("validation_report") : t("import_report")}
                </AlertTitle>
                <AlertDescription>
                  {t("summary", {
                    total: report.total_rows,
                    valid: report.valid_rows,
                    created: report.created,
                    copies: report.copies_created,
                    errors: report.errors.length,
                  })}
                </AlertDescription>
              </Alert>
              {report.errors.length ? (
                <div className="max-h-64 overflow-auto rounded-md border">
                  <Table aria-label={t("errors")}>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{t("row")}</TableHead>
                        <TableHead>{t("column")}</TableHead>
                        <TableHead>{t("message")}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {report.errors.map((error, index) => (
                        <TableRow key={index}>
                          <TableCell className="tabular-nums">{error.row}</TableCell>
                          <TableCell>{error.field ?? "—"}</TableCell>
                          <TableCell>{error.message}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              ) : null}
            </div>
          ) : null}
        </div>
        <DialogFooter>
          <Button variant="outline" disabled={!file || run.isPending} onClick={() => submit(true)}>
            {t("validate")}
          </Button>
          <Button disabled={!file || run.isPending} onClick={() => submit(false)}>
            <Upload data-icon="inline-start" aria-hidden />
            {t("run")}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
