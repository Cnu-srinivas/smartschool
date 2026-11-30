"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Search } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { useForm, useWatch } from "react-hook-form";

import {
  AsyncSelectField,
  DateField,
  EntityFormDialog,
  MoneyField,
  SelectField,
  TextField,
  TextareaField,
  applyServerErrors,
  type AsyncOption,
} from "@/components/form";
import { Button } from "@/components/ui/button";
import { isApiError } from "@/lib/api-client";

import { libraryApi } from "../api";
import {
  emptyToNull,
  issueFormSchema,
  lostFormSchema,
  returnFormSchema,
  waiveFormSchema,
  type CopyLookup,
  type IssueFormValues,
  type Loan,
  type LostFormValues,
  type Member,
  type ReturnFormValues,
  type WaiveFormValues,
} from "../schemas";
import { CopyStatusBadge } from "./common";

type SetError = (error: unknown) => void;

export function memberOption(member: Member): AsyncOption {
  return {
    value: member.id,
    label: `${member.full_name} (${member.card_no})`,
    description: [member.member_code, member.class_section].filter(Boolean).join(" · "),
  };
}

/* ---------------------------------- Issue ---------------------------------- */

const EMPTY_ISSUE = { code: "", due_on: null, note: "" };

export function IssueDialog({
  open,
  onOpenChange,
  member,
  pending,
  onSubmit,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Pre-selected member (member page); otherwise the librarian searches. */
  member?: Member | null;
  pending: boolean;
  onSubmit: (body: Record<string, unknown>, setError: SetError) => void;
}) {
  const t = useTranslations("library");
  const form = useForm<IssueFormValues>({
    resolver: zodResolver(issueFormSchema),
    defaultValues: { ...EMPTY_ISSUE, member_id: member?.id } as IssueFormValues,
  });
  const [lookup, setLookup] = useState<CopyLookup | null>(null);
  const [lookupError, setLookupError] = useState<string | null>(null);
  const code = useWatch({ control: form.control, name: "code" });

  useEffect(() => {
    if (open) {
      form.reset({ ...EMPTY_ISSUE, member_id: member?.id } as IssueFormValues);
      setLookup(null);
      setLookupError(null);
    }
  }, [open, member, form]);

  useEffect(() => {
    setLookup((current) => (current && current.accession_no !== code ? null : current));
  }, [code]);

  const check = async () => {
    const value = form.getValues("code").trim();
    if (!value) return;
    setLookupError(null);
    try {
      setLookup(await libraryApi.lookupCopy(value));
    } catch (error) {
      setLookup(null);
      setLookupError(isApiError(error) ? error.message : t("issue.lookup_failed"));
    }
  };

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("issue.title")}
      description={t("issue.description")}
      form={form}
      pending={pending}
      submitLabel={t("issue.submit")}
      onSubmit={(values) =>
        onSubmit(
          {
            member_id: values.member_id,
            code: values.code.trim(),
            due_on: values.due_on,
            note: emptyToNull(values.note),
          },
          (error) => applyServerErrors(error, form.setError, ["member_id", "code", "due_on"]),
        )
      }
    >
      {member ? (
        <p className="rounded-md border bg-muted/40 px-3 py-2 text-sm">
          {t("issue.to_member", { name: member.full_name, card: member.card_no })}
        </p>
      ) : (
        <AsyncSelectField<IssueFormValues, "member_id", Member>
          control={form.control}
          name="member_id"
          label={t("issue.member")}
          required
          endpoint="/library/members"
          params={{ is_active: true }}
          toOption={memberOption}
          placeholder={t("issue.member_placeholder")}
        />
      )}
      <div className="space-y-1">
        <div className="flex items-end gap-2">
          <TextField
            control={form.control}
            name="code"
            label={t("issue.code")}
            required
            className="flex-1"
            dir="ltr"
            autoComplete="off"
          />
          <Button
            type="button"
            variant="outline"
            onClick={() => void check()}
            aria-label={t("issue.check")}
          >
            <Search aria-hidden />
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">{t("issue.code_hint")}</p>
      </div>
      {lookup ? (
        <div className="flex items-center justify-between gap-2 rounded-md border px-3 py-2 text-sm">
          <div className="min-w-0">
            <p className="truncate font-medium">{lookup.book_title}</p>
            <p className="text-xs text-muted-foreground">
              {[lookup.author, lookup.rack_no ? t("issue.rack", { rack: lookup.rack_no }) : null]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
          <CopyStatusBadge status={lookup.status} />
        </div>
      ) : lookupError ? (
        <p className="text-sm text-destructive" role="alert">
          {lookupError}
        </p>
      ) : null}
      <DateField
        control={form.control}
        name="due_on"
        label={t("fields.due_on")}
        description={t("issue.due_hint")}
      />
      <TextField control={form.control} name="note" label={t("fields.note")} />
    </EntityFormDialog>
  );
}

/* ---------------------------------- Return ---------------------------------- */

