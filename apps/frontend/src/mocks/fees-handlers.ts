/**
 * MSW handlers for the fees, payments and income/expense admin pages
 * (apps/backend/app/modules/{fees,payments,finance}). Money is kept as decimal strings; the
 * collection handler posts allocations against the invoice lines so balances move.
 */
import { http } from "msw";

import type { Entry, EntryPage, Head, LedgerKind } from "@/features/finance/schemas";
import type {
  CollectPaymentBody,
  FeeDiscount,
  FeeGroup,
  FeeStructure,
  FeeType,
  Invoice,
  InvoiceLine,
  InvoiceSummary,
  Payment,
  ReminderRule,
  StudentFeeAccount,
  StudentFeeSearchRow,
} from "@/features/fees/schemas";
import type { Gateway, OfflineSubmission, PaymentIntent } from "@/features/payments/schemas";

import {
  API,
  apiError,
  body,
  classSection,
  crud,
  currentYear,
  daysFromToday,
  fileResponse,
  idParam,
  isoNow,
  json,
  money,
  newId,
  noContent,
  notFound,
  paginate,
  pupils,
  route,
  scoped,
  today,
  type MockPupil,
} from "./module-kit";

const COLLECT = ["collect_fees:view", "search_due_fees:view", "fees_group_assign:view"];

function lineBalance(l: InvoiceLine): number {
  return (
    Number(l.amount) -
    Number(l.discount_amount) -
    Number(l.paid_amount) -
    Number(l.carried_forward_amount)
  );
}

function invoiceFor(p: MockPupil, index: number): Invoice {
  const year = currentYear();
  const id = 2000 + index;
  const lines: InvoiceLine[] = [
    ["Tuition fee", 1200, -10],
    ["Library fee", 150, 20],
  ].map(([description, amount, due], j) => {
    const paid = index % 3 === 0 ? Number(amount) : 0;
    return {
      id: id * 10 + j,
      invoice_id: id,
      kind: "fee",
      fee_type_id: 1801 + j,
      parent_line_id: null,
      description: String(description),
      amount: money(Number(amount)),
      discount_amount: "0.00",
      paid_amount: money(paid),
      carried_forward_amount: "0.00",
      balance: money(Number(amount) - paid),
      due_date: daysFromToday(Number(due)),
      fine_rule: { kind: "none" },
      accrued_fine: "0.00",
      is_overdue: Number(due) < 0 && paid === 0,
    };
  });
  return refreshTotals({
    id,
    invoice_no: `${year.name}/INV${String(index + 1).padStart(4, "0")}`,
    student_id: p.id,
    enrollment_id: p.enrollment_id,
    academic_year_id: year.id,
    kind: "regular",
    status: "active",
    fee_structure_id: 1901,
    fee_group_id: 1851,
    carried_from_year_id: null,
    title: "Annual fees",
    total_amount: "0.00",
    total_discount: "0.00",
    total_paid: "0.00",
    total_balance: "0.00",
    total_accrued_fine: "0.00",
    as_of: today(),
    lines,
    discounts: [],
    created_at: isoNow(),
  });
}

function refreshTotals(inv: Invoice): Invoice {
  for (const l of inv.lines) l.balance = money(lineBalance(l));
  const sum = (f: (l: InvoiceLine) => number) => money(inv.lines.reduce((a, l) => a + f(l), 0));
  inv.total_amount = sum((l) => Number(l.amount));
  inv.total_discount = sum((l) => Number(l.discount_amount));
  inv.total_paid = sum((l) => Number(l.paid_amount));
  inv.total_balance = sum(lineBalance);
  return inv;
}

