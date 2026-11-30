"use client";

import { BookOpen, Library, Search } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { Money } from "@/components/money";
import { StatCard } from "@/components/stat-card";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  PortalErrorState,
  PortalSection,
  SectionSkeleton,
} from "@/features/portal/components/portal-section";
import { SimplePager } from "@/features/portal/components/shared";
import { useDebouncedValue } from "@/lib/use-debounced-value";

import { useCatalog, usePortalFines, usePortalLibrarySummary, usePortalLoans } from "../api";
import { FineStatusBadge, LoanStatusBadge } from "./common";

const PAGE_SIZE = 10;

/** Student / parent library: the child's card, books out with due dates, fines, catalogue. */
export function PortalLibraryPage() {
  const t = useTranslations("library.portal");
  return (
    <PortalSection
      title={t("title")}
      description={t("description")}
      feature="library"
      module="library"
    >
      {(studentId) => <PortalLibraryContent studentId={studentId} />}
    </PortalSection>
  );
}

function PortalLibraryContent({ studentId }: { studentId: number }) {
  const t = useTranslations("library.portal");
  const summary = usePortalLibrarySummary(studentId);
  if (summary.isPending) return <SectionSkeleton />;
  if (summary.isError)
    return <PortalErrorState error={summary.error} onRetry={() => void summary.refetch()} />;
  const data = summary.data;
  return (
    <div className="space-y-4">
      {data.is_member ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <StatCard
            label={t("card_no")}
            value={
              <span className="flex items-center gap-2">
                <span dir="ltr">{data.card_no}</span>
                {data.member_active ? null : <Badge variant="secondary">{t("suspended")}</Badge>}
              </span>
            }
          />
          <StatCard
            label={t("books_out")}
            value={t("books_out_of", { count: data.open_loans, max: data.max_books ?? 0 })}
            hint={t("loan_days", { days: data.loan_days ?? 0 })}
          />
          <StatCard label={t("overdue")} value={data.overdue_loans} />
          <StatCard label={t("unpaid_fines")} value={<Money value={data.unpaid_fines} />} />
        </div>
      ) : (
        <EmptyState icon={Library} title={t("not_member")} description={t("not_member_hint")} />
      )}
      <Tabs defaultValue={data.is_member ? "books" : "catalog"} className="space-y-4">
        <TabsList>
          {data.is_member ? <TabsTrigger value="books">{t("my_books")}</TabsTrigger> : null}
          {data.is_member ? <TabsTrigger value="fines">{t("fines")}</TabsTrigger> : null}
          <TabsTrigger value="catalog">{t("catalog")}</TabsTrigger>
        </TabsList>
        {data.is_member ? (
          <TabsContent value="books">
            <PortalLoans studentId={studentId} />
          </TabsContent>
        ) : null}
        {data.is_member ? (
          <TabsContent value="fines">
            <PortalFines studentId={studentId} />
          </TabsContent>
        ) : null}
        <TabsContent value="catalog">
          <PortalCatalog />
        </TabsContent>
      </Tabs>
    </div>
  );
}

function PortalLoans({ studentId }: { studentId: number }) {
  const t = useTranslations("library.portal");
  const [scope, setScope] = useState<"current" | "all">("current");
  const [page, setPage] = useState(1);
  const query = usePortalLoans(studentId, scope, page);
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-2">
        <Checkbox
          id="portal-library-history"
          checked={scope === "all"}
          onCheckedChange={(checked) => {
            setScope(checked === true ? "all" : "current");
            setPage(1);
          }}
        />
        <Label htmlFor="portal-library-history">{t("show_history")}</Label>
      </div>
      {query.isPending ? (
        <SectionSkeleton rows={3} />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState icon={BookOpen} title={scope === "current" ? t("no_books") : t("no_history")} />
      ) : (
        <>
          <ul className="space-y-3">
            {query.data.items.map((loan) => (
              <li key={loan.id}>
                <Card className="py-4">
                  <CardContent className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <p className="font-medium">{loan.book_title}</p>
                      <p className="text-xs text-muted-foreground">
                        {[loan.author, loan.accession_no].filter(Boolean).join(" · ")}
                      </p>
                      <p className="text-sm">
                        {t("issued_on")} <DateText value={loan.issued_on} /> · {t("due_on")}{" "}
                        <span
                          className={
                            loan.status === "issued" && loan.days_overdue > 0
                              ? "font-medium text-destructive"
                              : undefined
                          }
                        >
                          <DateText value={loan.due_on} />
                        </span>
                        {loan.returned_on ? (
                          <>
                            {" "}
                            · {t("returned_on")} <DateText value={loan.returned_on} />
                          </>
                        ) : null}
                      </p>
                      {loan.status === "issued" && loan.days_overdue > 0 ? (
                        <p className="text-sm text-destructive">
                          {t("overdue_by", { days: loan.days_overdue })}
                          {Number(loan.fine_estimate) > 0 ? (
                            <>
                              {" · "}
                              {t("fine_so_far")} <Money value={loan.fine_estimate} />
                            </>
                          ) : null}
                        </p>
                      ) : null}
                    </div>
                    <LoanStatusBadge loan={loan} />
                  </CardContent>
                </Card>
              </li>
            ))}
          </ul>
          <SimplePager
            page={page}
            size={PAGE_SIZE}
            total={query.data.total}
            onPageChange={setPage}
          />
        </>
      )}
    </div>
  );
}

