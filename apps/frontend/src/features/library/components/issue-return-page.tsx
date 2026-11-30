"use client";

import { BookUp } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can } from "@/lib/permissions";
import { useFormatters } from "@/lib/use-formatters";

import { libraryApi, useLibraryMutation } from "../api";
import type { Member } from "../schemas";
import { FinesTable } from "./fines-table";
import { IssueDialog } from "./loan-dialogs";
import { LoansTable } from "./loans-table";
import { PoliciesPanel } from "./policies-panel";

/** Issue desk hook: the dialog plus its mutation (used by this page and the member page). */
export function useIssueBook() {
  const t = useTranslations("library");
  const { date } = useFormatters();
  const [open, setOpen] = useState(false);
  const issue = useLibraryMutation((body: Record<string, unknown>) => libraryApi.issue(body));
  const dialog = (member?: Member | null) => (
    <IssueDialog
      open={open}
      onOpenChange={setOpen}
      member={member}
      pending={issue.isPending}
      onSubmit={(body, setError) =>
        issue.mutate(body, {
          onSuccess: (loan) => {
            toast.success(t("issue.done", { title: loan.book_title, date: date(loan.due_on) }));
            setOpen(false);
          },
          onError: setError,
        })
      }
    />
  );
  return { open: () => setOpen(true), dialog };
}

export function IssueReturnPage() {
  const t = useTranslations("library");
  const issue = useIssueBook();
  return (
    <RequirePermission perm="book_issue_return:view">
      <PageHeader
        title={t("desk.title")}
        description={t("desk.description")}
        actions={
          <Can perm="book_issue_return:add">
            <Button onClick={issue.open}>
              <BookUp data-icon="inline-start" aria-hidden />
              {t("issue.title")}
            </Button>
          </Can>
        }
      />
      <Tabs defaultValue="loans" className="space-y-4">
        <TabsList>
          <TabsTrigger value="loans">{t("loans.title")}</TabsTrigger>
          <TabsTrigger value="fines">{t("fines.title")}</TabsTrigger>
          <TabsTrigger value="rules">{t("policies.title")}</TabsTrigger>
        </TabsList>
        <TabsContent value="loans">
          <LoansTable />
        </TabsContent>
        <TabsContent value="fines">
          <FinesTable />
        </TabsContent>
        <TabsContent value="rules">
          <PoliciesPanel />
        </TabsContent>
      </Tabs>
      {issue.dialog()}
    </RequirePermission>
  );
}