const state = scoped(() => {
  const active = pupils().filter((p) => p.is_active);
  const types: FeeType[] = [
    {
      id: 1801,
      name: "Tuition fee",
      code: "TUITION",
      description: null,
      is_active: true,
      created_at: isoNow(),
    },
    {
      id: 1802,
      name: "Library fee",
      code: "LIBRARY",
      description: null,
      is_active: true,
      created_at: isoNow(),
    },
  ];
  const groups: FeeGroup[] = [
    { id: 1851, name: "Annual fees", description: null, is_active: true, created_at: isoNow() },
  ];
  const structures: FeeStructure[] = [
    {
      id: 1901,
      fee_group_id: 1851,
      fee_group_name: "Annual fees",
      academic_year_id: currentYear().id,
      class_id: 1,
      class_section_id: null,
      target_label: "Class 1",
      is_active: true,
      total_amount: "1350.00",
      assigned_count: active.length,
      lines: types.map((t, i) => ({
        id: 1950 + i,
        fee_type_id: t.id,
        fee_type_name: t.name,
        amount: i === 0 ? "1200.00" : "150.00",
        due_date: daysFromToday(i === 0 ? -10 : 20),
        fine_rule: { kind: "none" },
      })),
      created_at: isoNow(),
    },
  ];
  const discounts: FeeDiscount[] = [
    {
      id: 1981,
      name: "Sibling discount",
      code: "SIBLING",
      description: null,
      kind: "percentage",
      value: "10.00",
      fee_type_ids: [1801],
      valid_from: null,
      valid_until: null,
      max_uses: null,
      used_count: 0,
      is_active: true,
      created_at: isoNow(),
    },
  ];
  const invoices = active.map(invoiceFor);
  const payments: Payment[] = [];
  const rules: ReminderRule[] = [
    { id: 1991, kind: "before", days: 3, is_active: true, send_email: true, send_sms: false },
  ];
  const gateways: Gateway[] = (["stripe", "razorpay", "paypal"] as const).map((provider) => ({
    provider,
    display_name: { stripe: "Card (Stripe)", razorpay: "Razorpay", paypal: "PayPal" }[provider],
    is_enabled: false,
    is_configured: false,
    webhook_configured: false,
    mode: "test",
    webhook_url: `${API}/payments/webhooks/${provider}`,
    public_key: null,
  }));
  const offline: OfflineSubmission[] = [];
  const intents: PaymentIntent[] = [];
  const heads: Record<LedgerKind, Head[]> = {
    income: [
      { id: 2101, name: "Donations", description: null, is_active: true, created_at: isoNow() },
    ],
    expense: [
      { id: 2151, name: "Salaries", description: null, is_active: true, created_at: isoNow() },
      { id: 2152, name: "Utilities", description: null, is_active: true, created_at: isoNow() },
    ],
  };
  const entries: Record<LedgerKind, Entry[]> = {
    income: [],
    expense: [
      {
        id: 2201,
        head_id: 2152,
        head_name: "Utilities",
        name: "Electricity bill",
        invoice_no: "EB-1001",
        entry_date: today(),
        amount: "420.00",
        note: null,
        attachment_file_id: null,
        attachment_name: null,
        created_by_id: null,
        created_at: isoNow(),
      },
    ],
  };
  return {
    types,
    groups,
    structures,
    discounts,
    invoices,
    payments,
    rules,
    gateways,
    offline,
    intents,
    heads,
    entries,
  };
});

const pupil = (id: number) => pupils().find((p) => p.id === id);
const label = (p: MockPupil | undefined) =>
  p ? (classSection(p.class_section_id)?.label ?? null) : null;

function summary(inv: Invoice): InvoiceSummary {
  const p = pupil(inv.student_id);
  const next =
    inv.lines
      .filter((l) => lineBalance(l) > 0)
      .map((l) => l.due_date)
      .sort()[0] ?? null;
  return {
    id: inv.id,
    invoice_no: inv.invoice_no,
    student_id: inv.student_id,
    student_name: p?.full_name ?? "",
    admission_no: p?.admission_no ?? "",
    class_section_label: label(p) ?? "",
    academic_year_id: inv.academic_year_id,
    kind: inv.kind,
    status: inv.status,
    title: inv.title,
    total_amount: inv.total_amount,
    total_balance: inv.total_balance,
    next_due_date: next,
    created_at: inv.created_at,
  };
}