const EMPTY_RETURN: ReturnFormValues = {
  returned_on: null,
  condition: "good",
  damage_charge: "",
  note: "",
};

export function ReturnDialog({
  loan,
  pending,
  onClose,
  onSubmit,
}: {
  loan: Loan | null;
  pending: boolean;
  onClose: () => void;
  onSubmit: (body: Record<string, unknown>, setError: SetError) => void;
}) {
  const t = useTranslations("library");
  const form = useForm<ReturnFormValues>({
    resolver: zodResolver(returnFormSchema),
    defaultValues: EMPTY_RETURN,
  });
  const condition = useWatch({ control: form.control, name: "condition" });
  useEffect(() => {
    if (loan) form.reset(EMPTY_RETURN);
  }, [loan, form]);
  return (
    <EntityFormDialog
      open={loan !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("return.title")}
      description={
        loan
          ? t("return.description", {
              title: loan.book_title,
              accession: loan.accession_no,
              member: loan.member_name,
            })
          : undefined
      }
      form={form}
      pending={pending}
      submitLabel={t("return.submit")}
      onSubmit={(values) =>
        onSubmit(
          {
            returned_on: values.returned_on,
            condition: values.condition,
            damage_charge:
              values.condition === "damaged" && values.damage_charge !== ""
                ? values.damage_charge
                : null,
            note: emptyToNull(values.note),
          },
          (error) => applyServerErrors(error, form.setError, ["returned_on", "damage_charge"]),
        )
      }
    >
      {loan && loan.days_overdue > 0 ? (
        <p className="rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm">
          {t("return.overdue_notice", { days: loan.days_overdue })}
        </p>
      ) : null}
      <DateField
        control={form.control}
        name="returned_on"
        label={t("fields.returned_on")}
        description={t("return.date_hint")}
      />
      <SelectField
        control={form.control}
        name="condition"
        label={t("return.condition")}
        options={[
          { value: "good", label: t("return.good") },
          { value: "damaged", label: t("return.damaged") },
        ]}
      />
      {condition === "damaged" ? (
        <MoneyField control={form.control} name="damage_charge" label={t("return.damage_charge")} />
      ) : null}
      <TextField control={form.control} name="note" label={t("fields.note")} />
    </EntityFormDialog>
  );
}

/* ----------------------------------- Lost ----------------------------------- */

const EMPTY_LOST: LostFormValues = { reported_on: null, charge: "", note: "" };

export function LostDialog({
  loan,
  pending,
  onClose,
  onSubmit,
}: {
  loan: Loan | null;
  pending: boolean;
  onClose: () => void;
  onSubmit: (body: Record<string, unknown>, setError: SetError) => void;
}) {
  const t = useTranslations("library");
  const form = useForm<LostFormValues>({
    resolver: zodResolver(lostFormSchema),
    defaultValues: EMPTY_LOST,
  });
  useEffect(() => {
    if (loan) form.reset(EMPTY_LOST);
  }, [loan, form]);
  return (
    <EntityFormDialog
      open={loan !== null}
      onOpenChange={(open) => !open && onClose()}
      title={t("lost.title")}
      description={loan ? t("lost.description", { title: loan.book_title }) : undefined}
      form={form}
      pending={pending}
      submitLabel={t("lost.submit")}
      onSubmit={(values) =>
        onSubmit(
          {
            reported_on: values.reported_on,
            charge: values.charge === "" ? null : values.charge,
            note: emptyToNull(values.note),
          },
          (error) => applyServerErrors(error, form.setError, ["reported_on", "charge"]),
        )
      }
    >
      <DateField control={form.control} name="reported_on" label={t("lost.reported_on")} />
      <MoneyField
        control={form.control}
        name="charge"
        label={t("lost.charge")}
        description={t("lost.charge_hint")}
      />
      <TextField control={form.control} name="note" label={t("fields.note")} />
    </EntityFormDialog>
  );
}

/* ----------------------------------- Waive ----------------------------------- */

export function WaiveDialog({
  open,
  pending,
  onClose,
  onSubmit,
}: {
  open: boolean;
  pending: boolean;
  onClose: () => void;
  onSubmit: (reason: string) => void;
}) {
  const t = useTranslations("library");
  const form = useForm<WaiveFormValues>({
    resolver: zodResolver(waiveFormSchema),
    defaultValues: { reason: "" },
  });
  useEffect(() => {
    if (open) form.reset({ reason: "" });
  }, [open, form]);
  return (
    <EntityFormDialog
      open={open}
      onOpenChange={(next) => !next && onClose()}
      title={t("fines.waive_title")}
      form={form}
      pending={pending}
      submitLabel={t("fines.waive")}
      onSubmit={(values) => onSubmit(values.reason.trim())}
    >
      <TextareaField
        control={form.control}
        name="reason"
        label={t("fines.waive_reason")}
        required
      />
    </EntityFormDialog>
  );
}
