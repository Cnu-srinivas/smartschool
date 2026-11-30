"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import {
  BellRing,
  ClipboardList,
  Eye,
  ExternalLink,
  Pencil,
  Plus,
  Trash2,
  Trophy,
  UserPlus,
  Users,
} from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  AsyncCombobox,
  DateField,
  SelectField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Form } from "@/components/ui/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { isApiError } from "@/lib/api-client";
import { toIsoDate } from "@/lib/format";
import { Can, useCan } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import {
  frontOfficeApi,
  useEnquiries,
  useEnquiry,
  useEnquiryStats,
  useFollowUps,
  useFrontOfficeMutation,
} from "../api";
import {
  ENQUIRY_STATUSES,
  followUpFormSchema,
  type Enquiry,
  type EnquiryFormValues,
  type EnquiryStatus,
  type FollowUpFormValues,
  type Lookup,
} from "../schemas";
import { ConvertEnquiryDialog, EnquiryFormSheet, applyErrors, enquiryBody } from "./enquiry-forms";
import { DateRangeFilter, EnquiryStatusBadge, type DateRange } from "./shared";

interface Filters extends DateRange {
  status?: EnquiryStatus;
  source_id?: number;
  follow_up_due?: boolean;
}

/** Admission enquiries: leads, follow-ups and conversion into an admission application. */
export function EnquiriesPage() {
  const t = useTranslations("frontOffice");
  const tCommon = useTranslations("common");
  const can = useCan();
  const table = useDataTableState({ defaultSort: "-enquiry_date" });
  const [filters, setFilters] = useState<Filters>({ status: "active" });
  const query = useEnquiries({ ...table.params, ...filters });
  const stats = useEnquiryStats();
  const [editing, setEditing] = useState<Enquiry | null | undefined>(undefined);
  const [viewing, setViewing] = useState<number | null>(null);
  const [converting, setConverting] = useState<Enquiry | null>(null);
  const [deleting, setDeleting] = useState<Enquiry | null>(null);
  const save = useFrontOfficeMutation(
    ({ id, body }: { id: number | null; body: Record<string, unknown> }) =>
      id ? frontOfficeApi.updateEnquiry(id, body) : frontOfficeApi.createEnquiry(body),
  );
  const remove = useFrontOfficeMutation((id: number) => frontOfficeApi.deleteEnquiry(id));
  const convert = useFrontOfficeMutation(
    ({ id, body }: { id: number; body: Record<string, unknown> }) =>
      frontOfficeApi.convertEnquiry(id, body),
  );

  const update = (next: Filters) => {
    setFilters(next);
    table.resetPage();
  };

  const columns = useMemo<ColumnDef<Enquiry>[]>(
    () => [
      {
        accessorKey: "name",
        header: t("enquiries.name"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <button
            type="button"
            className="text-start hover:underline"
            onClick={() => setViewing(row.original.id)}
          >
            <span className="block font-medium">{row.original.name}</span>
            <span className="block text-xs text-muted-foreground" dir="ltr">
              {row.original.phone}
            </span>
          </button>
        ),
      },
      {
        id: "class",
        header: t("enquiries.class"),
        meta: { csv: (row) => row.school_class?.name ?? "" },
        cell: ({ row }) => row.original.school_class?.name ?? "—",
      },
      {
        id: "source",
        header: t("enquiries.source"),
        meta: { csv: (row) => row.source?.name ?? "" },
        cell: ({ row }) => row.original.source?.name ?? "—",
      },
      {
        accessorKey: "enquiry_date",
        header: t("enquiries.enquiry_date"),
        enableSorting: true,
        cell: ({ row }) => <DateText value={row.original.enquiry_date} />,
      },
      {
        accessorKey: "next_follow_up_date",
        header: t("enquiries.next_follow_up"),
        enableSorting: true,
        cell: ({ row }) =>
          row.original.next_follow_up_date ? (
            <span
              className={cn(row.original.is_overdue && "font-medium text-destructive")}
              title={row.original.is_overdue ? t("enquiries.overdue") : undefined}
            >
              <DateText value={row.original.next_follow_up_date} />
            </span>
          ) : (
            "—"
          ),
      },
      {
        id: "assigned",
        header: t("assigned_to"),
        meta: { csv: (row) => row.assigned_staff?.name ?? "" },
        cell: ({ row }) => row.original.assigned_staff?.name ?? "—",
      },
      {
        accessorKey: "status",
        header: t("status"),
        enableSorting: true,
        meta: { csv: (row) => t(`enquiry_status.${row.status}`) },
        cell: ({ row }) => <EnquiryStatusBadge status={row.original.status} />,
      },
    ],
    [t],
  );

  return (
    <RequirePermission perm="admission_enquiry:view">
      <PageHeader
        title={t("enquiries.title")}
        description={t("enquiries.description")}
        actions={
          <Can perm="admission_enquiry:add">
            <Button onClick={() => setEditing(null)}>
              <Plus data-icon="inline-start" aria-hidden />
              {t("enquiries.add")}
            </Button>
          </Can>
        }
      />
      <section
        aria-label={t("enquiries.this_month")}
        className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4"
      >
        <StatCard
          label={t("enquiries.this_month")}
          value={stats.data?.total ?? "—"}
          icon={Users}
          loading={stats.isPending}
        />
        <StatCard
          label={t("enquiry_status.active")}
          value={stats.data?.by_status.active ?? "—"}
          icon={ClipboardList}
          loading={stats.isPending}
        />
        <StatCard
          label={t("enquiry_status.won")}
          value={stats.data?.by_status.won ?? "—"}
          icon={Trophy}
          loading={stats.isPending}
        />
        <StatCard
          label={t("enquiries.follow_ups_due")}
          value={stats.data?.follow_ups_due ?? "—"}
          icon={BellRing}
          loading={stats.isPending}
        />
      </section>
      <DataTable
        label={t("enquiries.title")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        exportFileName="admission-enquiries"
        searchPlaceholder={t("enquiries.search")}
        toolbar={
          <>
            <Select
              value={filters.status ?? "all"}
              onValueChange={(v) =>
                update({ ...filters, status: v === "all" ? undefined : (v as EnquiryStatus) })
              }
            >
              <SelectTrigger className="w-40" aria-label={t("status")}>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t("all_statuses")}</SelectItem>
                {ENQUIRY_STATUSES.map((s) => (
                  <SelectItem key={s} value={s}>
                    {t(`enquiry_status.${s}`)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <div className="w-48">
              <AsyncCombobox<Lookup>
                endpoint="/front-office/setup/sources"
                toOption={(s) => ({ value: s.id, label: s.name })}
                value={filters.source_id ?? null}
                onChange={(v) =>
                  update({ ...filters, source_id: typeof v === "number" ? v : undefined })
                }
                placeholder={t("enquiries.any_source")}
                aria-label={t("enquiries.source")}
              />
            </div>
            <DateRangeFilter
              value={filters}
              onChange={(range) => update({ ...filters, ...range })}
            />
            <div className="flex items-center gap-2">
              <Checkbox
                id="follow-up-due"
                checked={Boolean(filters.follow_up_due)}
                onCheckedChange={(checked) =>
                  update({ ...filters, follow_up_due: checked === true ? true : undefined })
                }
              />
              <Label htmlFor="follow-up-due">{t("enquiries.due_only")}</Label>
            </div>
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              { label: t("view"), icon: Eye, onSelect: () => setViewing(row.id) },
              {
                label: tCommon("edit"),
                icon: Pencil,
                onSelect: () => setEditing(row),
                hidden: !can("admission_enquiry:edit"),
              },
              {
                label: t("enquiries.convert"),
                icon: UserPlus,
                onSelect: () => setConverting(row),
                hidden:
                  !can("admission_enquiry:edit") ||
                  row.admission !== null ||
                  row.status === "lost" ||
                  row.status === "dead",
              },
              {
                label: tCommon("delete"),
                icon: Trash2,
                destructive: true,
                onSelect: () => setDeleting(row),
                hidden: !can("admission_enquiry:delete") || row.admission !== null,
              },
            ]}
          />
        )}
      />

      <EnquiryFormSheet
        open={editing !== undefined}
        enquiry={editing ?? null}
        pending={save.isPending}
        onOpenChange={(open) => !open && setEditing(undefined)}
        onSubmit={(values: EnquiryFormValues, setError) =>
          save.mutate(
            { id: editing?.id ?? null, body: enquiryBody(values) },
            {
              onSuccess: () => {
                toast.success(editing ? t("saved") : t("created"));
                setEditing(undefined);
              },
              onError: (error) => applyErrors(error, setError),
            },
          )
        }
      />
      <EnquiryDetailSheet
        enquiryId={viewing}
        onClose={() => setViewing(null)}
        onConvert={(enquiry) => setConverting(enquiry)}
        onEdit={(enquiry) => {
          setViewing(null);
          setEditing(enquiry);
        }}
      />
      <ConvertEnquiryDialog
        open={converting !== null}
        enquiry={converting}
        pending={convert.isPending}
        onOpenChange={(open) => !open && setConverting(null)}
        onSubmit={(body, setFieldError) =>
          converting &&
          convert.mutate(
            { id: converting.id, body },
            {
              onSuccess: (result) => {
                toast.success(
                  t("enquiries.converted", { reference: result.admission?.reference_no ?? "" }),
                );
                setConverting(null);
              },
              onError: (error) => {
                if (!isApiError(error)) return;
                for (const [field, message] of Object.entries(error.fieldErrors))
                  setFieldError(field, message);
              },
            },
          )
        }
      />
      {deleting ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("delete_title", { name: deleting.name })}
          description={t("delete_description")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting.id, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </RequirePermission>
  );
}

/* ------------------------------- Detail sheet ------------------------------- */

function Detail({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm break-words whitespace-pre-wrap">{children || "—"}</dd>
    </div>
  );
}

function EnquiryDetailSheet({
  enquiryId,
  onClose,
  onConvert,
  onEdit,
}: {
  enquiryId: number | null;
  onClose: () => void;
  onConvert: (enquiry: Enquiry) => void;
  onEdit: (enquiry: Enquiry) => void;
}) {
  const t = useTranslations("frontOffice");
  const can = useCan();
  const query = useEnquiry(enquiryId);
  const enquiry = query.data;

  return (
    <Sheet open={enquiryId !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader>
          <SheetTitle>{enquiry?.name ?? t("enquiries.title")}</SheetTitle>
          <SheetDescription>{t("enquiries.detail_description")}</SheetDescription>
        </SheetHeader>
        <div className="space-y-6 px-4 pb-6">
          {query.isPending ? (
            <Skeleton className="h-40 w-full" />
          ) : query.isError ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : enquiry ? (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <EnquiryStatusBadge status={enquiry.status} />
                {enquiry.is_overdue ? (
                  <span className="text-sm font-medium text-destructive">
                    {t("enquiries.overdue")}
                  </span>
                ) : null}
                <div className="ms-auto flex gap-2">
                  {can("admission_enquiry:edit") ? (
                    <Button size="sm" variant="outline" onClick={() => onEdit(enquiry)}>
                      <Pencil data-icon="inline-start" aria-hidden />
                      {t("edit")}
                    </Button>
                  ) : null}
                  {can("admission_enquiry:edit") &&
                  enquiry.admission === null &&
                  enquiry.status !== "lost" &&
                  enquiry.status !== "dead" ? (
                    <Button size="sm" onClick={() => onConvert(enquiry)}>
                      <UserPlus data-icon="inline-start" aria-hidden />
                      {t("enquiries.convert")}
                    </Button>
                  ) : null}
                </div>
              </div>
              {enquiry.admission ? (
                <div className="flex flex-wrap items-center gap-2 rounded-md border border-emerald-500/40 bg-emerald-500/10 p-3 text-sm">
                  <Trophy className="size-4" aria-hidden />
                  {t("enquiries.converted_to", { reference: enquiry.admission.reference_no })}
                  <Can perm="online_admission:view">
                    <Link
                      href="/admin/admissions"
                      className="ms-auto inline-flex items-center gap-1 font-medium hover:underline"
                    >
                      {t("enquiries.open_admissions")}
                      <ExternalLink className="size-3.5 rtl:rotate-180" aria-hidden />
                    </Link>
                  </Can>
                </div>
              ) : null}
              <dl className="grid gap-3 sm:grid-cols-2">
                <Detail label={t("phone")}>
                  <span dir="ltr">{enquiry.phone}</span>
                </Detail>
                <Detail label={t("email")}>{enquiry.email}</Detail>
                <Detail label={t("enquiries.enquiry_date")}>
                  <DateText value={enquiry.enquiry_date} />
                </Detail>
                <Detail label={t("enquiries.next_follow_up")}>
                  {enquiry.next_follow_up_date ? (
                    <DateText value={enquiry.next_follow_up_date} />
                  ) : null}
                </Detail>
                <Detail label={t("enquiries.class")}>{enquiry.school_class?.name}</Detail>
                <Detail label={t("enquiries.no_of_children")}>
                  {String(enquiry.no_of_children)}
                </Detail>
                <Detail label={t("enquiries.source")}>{enquiry.source?.name}</Detail>
                <Detail label={t("enquiries.reference")}>{enquiry.reference?.name}</Detail>
                <Detail label={t("assigned_to")}>{enquiry.assigned_staff?.name}</Detail>
                <Detail label={t("created_by")}>{enquiry.created_by}</Detail>
                <div className="sm:col-span-2">
                  <Detail label={t("address")}>{enquiry.address}</Detail>
                </div>
                <div className="sm:col-span-2">
                  <Detail label={t("description")}>{enquiry.description}</Detail>
                </div>
                <div className="sm:col-span-2">
                  <Detail label={t("note")}>{enquiry.note}</Detail>
                </div>
              </dl>
              <Can perm="admission_enquiry_follow_up:view">
                <FollowUpSection enquiry={enquiry} />
              </Can>
            </>
          ) : null}
        </div>
      </SheetContent>
    </Sheet>
  );
}

function FollowUpSection({ enquiry }: { enquiry: Enquiry }) {
  const t = useTranslations("frontOffice");
  const tCommon = useTranslations("common");
  const can = useCan();
  const query = useFollowUps(enquiry.id);
  const remove = useFrontOfficeMutation((id: number) =>
    frontOfficeApi.deleteFollowUp(enquiry.id, id),
  );
  const [deleting, setDeleting] = useState<number | null>(null);

  return (
    <section className="space-y-3" aria-labelledby="follow-ups-heading">
      <h3 id="follow-ups-heading" className="text-sm font-semibold">
        {t("enquiries.follow_ups", { count: enquiry.follow_up_count })}
      </h3>
      <Can perm="admission_enquiry_follow_up:add">
        <FollowUpForm enquiry={enquiry} />
      </Can>
      {query.isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : query.isError ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : (query.data?.items.length ?? 0) === 0 ? (
        <EmptyState title={t("enquiries.no_follow_ups")} />
      ) : (
        <ol className="relative space-y-4 border-s ps-4">
          {query.data?.items.map((item) => (
            <li key={item.id} className="relative">
              <span
                className="absolute -start-[1.3rem] top-1.5 size-2.5 rounded-full bg-primary"
                aria-hidden
              />
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <DateText value={item.follow_up_date} />
                {item.next_follow_up_date ? (
                  <span>
                    · {t("enquiries.next")} <DateText value={item.next_follow_up_date} />
                  </span>
                ) : null}
                {item.created_by ? <span>· {item.created_by}</span> : null}
                {can("admission_enquiry_follow_up:delete") ? (
                  <Button
                    size="icon-xs"
                    variant="ghost"
                    className="ms-auto"
                    aria-label={tCommon("delete")}
                    onClick={() => setDeleting(item.id)}
                  >
                    <Trash2 aria-hidden />
                  </Button>
                ) : null}
              </div>
              <p className="text-sm whitespace-pre-wrap">{item.response}</p>
              {item.note ? (
                <p className="text-xs whitespace-pre-wrap text-muted-foreground">{item.note}</p>
              ) : null}
            </li>
          ))}
        </ol>
      )}
      {deleting !== null ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setDeleting(null)}
          title={t("enquiries.delete_follow_up")}
          confirmLabel={tCommon("delete")}
          destructive
          pending={remove.isPending}
          onConfirm={() =>
            remove.mutate(deleting, {
              onSuccess: () => {
                toast.success(t("deleted"));
                setDeleting(null);
              },
            })
          }
        />
      ) : null}
    </section>
  );
}

function emptyFollowUp(): FollowUpFormValues {
  return {
    follow_up_date: toIsoDate(new Date()),
    next_follow_up_date: null,
    response: "",
    note: "",
    status: "",
  };
}

export function FollowUpForm({ enquiry }: { enquiry: Enquiry }) {
  const t = useTranslations("frontOffice");
  const can = useCan();
  const form = useForm<FollowUpFormValues>({
    resolver: zodResolver(followUpFormSchema),
    defaultValues: emptyFollowUp(),
  });
  const add = useFrontOfficeMutation((values: FollowUpFormValues) =>
    frontOfficeApi.addFollowUp(enquiry.id, {
      ...values,
      note: values.note || null,
      status: values.status || null,
    }),
  );
  useEffect(() => form.reset(emptyFollowUp()), [enquiry.id, form]);
  const canChangeStatus = can("admission_enquiry:edit") && enquiry.admission === null;

  return (
    <Form {...form}>
      <form
        noValidate
        className="grid gap-3 rounded-md border p-3"
        onSubmit={form.handleSubmit((values) =>
          add.mutate(values, {
            onSuccess: () => {
              toast.success(t("enquiries.follow_up_added"));
              form.reset(emptyFollowUp());
            },
            onError: (error) =>
              applyServerErrors(error, form.setError, [
                "follow_up_date",
                "next_follow_up_date",
                "response",
                "note",
              ]),
          }),
        )}
      >
        <div className="grid gap-3 sm:grid-cols-2">
          <DateField
            control={form.control}
            name="follow_up_date"
            label={t("enquiries.follow_up_date")}
            required
          />
          <DateField
            control={form.control}
            name="next_follow_up_date"
            label={t("enquiries.next_follow_up")}
          />
        </div>
        <TextareaField
          control={form.control}
          name="response"
          label={t("enquiries.response")}
          rows={2}
          required
        />
        <TextareaField control={form.control} name="note" label={t("note")} rows={2} />
        {canChangeStatus ? (
          <SelectField
            control={form.control}
            name="status"
            label={t("enquiries.change_status")}
            placeholder={t("enquiries.keep_status")}
            options={ENQUIRY_STATUSES.filter((s) => s !== enquiry.status).map((s) => ({
              value: s,
              label: t(`enquiry_status.${s}`),
            }))}
          />
        ) : null}
        <div className="flex justify-end">
          <Button type="submit" size="sm" disabled={add.isPending}>
            {t("enquiries.add_follow_up")}
          </Button>
        </div>
      </form>
    </Form>
  );
}
