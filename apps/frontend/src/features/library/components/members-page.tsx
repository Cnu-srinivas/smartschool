"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import type { ColumnDef } from "@tanstack/react-table";
import { Eye, LogOut, PauseCircle, PlayCircle, UserPlus } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DataTable, RowActions, useDataTableState } from "@/components/data-table";
import { EntityFormDialog, TextField, applyServerErrors } from "@/components/form";
import { Money } from "@/components/money";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { PermissionKey } from "@/config/resources";
import { useCan } from "@/lib/permissions";

import {
  libraryApi,
  useLibraryMutation,
  useMembers,
  useStaffCandidates,
  useStudentCandidates,
} from "../api";
import {
  emptyToNull,
  memberCardSchema,
  type Member,
  type MemberCardValues,
  type MemberType,
  type StaffCandidate,
  type StudentCandidate,
} from "../schemas";
import { ClassSectionFilter, FilterSelect } from "./common";

const PERMS: Record<
  MemberType,
  { view: PermissionKey; add: PermissionKey; delete: PermissionKey }
> = {
  student: {
    view: "library_member_student:view",
    add: "library_member_student:add",
    delete: "library_member_student:delete",
  },
  staff: {
    view: "library_member_staff:view",
    add: "library_member_staff:add",
    delete: "library_member_staff:delete",
  },
};

/** Student or staff library members: the member list and "add members" from candidates. */
export function LibraryMembersPage({ memberType }: { memberType: MemberType }) {
  const t = useTranslations("library");
  const can = useCan();
  const perms = PERMS[memberType];
  return (
    <RequirePermission perm={perms.view}>
      <PageHeader
        title={t(`members.title_${memberType}`)}
        description={t(`members.description_${memberType}`)}
      />
      <Tabs defaultValue="members" className="space-y-4">
        <TabsList>
          <TabsTrigger value="members">{t("members.members_tab")}</TabsTrigger>
          {can(perms.add) ? <TabsTrigger value="add">{t("members.add_tab")}</TabsTrigger> : null}
        </TabsList>
        <TabsContent value="members">
          <MembersTable memberType={memberType} />
        </TabsContent>
        {can(perms.add) ? (
          <TabsContent value="add">
            {memberType === "student" ? <StudentCandidates /> : <StaffCandidates />}
          </TabsContent>
        ) : null}
      </Tabs>
    </RequirePermission>
  );
}

