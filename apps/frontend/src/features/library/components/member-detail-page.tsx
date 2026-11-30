"use client";

import { ArrowLeft, BookUp } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";

import { DateText } from "@/components/date-text";
import { ErrorState } from "@/components/error-state";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
import { StatusBadge } from "@/components/status-badge";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, usePermission } from "@/lib/permissions";

import { useMember } from "../api";
import type { MemberDetail } from "../schemas";
import { FinesTable } from "./fines-table";
import { useIssueBook } from "./issue-return-page";
import { LoansTable } from "./loans-table";

export function MemberDetailPage({ memberId }: { memberId: number }) {
  const t = useTranslations("library");
  const query = useMember(memberId);
  return (
    <RequirePermission
      perm={["book_issue_return:view", "library_member_student:view", "library_member_staff:view"]}
    >
      <Button asChild variant="ghost" size="sm" className="mb-2">
        <Link href="/admin/library/issue-return">
          <ArrowLeft className="rtl:rotate-180" aria-hidden />
          {t("members.back")}
        </Link>
      </Button>
      {query.isPending ? (
        <div className="space-y-4">
          <Skeleton className="h-10 w-1/2" />
          <Skeleton className="h-32 w-full" />
        </div>
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <MemberContent member={query.data} />
      )}
    </RequirePermission>
  );
}

function MemberContent({ member }: { member: MemberDetail }) {
  const t = useTranslations("library");
  const issue = useIssueBook();
  const canDesk = usePermission("book_issue_return", "view");
  return (
    <div className="space-y-6">
      <PageHeader
        title={member.full_name}
        description={[
          t(`member_types.${member.member_type}`),
          member.member_code,
          member.class_section,
        ]
          .filter(Boolean)
          .join(" · ")}
        actions={
          <Can perm="book_issue_return:add">
            <Button onClick={issue.open} disabled={!member.can_borrow}>
              <BookUp data-icon="inline-start" aria-hidden />
              {t("issue.title")}
            </Button>
          </Can>
        }
      />
      {member.blocked_reason ? (
        <Alert variant="destructive">
          <AlertDescription>{t(`members.blocked.${member.blocked_reason}`)}</AlertDescription>
        </Alert>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard label={t("fields.card_no")} value={member.card_no} />
        <StatCard
          label={t("members.books_out")}
          value={t("members.books_out_of", {
            count: member.open_loans,
            max: member.policy.max_books,
          })}
        />
        <StatCard label={t("members.overdue")} value={member.overdue_loans} />
        <StatCard label={t("members.unpaid_fines")} value={<Money value={member.unpaid_fines} />} />
      </div>
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            {t("members.membership")}
            {member.is_active ? (
              <StatusBadge status="active" />
            ) : (
              <StatusBadge status="disabled" label={t("members.suspended")} />
            )}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <dt className="text-xs text-muted-foreground">{t("members.joined_on")}</dt>
              <dd className="text-sm">
                <DateText value={member.joined_on} />
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">{t("policies.loan_days")}</dt>
              <dd className="text-sm">{member.policy.loan_days}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">{t("policies.max_renewals")}</dt>
              <dd className="text-sm">{member.policy.max_renewals}</dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">{t("policies.fine_per_day")}</dt>
              <dd className="text-sm">
                <Money value={member.policy.fine_per_day} />
              </dd>
            </div>
          </dl>
        </CardContent>
      </Card>
      {canDesk ? (
        <Tabs defaultValue="loans" className="space-y-4">
          <TabsList>
            <TabsTrigger value="loans">{t("loans.title")}</TabsTrigger>
            <TabsTrigger value="fines">{t("fines.title")}</TabsTrigger>
          </TabsList>
          <TabsContent value="loans">
            <LoansTable memberId={member.id} defaultStatus="all" showMember={false} />
          </TabsContent>
          <TabsContent value="fines">
            <FinesTable memberId={member.id} />
          </TabsContent>
        </Tabs>
      ) : null}
      {issue.dialog(member)}
    </div>
  );
}
