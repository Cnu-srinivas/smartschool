"use client";

import { useMutation } from "@tanstack/react-query";
import type { ColumnDef } from "@tanstack/react-table";
import { Ban, FileDown, Pencil, Plus, Printer, Search, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useMemo, useState } from "react";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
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
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { isApiError } from "@/lib/api-client";
import { Can, usePermission } from "@/lib/permissions";

import {
  certificatesApi,
  useCertificateIssues,
  useCertificateMutation,
  useCertificateTemplates,
} from "../api";
import type { CertificateIssue, CertificateIssueStatus, CertificateTemplate } from "../schemas";
import { CertificateTemplateSheet } from "./certificate-template-sheet";

export function CertificateTemplatesPage() {
  const t = useTranslations("certificates");
  return (
    <RequirePermission perm="student_certificate:view">
      <PageHeader title={t("certificates_title")} description={t("certificates_description")} />
      <Tabs defaultValue="templates" className="space-y-4">
        <TabsList>
          <TabsTrigger value="templates">{t("templates")}</TabsTrigger>
          <TabsTrigger value="issued">{t("issued_certificates")}</TabsTrigger>
        </TabsList>
        <TabsContent value="templates">
          <TemplatesTab />
        </TabsContent>
        <TabsContent value="issued">
          <IssuedCertificatesTab />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}

function TemplatesTab() {
  const t = useTranslations("certificates");
  const table = useDataTableState({ defaultSort: "name" });
  const query = useCertificateTemplates(table.params);
  const canEdit = usePermission("student_certificate", "edit");
  const canDelete = usePermission("student_certificate", "delete");
  const [editing, setEditing] = useState<CertificateTemplate | null>(null);
  const [open, setOpen] = useState(false);
  const [deleting, setDeleting] = useState<CertificateTemplate | null>(null);
  const remove = useCertificateMutation((id: number) => certificatesApi.deleteTemplate(id));

  const columns = useMemo<ColumnDef<CertificateTemplate>[]>(
    () => [
      { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false },
      { accessorKey: "serial_prefix", header: t("serial_prefix") },
      {
        id: "page",
        header: t("page"),
        meta: { csv: (row) => `${row.page_size} ${row.orientation}` },
        cell: ({ row }) =>
          `${row.original.page_size.toUpperCase()} · ${t(row.original.orientation)}`,
      },
      { accessorKey: "issued_count", header: t("issued_count") },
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
    <div className="space-y-4">
      <Can perm="student_certificate:add">
        <Button
          onClick={() => {
            setEditing(null);
            setOpen(true);
          }}
        >
          <Plus aria-hidden />
          {t("add_template")}
        </Button>
      </Can>
      <DataTable
        label={t("templates")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName="certificate-templates"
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
              {
                label: t("preview_pdf"),
                icon: FileDown,
                onSelect: () =>
                  void certificatesApi
                    .previewPdf(row.id)
                    .catch((error: unknown) =>
                      toast.error(isApiError(error) ? error.message : t("preview_failed")),
                    ),
              },
              {
                label: t("delete"),
                icon: Trash2,
                destructive: true,
                hidden: !canDelete,
                disabled: row.issued_count > 0,
                onSelect: () => setDeleting(row),
              },
            ]}
          />
        )}
      />
      <CertificateTemplateSheet template={editing} open={open} onOpenChange={setOpen} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(value) => !value && setDeleting(null)}
        title={t("delete_template_title", { name: deleting?.name ?? "" })}
        description={t("delete_template_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("template_deleted"));
              setDeleting(null);
            },
            onError: () => setDeleting(null),
          })
        }
      />
    </div>
  );
}