function PortalFines({ studentId }: { studentId: number }) {
  const t = useTranslations("library");
  const [page, setPage] = useState(1);
  const query = usePortalFines(studentId, page);
  if (query.isPending) return <SectionSkeleton rows={3} />;
  if (query.isError)
    return <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />;
  if (query.data.items.length === 0) return <EmptyState title={t("portal.no_fines")} />;
  return (
    <div className="space-y-3">
      <ul className="space-y-3">
        {query.data.items.map((fine) => (
          <li key={fine.id}>
            <Card className="py-4">
              <CardContent className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0 space-y-1">
                  <p className="font-medium">{fine.book_title}</p>
                  <p className="text-xs text-muted-foreground">
                    {t(`fine_reason.${fine.reason}`)}
                    {fine.days_overdue
                      ? ` · ${t("loans.days_late", { days: fine.days_overdue })}`
                      : ""}
                    {" · "}
                    <DateText value={fine.created_at} />
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <Money value={fine.amount} className="font-medium" />
                  <FineStatusBadge status={fine.status} />
                </div>
              </CardContent>
            </Card>
          </li>
        ))}
      </ul>
      <SimplePager page={page} size={PAGE_SIZE} total={query.data.total} onPageChange={setPage} />
    </div>
  );
}

function PortalCatalog() {
  const t = useTranslations("library.portal");
  const [search, setSearch] = useState("");
  const [availableOnly, setAvailableOnly] = useState(false);
  const [page, setPage] = useState(1);
  const q = useDebouncedValue(search.trim(), 300);
  const query = useCatalog({
    page,
    size: PAGE_SIZE,
    q: q || undefined,
    available_only: availableOnly || undefined,
  });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <div className="relative w-full max-w-sm">
          <Search
            className="pointer-events-none absolute start-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden
          />
          <Input
            type="search"
            value={search}
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(1);
            }}
            placeholder={t("search")}
            aria-label={t("search")}
            className="ps-8"
          />
        </div>
        <div className="flex items-center gap-2">
          <Checkbox
            id="portal-catalog-available"
            checked={availableOnly}
            onCheckedChange={(checked) => {
              setAvailableOnly(checked === true);
              setPage(1);
            }}
          />
          <Label htmlFor="portal-catalog-available">{t("available_only")}</Label>
        </div>
      </div>
      {query.isPending ? (
        <SectionSkeleton rows={3} />
      ) : query.isError ? (
        <PortalErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : query.data.items.length === 0 ? (
        <EmptyState icon={BookOpen} title={q ? t("no_match") : t("catalog_empty")} />
      ) : (
        <>
          <ul className="grid gap-3 md:grid-cols-2">
            {query.data.items.map((book) => (
              <li key={book.id}>
                <Card className="h-full py-4">
                  <CardContent className="flex items-start justify-between gap-3">
                    <div className="min-w-0 space-y-1">
                      <p className="font-medium">{book.title}</p>
                      <p className="text-xs text-muted-foreground">
                        {[book.author, book.publisher, book.subject].filter(Boolean).join(" · ")}
                      </p>
                      {book.rack_no ? (
                        <p className="text-xs text-muted-foreground">
                          {t("rack", { rack: book.rack_no })}
                        </p>
                      ) : null}
                    </div>
                    <Badge
                      variant="secondary"
                      className={
                        book.available_copies > 0
                          ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-400"
                          : undefined
                      }
                    >
                      {book.available_copies > 0
                        ? t("available_count", {
                            count: book.available_copies,
                            total: book.total_copies,
                          })
                        : t("not_available")}
                    </Badge>
                  </CardContent>
                </Card>
              </li>
            ))}
          </ul>
          <SimplePager
            page={page}
            size={PAGE_SIZE}
            total={query.data.total}
            onPageChange={setPage}
          />
        </>
      )}
    </div>
  );
}