function account(studentId: number): StudentFeeAccount | null {
  const p = pupil(studentId);
  if (!p) return null;
  const invoices = state().invoices.filter(
    (i) => i.student_id === studentId && i.status === "active",
  );
  return {
    student_id: p.id,
    admission_no: p.admission_no,
    full_name: p.full_name,
    class_section_label: label(p),
    enrollment_id: p.enrollment_id,
    as_of: today(),
    total_balance: money(invoices.reduce((a, i) => a + Number(i.total_balance), 0)),
    total_accrued_fine: "0.00",
    invoices,
  };
}

function ledgerHandlers(kind: LedgerKind) {
  const plural = kind === "income" ? "incomes" : "expenses";
  return [
    ...crud<Head>(`/${kind}-heads`, () => state().heads[kind], {
      perm: {
        view: [`${kind}_head:view`, `${kind}:view`, `search_${kind}:view`],
        add: `${kind}_head:add`,
        edit: `${kind}_head:edit`,
        delete: `${kind}_head:delete`,
      },
      searchFields: ["name"],
      sortable: ["name", "id"],
      filter: (row, q) => q.get("is_active") !== "true" || row.is_active,
      create: (input) => ({
        id: newId(),
        name: String(input.name ?? ""),
        description: (input.description as string) || null,
        is_active: input.is_active !== false,
        created_at: isoNow(),
      }),
    }),
    http.get(
      `${API}/${plural}`,
      route([`${kind}:view`, `search_${kind}:view`], async ({ url }) => {
        const rows = state().entries[kind];
        const response = paginate(rows, url, { searchFields: ["name", "invoice_no"] });
        const page = (await response.json()) as EntryPage;
        return json({
          ...page,
          total_amount: money(rows.reduce((a, e) => a + Number(e.amount), 0)),
        });
      }),
    ),
    ...crud<Entry>(`/${plural}`, () => state().entries[kind], {
      perm: {
        view: `${kind}:view`,
        add: `${kind}:add`,
        edit: `${kind}:edit`,
        delete: `${kind}:delete`,
      },
      create: (input) => ({
        id: newId(),
        head_id: Number(input.head_id),
        head_name: state().heads[kind].find((h) => h.id === Number(input.head_id))?.name ?? "",
        name: String(input.name ?? ""),
        invoice_no: (input.invoice_no as string) || null,
        entry_date: String(input.entry_date ?? today()),
        amount: String(input.amount ?? "0.00"),
        note: (input.note as string) || null,
        attachment_file_id: (input.attachment_file_id as number) ?? null,
        attachment_name: null,
        created_by_id: null,
        created_at: isoNow(),
      }),
    }).slice(1),
  ];
}