function MembersTable({ memberType }: { memberType: MemberType }) {
  const t = useTranslations("library");
  const router = useRouter();
  const can = useCan();
  const perms = PERMS[memberType];
  const table = useDataTableState({ defaultSort: "name" });
  const [classSection, setClassSection] = useState<number | undefined>();
  const [active, setActive] = useState<string | undefined>();
  const query = useMembers(memberType, {
    ...table.params,
    class_section_id: memberType === "student" ? classSection : undefined,
    is_active: active === undefined ? undefined : active === "active",
  });
  const [surrendering, setSurrendering] = useState<Member | null>(null);
  const toggle = useLibraryMutation((member: Member) =>
    libraryApi.updateMember(member.id, { is_active: !member.is_active }),
  );
  const surrender = useLibraryMutation((id: number) => libraryApi.surrenderMember(id));

  const columns = useMemo<ColumnDef<Member>[]>(
    () => [
      {
        accessorKey: "card_no",
        header: t("fields.card_no"),
        enableSorting: true,
        cell: ({ row }) => (
          <span className="font-medium" dir="ltr">
            {row.original.card_no}
          </span>
        ),
      },
      {
        id: "name",
        accessorKey: "full_name",
        header: t("fields.name"),
        enableSorting: true,
        enableHiding: false,
        cell: ({ row }) => (
          <div className="min-w-0">
            <Link href={`/admin/library/members/${row.original.id}`} className="hover:underline">
              {row.original.full_name}
            </Link>
            <p className="text-xs text-muted-foreground">{row.original.member_code ?? ""}</p>
          </div>
        ),
      },
      ...(memberType === "student"
        ? [
            {
              accessorKey: "class_section",
              header: t("class_section"),
              cell: ({ row }) => row.original.class_section ?? "—",
            } as ColumnDef<Member>,
          ]
        : []),
      {
        accessorKey: "open_loans",
        header: t("members.books_out"),
        meta: { cellClassName: "tabular-nums" },
        cell: ({ row }) => (
          <span>
            {row.original.open_loans}
            {row.original.overdue_loans > 0 ? (
              <Badge variant="destructive" className="ms-2">
                {t("members.overdue_count", { count: row.original.overdue_loans })}
              </Badge>
            ) : null}
          </span>
        ),
      },
      {
        accessorKey: "unpaid_fines",
        header: t("members.unpaid_fines"),
        meta: { cellClassName: "text-end", headerClassName: "text-end" },
        cell: ({ row }) =>
          Number(row.original.unpaid_fines) > 0 ? (
            <Money value={row.original.unpaid_fines} className="text-destructive" />
          ) : (
            "—"
          ),
      },
      {
        accessorKey: "is_active",
        header: t("status"),
        meta: { csv: (row: Member) => (row.is_active ? t("active") : t("members.suspended")) },
        cell: ({ row }) =>
          row.original.is_active ? (
            <StatusBadge status="active" />
          ) : (
            <StatusBadge status="disabled" label={t("members.suspended")} />
          ),
      },
    ],
    [t, memberType],
  );

  return (
    <>
      <DataTable
        label={t(`members.title_${memberType}`)}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.id)}
        searchPlaceholder={t("members.search")}
        exportFileName={`library-${memberType}-members`}
        toolbar={
          <>
            {memberType === "student" ? (
              <ClassSectionFilter
                value={classSection}
                onChange={(v) => {
                  setClassSection(v);
                  table.resetPage();
                }}
              />
            ) : null}
            <FilterSelect
              label={t("status")}
              value={active}
              onChange={(v) => {
                setActive(v);
                table.resetPage();
              }}
              options={[
                { value: "active", label: t("active") },
                { value: "suspended", label: t("members.suspended") },
              ]}
            />
          </>
        }
        rowActions={(row) => (
          <RowActions
            actions={[
              {
                label: t("members.open"),
                icon: Eye,
                onSelect: () => router.push(`/admin/library/members/${row.id}`),
              },
              {
                label: row.is_active ? t("members.suspend") : t("members.reactivate"),
                icon: row.is_active ? PauseCircle : PlayCircle,
                hidden: !can(perms.add),
                onSelect: () =>
                  toggle.mutate(row, {
                    onSuccess: () =>
                      toast.success(
                        row.is_active ? t("members.suspended_done") : t("members.reactivated"),
                      ),
                  }),
              },
              {
                label: t("members.surrender"),
                icon: LogOut,
                destructive: true,
                hidden: !can(perms.delete),
                onSelect: () => setSurrendering(row),
              },
            ]}
          />
        )}
      />
      {surrendering ? (
        <ConfirmDialog
          open
          onOpenChange={(open) => !open && setSurrendering(null)}
          title={t("members.surrender_title", { name: surrendering.full_name })}
          description={t("members.surrender_description")}
          confirmLabel={t("members.surrender")}
          destructive
          pending={surrender.isPending}
          onConfirm={() =>
            surrender.mutate(surrendering.id, {
              onSuccess: () => {
                toast.success(t("members.surrendered"));
                setSurrendering(null);
              },
            })
          }
        />
      ) : null}
    </>
  );
}

/* --------------------------------- Add members --------------------------------- */

interface PendingAdd {
  personId: number;
  name: string;
}

function AddMemberDialog({
  memberType,
  pending,
  onClose,
}: {
  memberType: MemberType;
  pending: PendingAdd | null;
  onClose: () => void;
}) {
  const t = useTranslations("library");
  const form = useForm<MemberCardValues>({
    resolver: zodResolver(memberCardSchema),
    defaultValues: { card_no: "" },
  });
  const add = useLibraryMutation((body: { id: number; card_no: string | null }) =>
    memberType === "student"
      ? libraryApi.addStudentMember({ student_id: body.id, card_no: body.card_no })
      : libraryApi.addStaffMember({ staff_id: body.id, card_no: body.card_no }),
  );
  useEffect(() => {
    if (pending) form.reset({ card_no: "" });
  }, [pending, form]);
  return (
    <EntityFormDialog
      open={pending !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("members.add_title", { name: pending?.name ?? "" })}
      form={form}
      pending={add.isPending}
      submitLabel={t("members.add")}
      onSubmit={(values) =>
        pending &&
        add.mutate(
          { id: pending.personId, card_no: emptyToNull(values.card_no) },
          {
            onSuccess: (member) => {
              toast.success(t("members.added", { name: member.full_name, card: member.card_no }));
              onClose();
            },
            onError: (error) => applyServerErrors(error, form.setError, ["card_no"]),
          },
        )
      }
    >
      <TextField
        control={form.control}
        name="card_no"
        label={t("fields.card_no")}
        description={t("members.card_hint")}
        dir="ltr"
      />
    </EntityFormDialog>
  );
}