function RevokeDialog({
  issue,
  onOpenChange,
}: {
  issue: CertificateIssue | null;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("certificates");
  const [reason, setReason] = useState("");
  const revoke = useCertificateMutation(({ id, reason: why }: { id: number; reason: string }) =>
    certificatesApi.revoke(id, why),
  );
  return (
    <Dialog
      open={issue !== null}
      onOpenChange={(value) => {
        if (!value) setReason("");
        onOpenChange(value);
      }}
    >
      <DialogContent>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!issue) return;
            revoke.mutate(
              { id: issue.id, reason: reason.trim() },
              {
                onSuccess: () => {
                  toast.success(t("certificate_revoked"));
                  setReason("");
                  onOpenChange(false);
                },
              },
            );
          }}
        >
          <DialogHeader>
            <DialogTitle>{t("revoke_title", { serial: issue?.serial_no ?? "" })}</DialogTitle>
            <DialogDescription>{t("revoke_description")}</DialogDescription>
          </DialogHeader>
          <div className="space-y-1">
            <Label htmlFor="revoke-reason">{t("revoke_reason")}</Label>
            <Textarea
              id="revoke-reason"
              required
              maxLength={500}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              {t("cancel")}
            </Button>
            <Button
              type="submit"
              variant="destructive"
              disabled={!reason.trim() || revoke.isPending}
            >
              {t("revoke")}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function VerifyBox() {
  const t = useTranslations("certificates");
  const [serial, setSerial] = useState("");
  const [result, setResult] = useState<CertificateIssue | null | "missing">(null);
  const verify = useMutation({
    mutationFn: (value: string) => certificatesApi.verify(value),
    meta: { silentError: true },
  });
  return (
    <form
      className="flex flex-col gap-2 rounded-lg border p-3 sm:flex-row sm:items-end"
      onSubmit={(e) => {
        e.preventDefault();
        if (!serial.trim()) return;
        verify.mutate(serial.trim(), {
          onSuccess: (issue) => setResult(issue),
          onError: (error) => {
            if (isApiError(error) && error.status === 404) setResult("missing");
            else toast.error(isApiError(error) ? error.message : t("verify_failed"));
          },
        });
      }}
    >
      <div className="flex-1 space-y-1">
        <Label htmlFor="verify-serial">{t("verify_serial")}</Label>
        <Input
          id="verify-serial"
          dir="ltr"
          value={serial}
          placeholder="TC-2026-00001"
          onChange={(e) => {
            setSerial(e.target.value);
            setResult(null);
          }}
        />
      </div>
      <Button type="submit" variant="outline" disabled={!serial.trim() || verify.isPending}>
        <Search aria-hidden />
        {t("verify")}
      </Button>
      <div className="text-sm sm:min-w-64" role="status">
        {result === "missing" ? (
          <span className="text-destructive">{t("verify_not_found")}</span>
        ) : result ? (
          <span>
            {t("verify_found", { name: result.student_name, template: result.template_name })}{" "}
            <StatusBadge
              status={result.status}
              label={t(`status_${result.status}`)}
              tone={result.status === "issued" ? "success" : "danger"}
            />
          </span>
        ) : null}
      </div>
    </form>
  );
}

export function IssuedCertificatesTab() {
  const t = useTranslations("certificates");
  const table = useDataTableState({ defaultSort: "-issued_on" });
  const [status, setStatus] = useState<CertificateIssueStatus | "all">("all");
  const query = useCertificateIssues({
    ...table.params,
    status: status === "all" ? undefined : status,
  });
  const canRevoke = usePermission("student_certificate", "edit");
  const [revoking, setRevoking] = useState<CertificateIssue | null>(null);

  const columns = useMemo<ColumnDef<CertificateIssue>[]>(
    () => [
      { accessorKey: "serial_no", header: t("serial_no"), enableSorting: true },
      { accessorKey: "template_name", header: t("template") },
      { accessorKey: "student_name", header: t("student") },
      { accessorKey: "admission_no", header: t("admission_no") },
      { accessorKey: "class_section", header: t("class_section") },
      {
        accessorKey: "issued_on",
        header: t("issued_on"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.issued_on} />,
      },
      { accessorKey: "verification_code", header: t("verification_code") },
      {
        accessorKey: "status",
        header: t("status"),
        meta: { csv: (row) => t(`status_${row.status}`) },
        cell: ({ row }) => (
          <StatusBadge
            status={row.original.status}
            label={t(`status_${row.original.status}`)}
            tone={row.original.status === "issued" ? "success" : "danger"}
          />
        ),
      },
    ],
    [t],
  );

  return (
    <div className="space-y-4">
      <VerifyBox />
      <DataTable
        label={t("issued_certificates")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        exportFileName="issued-certificates"
        searchPlaceholder={t("search_issued")}
        toolbar={
          <Select
            value={status}
            onValueChange={(value) => {
              setStatus(value as CertificateIssueStatus | "all");
              table.resetPage();
            }}
          >
            <SelectTrigger className="w-40" aria-label={t("status")}>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t("all_statuses")}</SelectItem>
              <SelectItem value="issued">{t("status_issued")}</SelectItem>
              <SelectItem value="revoked">{t("status_revoked")}</SelectItem>
            </SelectContent>
          </Select>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("reprint"),
                icon: Printer,
                onSelect: () =>
                  void certificatesApi
                    .reprint(row.id)
                    .catch((error: unknown) =>
                      toast.error(isApiError(error) ? error.message : t("preview_failed")),
                    ),
              },
              {
                label: t("revoke"),
                icon: Ban,
                destructive: true,
                hidden: !canRevoke || row.status === "revoked",
                onSelect: () => setRevoking(row),
              },
            ]}
          />
        )}
      />
      <RevokeDialog issue={revoking} onOpenChange={(open) => !open && setRevoking(null)} />
    </div>
  );
}