export const feesHandlers = [
  ...crud<FeeType>("/fee-types", () => state().types, {
    perm: {
      view: ["fees_type:view", "fees_master:view", "fees_discount:view"],
      add: "fees_type:add",
      edit: "fees_type:edit",
      delete: "fees_type:delete",
    },
    searchFields: ["name", "code"],
    sortable: ["name", "code", "id"],
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      code: String(input.code ?? ""),
      description: (input.description as string) || null,
      is_active: input.is_active !== false,
      created_at: isoNow(),
    }),
  }),
  ...crud<FeeGroup>("/fee-groups", () => state().groups, {
    perm: {
      view: ["fees_group:view", "fees_master:view"],
      add: "fees_group:add",
      edit: "fees_group:edit",
      delete: "fees_group:delete",
    },
    searchFields: ["name"],
    sortable: ["name", "id"],
    create: (input) => ({
      id: newId(),
      name: String(input.name ?? ""),
      description: (input.description as string) || null,
      is_active: input.is_active !== false,
      created_at: isoNow(),
    }),
  }),
  ...crud<FeeStructure>("/fee-structures", () => state().structures, {
    perm: {
      view: "fees_master:view",
      add: "fees_master:add",
      edit: "fees_master:edit",
      delete: "fees_master:delete",
    },
    searchFields: ["fee_group_name", "target_label"],
  }),
  ...crud<FeeDiscount>("/fee-discounts", () => state().discounts, {
    perm: {
      view: ["fees_discount:view", "fees_discount_assign:edit"],
      add: "fees_discount:add",
      edit: "fees_discount:edit",
      delete: "fees_discount:delete",
    },
    searchFields: ["name", "code"],
    sortable: ["name", "code", "id"],
  }),
  http.get(
    `${API}/fee-invoices`,
    route(COLLECT, ({ url }) =>
      paginate(state().invoices.map(summary), url, {
        searchFields: ["student_name", "admission_no", "invoice_no"],
        filter: (row, q) =>
          (!q.get("student_id") || row.student_id === Number(q.get("student_id"))) &&
          (q.get("only_due") !== "true" || Number(row.total_balance) > 0),
      }),
    ),
  ),
  http.get(
    `${API}/fee-invoices/:id`,
    route(COLLECT, ({ params }) => {
      const inv = state().invoices.find((i) => i.id === idParam(params));
      return inv ? json(inv) : notFound("Invoice");
    }),
  ),
  http.get(
    `${API}/fee-collection/students`,
    route("collect_fees:view", ({ url }) =>
      paginate(
        pupils().map((p): StudentFeeSearchRow => ({
          student_id: p.id,
          enrollment_id: p.enrollment_id,
          admission_no: p.admission_no,
          full_name: p.full_name,
          class_section_label: label(p),
          total_balance: account(p.id)?.total_balance ?? "0.00",
          guardian_phone: p.guardian_phone,
        })),
        url,
        { searchFields: ["full_name", "admission_no", "guardian_phone"] },
      ),
    ),
  ),
  http.get(
    `${API}/fee-collection/students/:id`,
    route("collect_fees:view", ({ params }) => {
      const acc = account(idParam(params));
      return acc ? json(acc) : notFound("Student");
    }),
  ),
  http.post(
    `${API}/fee-payments`,
    route("collect_fees:add", async ({ request, account: user }) => {
      const input = await body<CollectPaymentBody>(request);
      const s = state();
      const p = pupil(input.student_id);
      if (!p) return notFound("Student");
      const allocations = [];
      let total = 0;
      for (const a of input.allocations) {
        const line = s.invoices.flatMap((i) => i.lines).find((l) => l.id === a.line_id);
        if (!line) return apiError(422, "unknown_lines", "Unknown invoice line");
        const amount = Number(a.amount);
        if (amount > lineBalance(line) + 0.001) {
          return apiError(422, "over_allocation", "The amount exceeds the balance of a line");
        }
        line.paid_amount = money(Number(line.paid_amount) + amount);
        total += amount;
        allocations.push({
          id: newId(),
          invoice_line_id: line.id,
          amount: money(amount),
          description: line.description,
          invoice_id: line.invoice_id,
          kind: line.kind,
        });
      }
      s.invoices.forEach(refreshTotals);
      const payment: Payment = {
        id: newId(),
        receipt_no: `${currentYear().name}/${String(s.payments.length + 1).padStart(6, "0")}`,
        academic_year_id: currentYear().id,
        student_id: p.id,
        student_name: p.full_name,
        admission_no: p.admission_no,
        class_section_label: label(p),
        amount: money(total),
        allocated_amount: money(total),
        unallocated_amount: "0.00",
        currency: "USD",
        method: input.method,
        source: "counter",
        status: "completed",
        reference: input.reference ?? null,
        note: input.note ?? null,
        paid_at: isoNow(),
        collected_by_id: user.id,
        collected_by_name: user.full_name,
        provider: null,
        provider_payment_id: null,
        reversed_at: null,
        reversal_reason: null,
        allocations,
        created_at: isoNow(),
      };
      s.payments.unshift(payment);
      return json(payment, 201);
    }),
  ),
  http.get(
    `${API}/fee-payments`,
    route(["search_fees_payment:view", "collect_fees:view"], ({ url }) =>
      paginate(state().payments, url, {
        searchFields: ["receipt_no", "student_name", "admission_no"],
      }),
    ),
  ),
  http.get(
    `${API}/fee-payments/:id/receipt`,
    route(["search_fees_payment:view", "collect_fees:view"], ({ params, url }) => {
      const payment = state().payments.find((p) => p.id === idParam(params));
      if (!payment) return notFound("Payment");
      if (url.searchParams.get("format") === "html") {
        return new Response(
          `<html><body><h1>Receipt ${payment.receipt_no}</h1><p>${payment.amount}</p></body></html>`,
          {
            headers: { "Content-Type": "text/html; charset=utf-8" },
          },
        );
      }
      return fileResponse("pdf", `receipt-${payment.receipt_no.replace("/", "-")}.pdf`);
    }),
  ),
  http.get(
    `${API}/fee-payments/:id`,
    route(["search_fees_payment:view", "collect_fees:view"], ({ params }) => {
      const payment = state().payments.find((p) => p.id === idParam(params));
      return payment ? json(payment) : notFound("Payment");
    }),
  ),
  http.post(
    `${API}/fee-payments/:id/reverse`,
    route("collect_fees:delete", async ({ request, params }) => {
      const s = state();
      const payment = s.payments.find((p) => p.id === idParam(params));
      if (!payment) return notFound("Payment");
      const { reason = "" } = await body<{ reason?: string }>(request);
      for (const a of payment.allocations) {
        const line = s.invoices.flatMap((i) => i.lines).find((l) => l.id === a.invoice_line_id);
        if (line) line.paid_amount = money(Number(line.paid_amount) - Number(a.amount));
      }
      s.invoices.forEach(refreshTotals);
      Object.assign(payment, {
        status: "reversed",
        reversed_at: isoNow(),
        reversal_reason: reason,
      });
      return json(payment);
    }),
  ),
  http.get(
    `${API}/fee-reminders/rules`,
    route("fees_reminder:view", () => json(state().rules)),
  ),
  http.put(
    `${API}/fee-reminders/rules`,
    route("fees_reminder:edit", async ({ request }) => {
      const { rules = [] } = await body<{ rules?: ReminderRule[] }>(request);
      state().rules = rules.map((r) => ({ ...r, id: r.id ?? newId() }));
      return json(state().rules);
    }),
  ),
  http.post(
    `${API}/fee-reminders/run`,
    route("fees_reminder:edit", () =>
      json({ run_on: today(), lines: 0, students: 0, emails: 0, sms: 0 }),
    ),
  ),
  http.post(
    `${API}/fee-carry-forward/preview`,
    route("fees_carry_forward:view", () => json({ rows: [], total_balance: "0.00", carriable: 0 })),
  ),
  // payments
  http.get(
    `${API}/payments/gateways`,
    route("payment_method:view", () => json(state().gateways)),
  ),
  http.patch(
    `${API}/payments/gateways/:provider`,
    route("payment_method:edit", () =>
      apiError(409, "provider_not_configured", "Add the provider credentials to the server first"),
    ),
  ),
  http.get(
    `${API}/payments/intents`,
    route(["search_fees_payment:view", "online_fees_collection_report:view"], ({ url }) =>
      paginate(state().intents, url),
    ),
  ),
  http.get(
    `${API}/offline-payments`,
    route("offline_bank_payment:view", ({ url }) =>
      paginate(state().offline, url, {
        filter: (row, q) => !q.get("status") || row.status === q.get("status"),
      }),
    ),
  ),
  http.delete(
    `${API}/fee-invoices/:id`,
    route("fees_group_assign:edit", () => noContent()),
  ),
  ...ledgerHandlers("income"),
  ...ledgerHandlers("expense"),
];