function MemberCell({ memberId, cardNo }: { memberId: number | null; cardNo: string | null }) {
  const t = useTranslations("library");
  if (memberId === null) return <span className="text-muted-foreground">—</span>;
  return (
    <Link href={`/admin/library/members/${memberId}`} className="hover:underline">
      <Badge variant="secondary">{t("members.member_card", { card: cardNo ?? "" })}</Badge>
    </Link>
  );
}

function StudentCandidates() {
  const t = useTranslations("library");
  const table = useDataTableState({ defaultSort: "name" });
  const [classSection, setClassSection] = useState<number | undefined>();
  const query = useStudentCandidates({ ...table.params, class_section_id: classSection });
  const [pending, setPending] = useState<PendingAdd | null>(null);
  const columns = useMemo<ColumnDef<StudentCandidate>[]>(
    () => [
      { accessorKey: "admission_no", header: t("fields.admission_no"), enableSorting: true },
      {
        id: "name",
        accessorKey: "full_name",
        header: t("fields.name"),
        enableSorting: true,
        enableHiding: false,
      },
      { accessorKey: "class_section", header: t("class_section") },
      {
        accessorKey: "roll_no",
        header: t("fields.roll_no"),
        enableSorting: true,
        cell: ({ row }) => row.original.roll_no ?? "—",
      },
      {
        id: "membership",
        header: t("members.membership"),
        meta: { csv: (row: StudentCandidate) => row.card_no ?? "" },
        cell: ({ row }) => (
          <MemberCell memberId={row.original.member_id} cardNo={row.original.card_no} />
        ),
      },
    ],
    [t],
  );
  return (
    <>
      <DataTable
        label={t("members.add_tab")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.student_id)}
        searchPlaceholder={t("members.search_students")}
        toolbar={
          <ClassSectionFilter
            value={classSection}
            onChange={(v) => {
              setClassSection(v);
              table.resetPage();
            }}
          />
        }
        rowActions={(row) =>
          row.member_id === null ? (
            <Button
              size="sm"
              variant="outline"
              onClick={() => setPending({ personId: row.student_id, name: row.full_name })}
            >
              <UserPlus data-icon="inline-start" aria-hidden />
              {t("members.add")}
            </Button>
          ) : null
        }
      />
      <AddMemberDialog memberType="student" pending={pending} onClose={() => setPending(null)} />
    </>
  );
}

function StaffCandidates() {
  const t = useTranslations("library");
  const table = useDataTableState({ defaultSort: "name" });
  const query = useStaffCandidates(table.params);
  const [pending, setPending] = useState<PendingAdd | null>(null);
  const columns = useMemo<ColumnDef<StaffCandidate>[]>(
    () => [
      { accessorKey: "employee_id", header: t("fields.employee_id"), enableSorting: true },
      {
        id: "name",
        accessorKey: "full_name",
        header: t("fields.name"),
        enableSorting: true,
        enableHiding: false,
      },
      {
        accessorKey: "department",
        header: t("fields.department"),
        cell: ({ row }) => row.original.department ?? "—",
      },
      {
        accessorKey: "designation",
        header: t("fields.designation"),
        cell: ({ row }) => row.original.designation ?? "—",
      },
      {
        id: "membership",
        header: t("members.membership"),
        meta: { csv: (row: StaffCandidate) => row.card_no ?? "" },
        cell: ({ row }) => (
          <MemberCell memberId={row.original.member_id} cardNo={row.original.card_no} />
        ),
      },
    ],
    [t],
  );
  return (
    <>
      <DataTable
        label={t("members.add_tab")}
        columns={columns}
        data={query.data}
        state={table}
        isLoading={query.isPending}
        isFetching={query.isFetching}
        error={query.error}
        onRetry={() => void query.refetch()}
        getRowId={(row) => String(row.staff_id)}
        searchPlaceholder={t("members.search_staff")}
        rowActions={(row) =>
          row.member_id === null ? (
            <Button
              size="sm"
              variant="outline"
              onClick={() => setPending({ personId: row.staff_id, name: row.full_name })}
            >
              <UserPlus data-icon="inline-start" aria-hidden />
              {t("members.add")}
            </Button>
          ) : null
        }
      />
      <AddMemberDialog memberType="staff" pending={pending} onClose={() => setPending(null)} />
    </>
  );
}
