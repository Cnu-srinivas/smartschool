"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTranslations } from "next-intl";
import { useEffect, useId, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import {
  DateField,
  EntityFormDialog,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { Money } from "@/components/money";
import { Input } from "@/components/ui/input";
import { isApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";

import { useSubmitOfflinePayment } from "../api";
import { offlineTotal } from "../fees";
import { offlinePaymentSchema, type InvoiceLine, type OfflinePaymentValues } from "../schemas";

const SLIP_ACCEPT = ".pdf,.jpg,.jpeg,.png,.webp";

const EMPTY: OfflinePaymentValues = {
  paid_on: "",
  reference: "",
  bank_from: "",
  bank_account_to: "",
  note: "",
};

/**
 * Bank-transfer proof: the payer states how much of each line they paid and uploads the slip;
 * staff approve or reject it (fees module). The server re-checks every amount.
 */
export function OfflinePaymentDialog({
  open,
  onOpenChange,
  studentId,
  lines,
  selected,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  studentId: number;
  lines: InvoiceLine[];
  selected: ReadonlySet<number>;
}) {
  const t = useTranslations("portal.fees");
  const tErrors = useTranslations("errors");
  const fileId = useId();
  const mutation = useSubmitOfflinePayment(studentId);
  const [amounts, setAmounts] = useState<Record<number, string>>({});
  const [file, setFile] = useState<File | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [linesError, setLinesError] = useState<string | null>(null);
  const form = useForm<OfflinePaymentValues>({
    resolver: zodResolver(offlinePaymentSchema),
    defaultValues: EMPTY,
  });
  const chosen = lines.filter((line) => selected.has(line.id));

  useEffect(() => {
    if (!open) return;
    form.reset(EMPTY);
    setFile(null);
    setFileError(null);
    setLinesError(null);
    setAmounts(Object.fromEntries(chosen.map((line) => [line.id, line.balance])));
    // `chosen` is derived from props that only change while the dialog is closed.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, form]);

  const { total, invalid } = offlineTotal(chosen, amounts);

  const onSubmit = (values: OfflinePaymentValues) => {
    const allocations = chosen
      .filter((line) => (amounts[line.id] ?? "").trim() !== "")
      .map((line) => ({ line_id: line.id, amount: (amounts[line.id] ?? "").trim() }));
    let ok = true;
    if (!file) {
      setFileError(t("slip_required"));
      ok = false;
    }
    if (invalid.length > 0 || allocations.length === 0) {
      setLinesError(t("lines_invalid"));
      ok = false;
    }
    if (!ok || !file) return;
    const fields: Record<string, string> = {
      amount: total,
      paid_on: values.paid_on,
      reference: values.reference,
      lines: JSON.stringify(allocations),
    };
    if (values.bank_from) fields.bank_from = values.bank_from;
    if (values.bank_account_to) fields.bank_account_to = values.bank_account_to;
    if (values.note) fields.note = values.note;
    mutation.mutate(
      { file, fields },
      {
        onSuccess: () => {
          toast.success(t("slip_submitted"));
          onOpenChange(false);
        },
        onError: (error) => {
          if (!isApiError(error)) return void toast.error(tErrors("generic"));
          if (error.code === "file_rejected") return setFileError(error.message);
          const mapped = applyServerErrors(error, form.setError, [
            "paid_on",
            "reference",
            "bank_from",
            "bank_account_to",
            "note",
          ]);
          if (!mapped) toast.error(error.message);
        },
      },
    );
  };

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("upload_slip")}
      description={t("upload_slip_description")}
      form={form}
      onSubmit={onSubmit}
      pending={mutation.isPending}
      submitLabel={t("submit_slip")}
      className="sm:max-w-xl"
    >
      <fieldset className="space-y-2">
        <legend className="text-sm font-medium">{t("allocations")}</legend>
        <ul className="space-y-2">
          {chosen.map((line) => {
            const id = `offline-line-${line.id}`;
            const bad = invalid.includes(line.id);
            return (
              <li key={line.id} className="flex items-center justify-between gap-3">
                <label htmlFor={id} className="min-w-0 text-sm">
                  <span className="block truncate">{line.description}</span>
                  <span className="text-xs text-muted-foreground">
                    {t("balance")}: <Money value={line.balance} />
                  </span>
                </label>
                <Input
                  id={id}
                  inputMode="decimal"
                  dir="ltr"
                  className={cn("w-32 text-end", bad && "border-destructive")}
                  aria-invalid={bad}
                  value={amounts[line.id] ?? ""}
                  onChange={(event) => {
                    setLinesError(null);
                    setAmounts((prev) => ({ ...prev, [line.id]: event.target.value }));
                  }}
                />
              </li>
            );
          })}
        </ul>
        <p className="flex justify-between text-sm font-medium">
          <span>{t("total")}</span>
          <Money value={total} />
        </p>
        {linesError ? (
          <p className="text-sm text-destructive" role="alert">
            {linesError}
          </p>
        ) : null}
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="paid_on" label={t("paid_on")} required />
        <TextField control={form.control} name="reference" label={t("reference")} required />
        <TextField control={form.control} name="bank_from" label={t("bank_from")} />
        <TextField control={form.control} name="bank_account_to" label={t("bank_account_to")} />
      </div>
      <TextareaField control={form.control} name="note" label={t("note")} rows={2} />
      <div className="space-y-2">
        <label htmlFor={fileId} className="text-sm font-medium">
          {t("slip_file")} <span className="text-destructive">*</span>
        </label>
        <Input
          id={fileId}
          type="file"
          accept={SLIP_ACCEPT}
          aria-invalid={Boolean(fileError)}
          onChange={(event) => {
            setFileError(null);
            setFile(event.target.files?.[0] ?? null);
          }}
        />
        {fileError ? (
          <p className="text-sm text-destructive" role="alert">
            {fileError}
          </p>
        ) : (
          <p className="text-xs text-muted-foreground">{t("slip_hint")}</p>
        )}
      </div>
    </EntityFormDialog>
  );
}
