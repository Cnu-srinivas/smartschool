"use client";

import { useTranslations } from "next-intl";
import { useMemo, useState, type FormEvent } from "react";

import { DatePicker } from "@/components/form";
import { Money } from "@/components/money";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";

import { addMoney, compareMoney, fromCents, isMoney, isPositive, toCents } from "../money";
import {
  COUNTER_METHODS,
  type CollectPaymentBody,
  type InvoiceLine,
  type PaymentMethod,
} from "../schemas";

const AMOUNT_RE = /^\d*(\.\d{0,2})?$/;

interface RowState {
  selected: boolean;
  amount: string;
  fine: string;
}

export interface AllocationLine extends InvoiceLine {
  invoice_title: string;
}

/** Outstanding fine for a fee line: accrued (not yet posted) + unpaid posted fine lines. */
export function fineDue(line: InvoiceLine, all: readonly InvoiceLine[]): string {
  const posted = all
    .filter((l) => l.kind === "fine" && l.parent_line_id === line.id)
    .map((l) => l.balance);
  return addMoney(line.accrued_fine, ...posted);
}

export function AllocationForm({
  studentId,
  lines,
  pending = false,
  onSubmit,
}: {
  studentId: number;
  lines: readonly AllocationLine[];
  pending?: boolean;
  onSubmit: (body: CollectPaymentBody) => void;
}) {
  const t = useTranslations("fees");
  const payable = useMemo(
    () => lines.filter((l) => isPositive(l.balance) || isPositive(l.accrued_fine)),
    [lines],
  );
  const [rows, setRows] = useState<Record<number, RowState>>({});
  const [method, setMethod] = useState<PaymentMethod>("cash");
  const [reference, setReference] = useState("");
  const [paidOn, setPaidOn] = useState<string | null>(null);
  const [note, setNote] = useState("");

  const row = (id: number): RowState => rows[id] ?? { selected: false, amount: "", fine: "" };
  const update = (id: number, patch: Partial<RowState>) =>
    setRows((current) => ({ ...current, [id]: { ...row(id), ...patch } }));

  const fines = useMemo(() => {
    const map: Record<number, string> = {};
    for (const l of payable) map[l.id] = l.kind === "fine" ? "0.00" : fineDue(l, lines);
    return map;
  }, [payable, lines]);

  const errors: Record<number, string> = {};
  let totalCents = 0n;
  for (const l of payable) {
    const r = row(l.id);
    if (!r.selected) continue;
    const amount = r.amount || "0";
    const fine = r.fine || "0";
    if (!isMoney(amount) || !isMoney(fine)) errors[l.id] = t("collect.invalid_amount");
    else if (compareMoney(amount, l.balance) > 0) errors[l.id] = t("collect.exceeds_balance");
    else if (compareMoney(fine, fines[l.id] ?? "0") > 0) errors[l.id] = t("collect.exceeds_fine");
    else totalCents += toCents(amount) + toCents(fine);
  }
  const total = fromCents(totalCents);
  const needsReference = method === "cheque" || method === "bank_transfer";
  const hasErrors = Object.keys(errors).length > 0;
  const canSubmit =
    !pending && !hasErrors && totalCents > 0n && (!needsReference || reference.trim() !== "");

  const selectAll = () =>
    setRows(
      Object.fromEntries(
        payable.map((l) => [l.id, { selected: true, amount: l.balance, fine: fines[l.id] ?? "" }]),
      ),
    );

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!canSubmit) return;
    const allocations = payable
      .filter((l) => row(l.id).selected)
      .map((l) => ({
        line_id: l.id,
        amount: fromCents(toCents(row(l.id).amount)),
        fine_amount: fromCents(toCents(row(l.id).fine)),
      }))
      .filter((a) => isPositive(a.amount) || isPositive(a.fine_amount));
    onSubmit({
      student_id: studentId,
      method,
      reference: reference.trim() || null,
      paid_on: paidOn,
      note: note.trim() || null,
      allocations,
      expected_total: total,
    });
  };

  if (payable.length === 0) {
    return <p className="text-sm text-muted-foreground">{t("collect.nothing_due")}</p>;
  }

  return (
    <form onSubmit={submit} className="space-y-4" aria-label={t("collect.form_label")}>
      <div className="flex justify-end">
        <Button type="button" variant="outline" size="sm" onClick={selectAll}>
          {t("collect.pay_all")}
        </Button>
      </div>
      <Table aria-label={t("collect.lines")}>
        <TableHeader>
          <TableRow>
            <TableHead className="w-10" />
            <TableHead>{t("collect.item")}</TableHead>
            <TableHead className="text-end">{t("balance")}</TableHead>
            <TableHead className="text-end">{t("collect.fine_due")}</TableHead>
            <TableHead>{t("collect.pay_amount")}</TableHead>
            <TableHead>{t("collect.pay_fine")}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {payable.map((l) => {
            const r = row(l.id);
            const fineAvailable = isPositive(fines[l.id]);
            return (
              <TableRow key={l.id} data-state={r.selected ? "selected" : undefined}>
                <TableCell>
                  <Checkbox
                    aria-label={t("collect.select_line", { name: l.description })}
                    checked={r.selected}
                    onCheckedChange={(on) =>
                      update(
                        l.id,
                        on === true
                          ? { selected: true, amount: r.amount || l.balance, fine: r.fine }
                          : { selected: false },
                      )
                    }
                  />
                </TableCell>
                <TableCell>
                  <div className="font-medium">{l.description}</div>
                  <div className="text-xs text-muted-foreground">
                    {l.invoice_title} · {l.due_date}
                    {l.is_overdue ? ` · ${t("overdue")}` : ""}
                  </div>
                  {errors[l.id] ? (
                    <p role="alert" className="text-xs text-destructive">
                      {errors[l.id]}
                    </p>
                  ) : null}
                </TableCell>
                <TableCell className="text-end">
                  <Money value={l.balance} />
                </TableCell>
                <TableCell className="text-end">
                  {fineAvailable ? <Money value={fines[l.id]} /> : "—"}
                </TableCell>
                <TableCell>
                  <Input
                    aria-label={t("collect.amount_for", { name: l.description })}
                    inputMode="decimal"
                    dir="ltr"
                    className="w-28 tabular-nums"
                    disabled={!r.selected}
                    value={r.amount}
                    aria-invalid={Boolean(errors[l.id])}
                    onChange={(e) => {
                      const v = e.target.value.replace(/,/g, "");
                      if (AMOUNT_RE.test(v)) update(l.id, { amount: v });
                    }}
                  />
                </TableCell>
                <TableCell>
                  {fineAvailable ? (
                    <Input
                      aria-label={t("collect.fine_for", { name: l.description })}
                      inputMode="decimal"
                      dir="ltr"
                      className="w-24 tabular-nums"
                      disabled={!r.selected}
                      value={r.fine}
                      onChange={(e) => {
                        const v = e.target.value.replace(/,/g, "");
                        if (AMOUNT_RE.test(v)) update(l.id, { fine: v });
                      }}
                    />
                  ) : null}
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
        <TableFooter>
          <TableRow>
            <TableCell colSpan={4} className="text-end font-medium">
              {t("total")}
            </TableCell>
            <TableCell colSpan={2} data-testid="allocation-total">
              <Money value={total} className="font-semibold" />
            </TableCell>
          </TableRow>
        </TableFooter>
      </Table>
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="space-y-2">
          <Label htmlFor="collect-method">{t("method")}</Label>
          <Select value={method} onValueChange={(v) => setMethod(v as PaymentMethod)}>
            <SelectTrigger id="collect-method" className="w-full">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {COUNTER_METHODS.map((m) => (
                <SelectItem key={m} value={m}>
                  {t(`methods.${m}`)}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-2">
          <Label htmlFor="collect-reference">
            {t("reference")}
            {needsReference ? " *" : ""}
          </Label>
          <Input
            id="collect-reference"
            value={reference}
            maxLength={100}
            onChange={(e) => setReference(e.target.value)}
          />
        </div>
        <div className="space-y-2">
          <Label htmlFor="collect-paid-on">{t("collect.paid_on")}</Label>
          <DatePicker id="collect-paid-on" value={paidOn} onChange={setPaidOn} />
        </div>
      </div>
      <div className="space-y-2">
        <Label htmlFor="collect-note">{t("note")}</Label>
        <Textarea
          id="collect-note"
          rows={2}
          maxLength={1000}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      </div>
      <div className="flex justify-end">
        <Button type="submit" disabled={!canSubmit}>
          {t("collect.submit", { total })}
        </Button>
      </div>
    </form>
  );
}
