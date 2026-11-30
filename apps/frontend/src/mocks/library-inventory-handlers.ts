/**
 * MSW handlers for the library and inventory pages (apps/backend/app/modules/library and
 * .../inventory) and the portal library. Small in-memory data shaped like the API responses.
 */
import { http } from "msw";

import type {
  Category,
  Issue,
  Item,
  Movement,
  MovementType,
  RecipientOption,
  StockEntry,
  Store,
  Supplier,
} from "@/features/inventory/schemas";
import type {
  Book,
  BookCopy,
  BookDetail,
  Fine,
  Loan,
  Member,
  MemberType,
  Policy,
} from "@/features/library/schemas";

import { db, tokens, type MockAccount } from "./db";
import {
  API,
  apiError,
  body,
  classSection,
  crud,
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
  referenceData,
  route,
  scoped,
  today,
} from "./module-kit";

const L = `${API}/library`;
const INV = `${API}/inventory`;

/* ------------------------------------ library ------------------------------------ */

type MockCopy = Omit<BookCopy, "current_loan" | "has_history">;
type MockBook = Omit<Book, "total_copies" | "available_copies" | "issued_copies">;

const KIDS: [number, string, string, number][] = [
  [101, "Aisha Khan", "ADM0101", 140],
  [102, "Layla Haddad", "ADM0102", 140],
  [103, "Karim Haddad", "ADM0103", 111],
];

const library = scoped(() => {
  const books: MockBook[] = [
    ["Introduction to Physics", "R. Feynman", "Physics", "R-12", "450.00"],
    ["Mathematics Grade 5", "S. Rao", "Mathematics", "R-3", "120.00"],
    ["World Atlas", "National Geographic", "Geography", "R-7", "300.00"],
    ["The Little Prince", "A. de Saint-Exupéry", "Literature", "R-1", "80.00"],
  ].map(([title, author, subject, rack, price], i) => ({
    id: 401 + i,
    title: title as string,
    author: author as string,
    publisher: null,
    isbn: null,
    subject: subject as string,
    rack_no: rack as string,
    price: price as string,
    acquired_on: daysFromToday(-300 + i * 20),
    description: null,
    is_active: true,
    created_at: isoNow(),
  }));
  const copies: MockCopy[] = books.flatMap((b, i) =>
    Array.from({ length: 2 + (i % 2) }, (_, j) => ({
      id: 4100 + i * 10 + j,
      book_id: b.id,
      accession_no: `A${String(4100 + i * 10 + j).padStart(6, "0")}`,
      barcode: null,
      status: "available" as const,
      acquired_on: b.acquired_on,
      price: null,
      note: null,
      created_at: isoNow(),
    })),
  );
  const staff = referenceData().staff;
  const members: Member[] = [
    ...KIDS.map(([id, name, adm, cs], i) => ({
      id: 4501 + i,
      member_type: "student" as const,
      student_id: id,
      staff_id: null,
      card_no: `LS${String(4501 + i).padStart(5, "0")}`,
      is_active: true,
      joined_on: daysFromToday(-120),
      note: null,
      full_name: name,
      member_code: adm,
      class_section: classSection(cs)?.label ?? null,
      person_active: true,
      open_loans: 0,
      overdue_loans: 0,
      unpaid_fines: "0.00",
    })),
    ...staff.slice(0, 2).map((s, i) => ({
      id: 4601 + i,
      member_type: "staff" as const,
      student_id: null,
      staff_id: s.id,
      card_no: `LT${String(4601 + i).padStart(5, "0")}`,
      is_active: true,
      joined_on: daysFromToday(-200),
      note: null,
      full_name: s.full_name,
      member_code: s.employee_id,
      class_section: null,
      person_active: true,
      open_loans: 0,
      overdue_loans: 0,
      unpaid_fines: "0.00",
    })),
  ];
  const policies: Policy[] = [
    {
      member_type: "student",
      max_books: 3,
      loan_days: 14,
      max_renewals: 1,
      fine_per_day: "1.00",
      max_fine: "20.00",
      card_prefix: "LS",
      is_default: false,
    },
    {
      member_type: "staff",
      max_books: 5,
      loan_days: 30,
      max_renewals: 2,
      fine_per_day: "0.00",
      max_fine: null,
      card_prefix: "LT",
      is_default: true,
    },
  ];
  const state = { books, copies, members, policies, loans: [] as Loan[], fines: [] as Fine[] };
  // Two loans: one overdue for the student account, one current for a parent's child.
  const issue = (memberId: number, copyIndex: number, issuedAgo: number, dueIn: number) => {
    const copy = state.copies[copyIndex];
    const member = state.members.find((m) => m.id === memberId);
    const book = state.books.find((b) => b.id === copy?.book_id);
    if (!copy || !member || !book) return;
    copy.status = "issued";
    state.loans.push(makeLoan(copy, book, member, daysFromToday(-issuedAgo), daysFromToday(dueIn)));
  };
  issue(4501, 0, 20, -3);
  issue(4502, 3, 2, 12);
  return state;
});

function makeLoan(
  copy: MockCopy,
  book: MockBook,
  member: Member,
  issuedOn: string,
  dueOn: string,
): Loan {
  return {
    id: newId(),
    copy_id: copy.id,
    accession_no: copy.accession_no,
    book_id: book.id,
    book_title: book.title,
    author: book.author,
    member_id: member.id,
    member_type: member.member_type,
    member_name: member.full_name,
    card_no: member.card_no,
    issued_on: issuedOn,
    due_on: dueOn,
    returned_on: null,
    status: "issued",
    renew_count: 0,
    days_overdue: 0,
    fine_estimate: "0.00",
    fines: [],
    note: null,
    return_note: null,
    issued_by: "admin",
  };
}

function daysLate(due: string, on = today()): number {
  return Math.max(0, Math.round((Date.parse(on) - Date.parse(due)) / 86_400_000));
}

function policyOf(type: MemberType): Policy {
  return library().policies.find((p) => p.member_type === type) as Policy;
}

function fineFor(type: MemberType, days: number): number {
  const p = policyOf(type);
  const amount = days * Number(p.fine_per_day);
  return p.max_fine === null ? amount : Math.min(amount, Number(p.max_fine));
}

function liveLoan(loan: Loan): Loan {
  const open = loan.status === "issued";
  const days = daysLate(loan.due_on, open ? today() : (loan.returned_on ?? today()));
  return {
    ...loan,
    days_overdue: days,
    fine_estimate: open ? money(fineFor(loan.member_type, days)) : "0.00",
    fines: library()
      .fines.filter((f) => f.loan_id === loan.id)
      .map((f) => ({ id: f.id, reason: f.reason, amount: f.amount, status: f.status })),
  };
}

function bookRead(book: MockBook): Book {
  const copies = library().copies.filter((c) => c.book_id === book.id);
  return {
    ...book,
    total_copies: copies.filter((c) => c.status !== "lost" && c.status !== "withdrawn").length,
    available_copies: copies.filter((c) => c.status === "available").length,
    issued_copies: copies.filter((c) => c.status === "issued").length,
  };
}

function bookDetail(book: MockBook): BookDetail {
  const state = library();
  return {
    ...bookRead(book),
    copies: state.copies
      .filter((c) => c.book_id === book.id)
      .map((c) => {
        const loan = state.loans.find((l) => l.copy_id === c.id && l.status === "issued");
        return {
          ...c,
          has_history: state.loans.some((l) => l.copy_id === c.id),
          current_loan: loan
            ? {
                loan_id: loan.id,
                member_id: loan.member_id,
                member_name: loan.member_name,
                card_no: loan.card_no,
                issued_on: loan.issued_on,
                due_on: loan.due_on,
              }
            : null,
        };
      }),
  };
}

function memberRead(member: Member): Member {
  const state = library();
  const open = state.loans.filter((l) => l.member_id === member.id && l.status === "issued");
  const unpaid = state.fines
    .filter((f) => f.member_id === member.id && f.status === "unpaid")
    .reduce((s, f) => s + Number(f.amount), 0);
  return {
    ...member,
    open_loans: open.length,
    overdue_loans: open.filter((l) => daysLate(l.due_on) > 0).length,
    unpaid_fines: money(unpaid),
  };
}

function addFine(loan: Loan, reason: Fine["reason"], amount: number, days: number | null) {
  if (amount <= 0) return;
  library().fines.unshift({
    id: newId(),
    loan_id: loan.id,
    member_id: loan.member_id,
    member_type: loan.member_type,
    member_name: loan.member_name,
    card_no: loan.card_no,
    book_title: loan.book_title,
    accession_no: loan.accession_no,
    reason,
    days_overdue: days,
    amount: money(amount),
    status: "unpaid",
    settled_on: null,
    note: null,
    created_at: isoNow(),
  });
}

function ownStudentIds(account: MockAccount): number[] {
  if (account.user_type === "student" && account.student_id) return [account.student_id];
  if (account.user_type === "parent") return account.children.map((c) => c.student_id);
  return [];
}

/** Portal routes: a signed-in student or parent (staff get 403, like the API). */
function portalRoute(
  fn: (args: { params: Record<string, unknown>; account: MockAccount; url: URL }) => Response,
) {
  return ({ request, params }: { request: Request; params: Record<string, unknown> }) => {
    const header = request.headers.get("authorization") ?? "";
    const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
    const account = db.accounts.find((a) => a.id === id && a.is_active);
    if (!account) return apiError(401, "unauthorized", "Authentication required");
    if (account.user_type === "staff")
      return apiError(403, "permission_denied", "Student or parent account required");
    return fn({ params, account, url: new URL(request.url) });
  };
}

const ISSUE_DESK = "book_issue_return:view";

const libraryHandlers = [
  http.get(
    `${L}/books/subjects`,
    route("book:view", () =>
      json(
        [
          ...new Set(
            library()
              .books.map((b) => b.subject)
              .filter(Boolean),
          ),
        ].sort(),
      ),
    ),
  ),
  http.get(
    `${L}/books/import/template`,
    route("book_import:view", () =>
      fileResponse(
        "csv",
        "library-book-import.csv",
        "title,author,isbn,copies\nPhysics,R. Feynman,,2\n",
      ),
    ),
  ),
  http.post(
    `${L}/books/import`,
    route("book_import:add", () =>
      json({
        dry_run: true,
        total_rows: 0,
        valid_rows: 0,
        created: 0,
        copies_created: 0,
        errors: [],
        created_ids: [],
      }),
    ),
  ),
  http.get(
    `${L}/books`,
    route("book:view", ({ url }) =>
      paginate(library().books.map(bookRead), url, {
        searchFields: ["title", "author", "isbn", "subject"],
        filter: (row, p) =>
          (!p.get("subject") || row.subject === p.get("subject")) &&
          (p.get("available_only") !== "true" || row.available_copies > 0),
      }),
    ),
  ),
  http.post(
    `${L}/books`,
    route("book:add", async ({ request }) => {
      const input = await body<Record<string, unknown>>(request);
      const book: MockBook = {
        id: newId(),
        title: String(input.title ?? ""),
        author: (input.author as string | null) ?? null,
        publisher: (input.publisher as string | null) ?? null,
        isbn: (input.isbn as string | null) ?? null,
        subject: (input.subject as string | null) ?? null,
        rack_no: (input.rack_no as string | null) ?? null,
        price: (input.price as string | null) ?? null,
        acquired_on: (input.acquired_on as string | null) ?? null,
        description: (input.description as string | null) ?? null,
        is_active: input.is_active !== false,
        created_at: isoNow(),
      };
      const state = library();
      state.books.push(book);
      for (let i = 0; i < Number(input.copy_count ?? 0); i += 1) {
        const id = newId();
        state.copies.push({
          id,
          book_id: book.id,
          accession_no: `A${String(id).padStart(6, "0")}`,
          barcode: null,
          status: "available",
          acquired_on: book.acquired_on,
          price: null,
          note: null,
          created_at: isoNow(),
        });
      }
      return json(bookDetail(book), 201);
    }),
  ),
  http.get(
    `${L}/books/:id`,
    route("book:view", ({ params }) => {
      const book = library().books.find((b) => b.id === idParam(params));
      return book ? json(bookDetail(book)) : notFound("Book");
    }),
  ),
  http.patch(
    `${L}/books/:id`,
    route("book:edit", async ({ request, params }) => {
      const book = library().books.find((b) => b.id === idParam(params));
      if (!book) return notFound("Book");
      Object.assign(book, await body(request));
      return json(bookDetail(book));
    }),
  ),
  http.delete(
    `${L}/books/:id`,
    route("book:delete", ({ params }) => {
      const state = library();
      const id = idParam(params);
      if (state.loans.some((l) => l.book_id === id && l.status === "issued"))
        return apiError(409, "book_on_loan", "Copies of this book are on loan; return them first");
      state.books = state.books.filter((b) => b.id !== id);
      return noContent();
    }),
  ),
  http.post(
    `${L}/books/:id/copies`,
    route("book:add", async ({ request, params }) => {
      const input = await body<{ count?: number; accession_numbers?: string[] | null }>(request);
      const numbers = input.accession_numbers ?? [];
      const count = numbers.length || Number(input.count ?? 1);
      const created: MockCopy[] = Array.from({ length: count }, (_, i) => {
        const id = newId();
        return {
          id,
          book_id: idParam(params),
          accession_no: numbers[i] ?? `A${String(id).padStart(6, "0")}`,
          barcode: null,
          status: "available",
          acquired_on: null,
          price: null,
          note: null,
          created_at: isoNow(),
        };
      });
      library().copies.push(...created);
      return json(
        created.map((c) => ({ ...c, has_history: false, current_loan: null })),
        201,
      );
    }),
  ),
  http.get(
    `${L}/copies/lookup`,
    route(["book_issue_return:view", "book:view"], ({ url }) => {
      const code = (url.searchParams.get("code") ?? "").toLowerCase();
      const state = library();
      const copy = state.copies.find((c) => c.accession_no.toLowerCase() === code);
      const book = state.books.find((b) => b.id === copy?.book_id);
      if (!copy || !book) return notFound("Copy");
      return json({
        copy_id: copy.id,
        accession_no: copy.accession_no,
        barcode: copy.barcode,
        status: copy.status,
        book_id: book.id,
        book_title: book.title,
        author: book.author,
        rack_no: book.rack_no,
        book_active: book.is_active,
      });
    }),
  ),
  http.patch(
    `${L}/copies/:id`,
    route("book:edit", async ({ request, params }) => {
      const copy = library().copies.find((c) => c.id === idParam(params));
      if (!copy) return notFound("Copy");
      Object.assign(copy, await body(request));
      return json({ ...copy, has_history: false, current_loan: null });
    }),
  ),
  http.delete(
    `${L}/copies/:id`,
    route("book:delete", ({ params }) => {
      const state = library();
      state.copies = state.copies.filter((c) => c.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${L}/policies`,
    route([ISSUE_DESK, "library_member_student:view", "library_member_staff:view"], () =>
      json(library().policies),
    ),
  ),
  http.put(
    `${L}/policies/:type`,
    route("book_issue_return:edit", async ({ request, params }) => {
      const policy = policyOf(params.type as MemberType);
      Object.assign(policy, await body(request), { is_default: false });
      return json(policy);
    }),
  ),
  http.get(
    `${L}/members/student-candidates`,
    route("library_member_student:view", ({ url }) => {
      const members = library().members;
      const rows = KIDS.map(([id, name, adm, cs]) => {
        const member = members.find((m) => m.student_id === id);
        return {
          student_id: id,
          full_name: name,
          admission_no: adm,
          class_section_id: cs,
          class_section: classSection(cs)?.label ?? "",
          roll_no: null,
          member_id: member?.id ?? null,
          card_no: member?.card_no ?? null,
        };
      });
      return paginate(rows, url, { searchFields: ["full_name", "admission_no"] });
    }),
  ),
  http.get(
    `${L}/members/staff-candidates`,
    route("library_member_staff:view", ({ url }) => {
      const members = library().members;
      const rows = referenceData().staff.map((s) => {
        const member = members.find((m) => m.staff_id === s.id);
        return {
          staff_id: s.id,
          full_name: s.full_name,
          employee_id: s.employee_id,
          department: null,
          designation: null,
          member_id: member?.id ?? null,
          card_no: member?.card_no ?? null,
        };
      });
      return paginate(rows, url, { searchFields: ["full_name", "employee_id"] });
    }),
  ),
  ...(["students", "staff"] as const).flatMap((kind) => {
    const type: MemberType = kind === "students" ? "student" : "staff";
    const perm = `library_member_${type}`;
    return [
      http.get(
        `${L}/members/${kind}`,
        route(`${perm}:view`, ({ url }) =>
          paginate(
            library()
              .members.filter((m) => m.member_type === type)
              .map(memberRead),
            url,
            { searchFields: ["full_name", "card_no", "member_code"] },
          ),
        ),
      ),
      http.post(
        `${L}/members/${kind}`,
        route(`${perm}:add`, async ({ request }) => {
          const input = await body<{ student_id?: number; staff_id?: number; card_no?: string }>(
            request,
          );
          const id = newId();
          const kid = KIDS.find(([sid]) => sid === input.student_id);
          const staff = referenceData().staff.find((s) => s.id === input.staff_id);
          const member: Member = {
            id,
            member_type: type,
            student_id: input.student_id ?? null,
            staff_id: input.staff_id ?? null,
            card_no: input.card_no ?? `${type === "student" ? "LS" : "LT"}${id}`,
            is_active: true,
            joined_on: today(),
            note: null,
            full_name: kid?.[1] ?? staff?.full_name ?? "Member",
            member_code: kid?.[2] ?? staff?.employee_id ?? null,
            class_section: kid ? (classSection(kid[3])?.label ?? null) : null,
            person_active: true,
            open_loans: 0,
            overdue_loans: 0,
            unpaid_fines: "0.00",
          };
          library().members.push(member);
          return json(member, 201);
        }),
      ),
    ];
  }),
  http.get(
    `${L}/members`,
    route(ISSUE_DESK, ({ url }) =>
      paginate(library().members.map(memberRead), url, {
        searchFields: ["full_name", "card_no", "member_code"],
        filter: (row, p) =>
          (!p.get("member_type") || row.member_type === p.get("member_type")) &&
          (p.get("is_active") !== "true" || row.is_active),
      }),
    ),
  ),
  http.get(
    `${L}/members/:id`,
    route(
      [ISSUE_DESK, "library_member_student:view", "library_member_staff:view"],
      ({ params }) => {
        const member = library().members.find((m) => m.id === idParam(params));
        if (!member) return notFound("Library member");
        const read = memberRead(member);
        const policy = policyOf(member.member_type);
        const blocked = !read.is_active
          ? "membership_suspended"
          : read.open_loans >= policy.max_books
            ? "loan_limit_reached"
            : null;
        return json({ ...read, policy, can_borrow: blocked === null, blocked_reason: blocked });
      },
    ),
  ),
  http.patch(
    `${L}/members/:id`,
    route(
      ["library_member_student:add", "library_member_staff:add"],
      async ({ request, params }) => {
        const member = library().members.find((m) => m.id === idParam(params));
        if (!member) return notFound("Library member");
        Object.assign(member, await body(request));
        return json(memberRead(member));
      },
    ),
  ),
  http.delete(
    `${L}/members/:id`,
    route(["library_member_student:delete", "library_member_staff:delete"], ({ params }) => {
      const state = library();
      const id = idParam(params);
      if (state.loans.some((l) => l.member_id === id && l.status === "issued"))
        return apiError(409, "member_has_loans", "This member still has books on loan");
      state.members = state.members.filter((m) => m.id !== id);
      return noContent();
    }),
  ),
  http.get(
    `${L}/loans`,
    route(ISSUE_DESK, ({ url }) =>
      paginate(library().loans.map(liveLoan), url, {
        searchFields: ["book_title", "accession_no", "member_name", "card_no"],
        filter: (row, p) =>
          (!p.get("status") || row.status === p.get("status")) &&
          (!p.get("member_id") || row.member_id === Number(p.get("member_id"))) &&
          (!p.get("member_type") || row.member_type === p.get("member_type")) &&
          (p.get("overdue") !== "true" || (row.status === "issued" && row.days_overdue > 0)),
      }),
    ),
  ),
  http.post(
    `${L}/loans`,
    route("book_issue_return:add", async ({ request }) => {
      const input = await body<{ member_id: number; code: string; due_on: string | null }>(request);
      const state = library();
      const member = state.members.find((m) => m.id === input.member_id);
      const copy = state.copies.find(
        (c) => c.accession_no.toLowerCase() === String(input.code).toLowerCase(),
      );
      const book = state.books.find((b) => b.id === copy?.book_id);
      if (!member || !copy || !book) return notFound("Copy");
      if (copy.status !== "available")
        return apiError(409, "copy_not_available", `This copy is not available (${copy.status})`);
      const policy = policyOf(member.member_type);
      if (memberRead(member).open_loans >= policy.max_books)
        return apiError(
          409,
          "loan_limit_reached",
          `Borrowing limit reached (${policy.max_books} books)`,
        );
      copy.status = "issued";
      const loan = makeLoan(
        copy,
        book,
        member,
        today(),
        input.due_on ?? daysFromToday(policy.loan_days),
      );
      state.loans.unshift(loan);
      return json(liveLoan(loan), 201);
    }),
  ),
  http.post(
    `${L}/loans/:id/return`,
    route("book_issue_return:edit", async ({ request, params }) => {
      const input = await body<{
        returned_on?: string | null;
        condition?: string;
        damage_charge?: string | null;
      }>(request);
      const state = library();
      const loan = state.loans.find((l) => l.id === idParam(params));
      if (!loan) return notFound("Loan");
      if (loan.status !== "issued")
        return apiError(409, "loan_closed", "This loan is already closed");
      const on = input.returned_on ?? today();
      const days = daysLate(loan.due_on, on);
      Object.assign(loan, { status: "returned", returned_on: on });
      const copy = state.copies.find((c) => c.id === loan.copy_id);
      if (copy) copy.status = input.condition === "damaged" ? "damaged" : "available";
      addFine(loan, "overdue", fineFor(loan.member_type, days), days);
      if (input.condition === "damaged")
        addFine(loan, "damaged", Number(input.damage_charge ?? 0), null);
      return json(liveLoan(loan));
    }),
  ),
  http.post(
    `${L}/loans/:id/renew`,
    route("book_issue_return:edit", ({ params }) => {
      const loan = library().loans.find((l) => l.id === idParam(params));
      if (!loan) return notFound("Loan");
      const policy = policyOf(loan.member_type);
      if (daysLate(loan.due_on) > 0)
        return apiError(409, "loan_overdue", "Overdue loans cannot be renewed");
      if (loan.renew_count >= policy.max_renewals)
        return apiError(
          409,
          "renewal_limit_reached",
          `Renewal limit reached (${policy.max_renewals})`,
        );
      const due = new Date(loan.due_on);
      due.setDate(due.getDate() + policy.loan_days);
      Object.assign(loan, {
        due_on: due.toISOString().slice(0, 10),
        renew_count: loan.renew_count + 1,
      });
      return json(liveLoan(loan));
    }),
  ),
  http.post(
    `${L}/loans/:id/lost`,
    route("book_issue_return:edit", async ({ request, params }) => {
      const input = await body<{ charge?: string | null }>(request);
      const state = library();
      const loan = state.loans.find((l) => l.id === idParam(params));
      if (!loan) return notFound("Loan");
      const book = state.books.find((b) => b.id === loan.book_id);
      Object.assign(loan, { status: "lost", returned_on: today() });
      const copy = state.copies.find((c) => c.id === loan.copy_id);
      if (copy) copy.status = "lost";
      const days = daysLate(loan.due_on);
      addFine(loan, "overdue", fineFor(loan.member_type, days), days);
      addFine(loan, "lost", Number(input.charge ?? book?.price ?? 0), null);
      return json(liveLoan(loan));
    }),
  ),
  http.get(
    `${L}/fines`,
    route(ISSUE_DESK, ({ url }) =>
      paginate(library().fines, url, {
        searchFields: ["member_name", "book_title", "card_no"],
        filter: (row, p) =>
          (!p.get("status") || row.status === p.get("status")) &&
          (!p.get("member_id") || row.member_id === Number(p.get("member_id"))),
      }),
    ),
  ),
  ...(["pay", "waive"] as const).map((action) =>
    http.post(
      `${L}/fines/:id/${action}`,
      route("book_issue_return:edit", async ({ request, params }) => {
        const fine = library().fines.find((f) => f.id === idParam(params));
        if (!fine) return notFound("Fine");
        if (fine.status !== "unpaid") return apiError(409, "fine_settled", "Already settled");
        const input = await body<{ reason?: string; note?: string }>(request);
        Object.assign(fine, {
          status: action === "pay" ? "paid" : "waived",
          settled_on: today(),
          note: input.reason ?? input.note ?? null,
        });
        return json(fine);
      }),
    ),
  ),
  ...(["issued", "due", "history"] as const).map((kind) =>
    http.get(
      `${L}/reports/${kind}`,
      route(
        {
          issued: "book_issue_report:view",
          due: "book_due_report:view",
          history: "book_issue_return_report:view",
        }[kind],
        ({ url }) => {
          if (url.searchParams.get("format") === "csv")
            return fileResponse("csv", `library-${kind}-report.csv`);
          const rows = library()
            .loans.map(liveLoan)
            .filter((l) => kind === "history" || l.status === "issued")
            .map((l) => ({
              loan_id: l.id,
              book_title: l.book_title,
              author: l.author,
              isbn: null,
              accession_no: l.accession_no,
              member_type: l.member_type,
              member_name: l.member_name,
              member_code: null,
              card_no: l.card_no,
              class_section: null,
              issued_on: l.issued_on,
              due_on: l.due_on,
              returned_on: l.returned_on,
              status: l.status,
              days_overdue: l.days_overdue,
              fine_estimate: l.fine_estimate,
              fines_charged: money(l.fines.reduce((s, f) => s + Number(f.amount), 0)),
            }));
          return paginate(rows, url, { searchFields: ["book_title", "member_name"] });
        },
      ),
    ),
  ),
  http.get(
    `${L}/reports/inventory`,
    route("book_inventory_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "library-inventory-report.csv");
      const state = library();
      const rows = state.books.map((b) => {
        const copies = state.copies.filter((c) => c.book_id === b.id);
        const n = (s: string) => copies.filter((c) => c.status === s).length;
        return {
          book_id: b.id,
          title: b.title,
          author: b.author,
          isbn: b.isbn,
          subject: b.subject,
          rack_no: b.rack_no,
          acquired_on: b.acquired_on,
          price: b.price,
          total_copies: copies.length,
          available: n("available"),
          issued: n("issued"),
          lost: n("lost"),
          damaged: n("damaged"),
          withdrawn: n("withdrawn"),
        };
      });
      return paginate(rows, url, { searchFields: ["title", "author"] });
    }),
  ),
  // Portal
  http.get(
    `${API}/portal/library/catalog`,
    portalRoute(({ url }) =>
      paginate(
        library()
          .books.filter((b) => b.is_active)
          .map((b) => {
            const read = bookRead(b);
            return {
              id: b.id,
              title: b.title,
              author: b.author,
              publisher: b.publisher,
              isbn: b.isbn,
              subject: b.subject,
              rack_no: b.rack_no,
              total_copies: read.total_copies,
              available_copies: read.available_copies,
            };
          }),
        url,
        {
          searchFields: ["title", "author", "subject"],
          filter: (row, p) => p.get("available_only") !== "true" || row.available_copies > 0,
        },
      ),
    ),
  ),
  ...(["summary", "loans", "fines"] as const).map((part) =>
    http.get(
      `${API}/portal/library/students/:sid/${part}`,
      portalRoute(({ params, account, url }) => {
        const sid = Number(params.sid);
        if (!ownStudentIds(account).includes(sid)) return notFound("Student");
        const state = library();
        const member = state.members.find((m) => m.student_id === sid);
        if (part === "summary") {
          if (!member)
            return json({
              is_member: false,
              open_loans: 0,
              overdue_loans: 0,
              unpaid_fines: "0.00",
            });
          const read = memberRead(member);
          const policy = policyOf("student");
          return json({
            is_member: true,
            card_no: member.card_no,
            joined_on: member.joined_on,
            member_active: member.is_active,
            max_books: policy.max_books,
            loan_days: policy.loan_days,
            open_loans: read.open_loans,
            overdue_loans: read.overdue_loans,
            unpaid_fines: read.unpaid_fines,
          });
        }
        if (part === "loans") {
          const current = url.searchParams.get("scope") !== "all";
          return paginate(
            state.loans
              .filter((l) => l.member_id === member?.id && (!current || l.status === "issued"))
              .map(liveLoan),
            url,
          );
        }
        return paginate(
          state.fines.filter((f) => f.member_id === member?.id),
          url,
        );
      }),
    ),
  ),
];

/* ----------------------------------- inventory ----------------------------------- */

type BaseItem = Omit<Item, "quantity" | "low_stock">;

interface InventoryState {
  categories: Category[];
  stores: Store[];
  suppliers: Supplier[];
  items: BaseItem[];
  entries: StockEntry[];
  movements: Movement[];
  issues: Issue[];
}

let entrySeq = 100;

const inventory = scoped((): InventoryState => {
  const categories: Category[] = [
    { id: 701, name: "Stationery", description: null, is_active: true, item_count: 2 },
    { id: 702, name: "Lab equipment", description: null, is_active: true, item_count: 1 },
  ];
  const stores: Store[] = [
    { id: 711, name: "Main store", code: "MAIN", description: null, is_active: true },
    { id: 712, name: "Science block", code: "SCI", description: null, is_active: true },
  ];
  const suppliers: Supplier[] = [
    {
      id: 721,
      name: "Paper & Co",
      phone: "+1 555 0100",
      email: "sales@paper.example",
      address: null,
      contact_person_name: "Dana",
      contact_person_phone: null,
      contact_person_email: null,
      description: null,
      is_active: true,
    },
  ];
  const items: BaseItem[] = [
    {
      id: 731,
      category_id: 701,
      category_name: "Stationery",
      name: "A4 paper",
      unit: "ream",
      reorder_level: 10,
      description: null,
      is_active: true,
    },
    {
      id: 732,
      category_id: 701,
      category_name: "Stationery",
      name: "Whiteboard marker",
      unit: "pcs",
      reorder_level: 20,
      description: null,
      is_active: true,
    },
    {
      id: 733,
      category_id: 702,
      category_name: "Lab equipment",
      name: "Beaker 250 ml",
      unit: "pcs",
      reorder_level: 0,
      description: null,
      is_active: true,
    },
  ];
  const state: InventoryState = {
    categories,
    stores,
    suppliers,
    items,
    entries: [],
    movements: [],
    issues: [],
  };
  const stockIn = (itemId: number, storeId: number, quantity: number, price: string) => {
    const item = state.items.find((i) => i.id === itemId);
    const store = state.stores.find((s) => s.id === storeId);
    if (!item || !store) return;
    const entry: StockEntry = {
      id: newId(),
      item_id: itemId,
      item_name: item.name,
      unit: item.unit,
      category_name: item.category_name,
      store_id: storeId,
      store_name: store.name,
      supplier_id: 721,
      supplier_name: "Paper & Co",
      quantity,
      unit_price: price,
      total_amount: money(quantity * Number(price)),
      entry_date: daysFromToday(-10),
      reference: `INV-${entrySeq++}`,
      description: null,
      attachment_file_id: null,
      attachment_name: null,
      created_at: isoNow(),
    };
    state.entries.unshift(entry);
    move(state, itemId, storeId, "in", quantity, entry.entry_date, entry.id, null, entry.reference);
  };
  stockIn(731, 711, 25, "4.50");
  stockIn(732, 711, 12, "1.20");
  stockIn(733, 712, 30, "2.00");
  return state;
});

function move(
  state: InventoryState,
  itemId: number,
  storeId: number,
  type: MovementType,
  quantity: number,
  date: string,
  entryId: number | null,
  issueId: number | null,
  note: string | null,
) {
  state.movements.unshift({
    id: newId(),
    item_id: itemId,
    item_name: state.items.find((i) => i.id === itemId)?.name ?? "",
    store_id: storeId,
    store_name: state.stores.find((s) => s.id === storeId)?.name ?? "",
    movement_type: type,
    quantity,
    movement_date: date,
    stock_entry_id: entryId,
    issue_id: issueId,
    note,
    created_by: "admin",
    created_at: isoNow(),
  });
}

function stockOf(itemId: number, storeId?: number): number {
  return inventory()
    .movements.filter((m) => m.item_id === itemId && (!storeId || m.store_id === storeId))
    .reduce((s, m) => s + m.quantity, 0);
}

function itemRead(item: BaseItem): Item {
  const quantity = stockOf(item.id);
  return { ...item, quantity, low_stock: item.reorder_level > 0 && quantity <= item.reorder_level };
}

const inventoryHandlers = [
  http.get(
    `${INV}/lookups`,
    route(null, () => {
      const s = inventory();
      return json({
        categories: s.categories.map((c) => ({ id: c.id, name: c.name, code: null })),
        stores: s.stores.map((c) => ({ id: c.id, name: c.name, code: c.code })),
        suppliers: s.suppliers.map((c) => ({ id: c.id, name: c.name, code: null })),
      });
    }),
  ),
  http.get(
    `${INV}/item-options`,
    route(null, ({ url }) => {
      const store = Number(url.searchParams.get("store_id")) || undefined;
      const rows = inventory().items.map((i) => ({
        id: i.id,
        name: i.name,
        unit: i.unit,
        category_id: i.category_id,
        category_name: i.category_name,
        available: stockOf(i.id, store),
      }));
      return paginate(rows, url, {
        searchFields: ["name"],
        filter: (row, p) => p.get("in_stock_only") !== "true" || row.available > 0,
      });
    }),
  ),
  http.get(
    `${INV}/recipients`,
    route(["issue_item:view", "issue_item:add"], ({ url }) => {
      const kind = url.searchParams.get("kind");
      const rows: RecipientOption[] =
        kind === "student"
          ? KIDS.map(([id, name, adm]) => ({ id, label: name, description: adm }))
          : kind === "department"
            ? [
                { id: 1, label: "Science", description: null },
                { id: 2, label: "Administration", description: null },
              ]
            : referenceData().staff.map((s) => ({
                id: s.id,
                label: s.full_name,
                description: s.employee_id,
              }));
      return paginate(rows, url, { searchFields: ["label"] });
    }),
  ),
  ...crud("/inventory/categories", () => inventory().categories, {
    perm: {
      view: "item_category:view",
      add: "item_category:add",
      edit: "item_category:edit",
      delete: "item_category:delete",
    },
    searchFields: ["name"],
    create: (input) => ({
      id: newId(),
      name: String(input.name),
      description: (input.description as string | null) ?? null,
      is_active: input.is_active !== false,
      item_count: 0,
    }),
  }),
  ...crud("/inventory/stores", () => inventory().stores, {
    perm: {
      view: "item_store:view",
      add: "item_store:add",
      edit: "item_store:edit",
      delete: "item_store:delete",
    },
    searchFields: ["name", "code"],
  }),
  ...crud("/inventory/suppliers", () => inventory().suppliers, {
    perm: {
      view: "item_supplier:view",
      add: "item_supplier:add",
      edit: "item_supplier:edit",
      delete: "item_supplier:delete",
    },
    searchFields: ["name"],
  }),
  http.get(
    `${INV}/items/low-stock`,
    route(["item:view", "item_stock:view", "stock_report:view"], ({ url }) =>
      paginate(
        inventory()
          .items.map(itemRead)
          .filter((i) => i.low_stock),
        url,
      ),
    ),
  ),
  http.get(
    `${INV}/items/:id/stock`,
    route(["item:view", "item_stock:view", "stock_report:view"], ({ params }) => {
      const s = inventory();
      const item = s.items.find((i) => i.id === idParam(params));
      if (!item) return notFound("Item");
      const stores = s.stores
        .map((st) => ({
          store_id: st.id,
          store_name: st.name,
          store_code: st.code,
          quantity: stockOf(item.id, st.id),
        }))
        .filter((st) =>
          s.movements.some((m) => m.item_id === item.id && m.store_id === st.store_id),
        );
      const read = itemRead(item);
      return json({
        item_id: item.id,
        item_name: item.name,
        unit: item.unit,
        reorder_level: item.reorder_level,
        quantity: read.quantity,
        low_stock: read.low_stock,
        stores,
      });
    }),
  ),
  http.get(
    `${INV}/items`,
    route("item:view", ({ url }) =>
      paginate(inventory().items.map(itemRead), url, {
        searchFields: ["name", "category_name"],
        filter: (row, p) =>
          (!p.get("category_id") || row.category_id === Number(p.get("category_id"))) &&
          (p.get("low_stock") !== "true" || row.low_stock),
      }),
    ),
  ),
  http.post(
    `${INV}/items`,
    route("item:add", async ({ request }) => {
      const input = await body<Record<string, unknown>>(request);
      const s = inventory();
      const category = s.categories.find((c) => c.id === Number(input.category_id));
      const item = {
        id: newId(),
        category_id: Number(input.category_id),
        category_name: category?.name ?? "",
        name: String(input.name),
        unit: String(input.unit),
        reorder_level: Number(input.reorder_level ?? 0),
        description: (input.description as string | null) ?? null,
        is_active: input.is_active !== false,
      };
      s.items.push(item);
      return json(itemRead(item), 201);
    }),
  ),
  http.patch(
    `${INV}/items/:id`,
    route("item:edit", async ({ request, params }) => {
      const item = inventory().items.find((i) => i.id === idParam(params));
      if (!item) return notFound("Item");
      Object.assign(item, await body(request));
      return json(itemRead(item));
    }),
  ),
  http.delete(
    `${INV}/items/:id`,
    route("item:delete", ({ params }) => {
      const s = inventory();
      const id = idParam(params);
      if (s.movements.some((m) => m.item_id === id))
        return apiError(409, "in_use", "This item has stock history; deactivate it instead");
      s.items = s.items.filter((i) => i.id !== id);
      return noContent();
    }),
  ),
  http.get(
    `${INV}/stock-entries`,
    route("item_stock:view", ({ url }) =>
      paginate(inventory().entries, url, {
        searchFields: ["item_name", "reference", "supplier_name"],
        filter: (row, p) =>
          (!p.get("store_id") || row.store_id === Number(p.get("store_id"))) &&
          (!p.get("supplier_id") || row.supplier_id === Number(p.get("supplier_id"))),
      }),
    ),
  ),
  http.post(
    `${INV}/stock-entries`,
    route("item_stock:add", async ({ request }) => {
      const input = await body<Record<string, unknown>>(request);
      const s = inventory();
      const item = s.items.find((i) => i.id === Number(input.item_id));
      const store = s.stores.find((st) => st.id === Number(input.store_id));
      if (!item || !store) return apiError(422, "validation_error", "Unknown item or store");
      const quantity = Number(input.quantity);
      const entry: StockEntry = {
        id: newId(),
        item_id: item.id,
        item_name: item.name,
        unit: item.unit,
        category_name: item.category_name,
        store_id: store.id,
        store_name: store.name,
        supplier_id: (input.supplier_id as number | null) ?? null,
        supplier_name: s.suppliers.find((x) => x.id === input.supplier_id)?.name ?? null,
        quantity,
        unit_price: String(input.unit_price),
        total_amount: money(quantity * Number(input.unit_price)),
        entry_date: String(input.entry_date),
        reference: (input.reference as string | null) ?? null,
        description: (input.description as string | null) ?? null,
        attachment_file_id: null,
        attachment_name: null,
        created_at: isoNow(),
      };
      s.entries.unshift(entry);
      move(s, item.id, store.id, "in", quantity, entry.entry_date, entry.id, null, entry.reference);
      return json(entry, 201);
    }),
  ),
  http.patch(
    `${INV}/stock-entries/:id`,
    route("item_stock:edit", async ({ request, params }) => {
      const entry = inventory().entries.find((e) => e.id === idParam(params));
      if (!entry) return notFound("Stock entry");
      Object.assign(entry, await body(request));
      entry.total_amount = money(entry.quantity * Number(entry.unit_price));
      return json(entry);
    }),
  ),
  http.delete(
    `${INV}/stock-entries/:id`,
    route("item_stock:delete", ({ params }) => {
      const s = inventory();
      const entry = s.entries.find((e) => e.id === idParam(params));
      if (!entry) return notFound("Stock entry");
      const available = stockOf(entry.item_id, entry.store_id);
      if (available < entry.quantity)
        return apiError(409, "insufficient_stock", `Not enough stock: ${available} available`);
      move(
        s,
        entry.item_id,
        entry.store_id,
        "adjustment",
        -entry.quantity,
        today(),
        entry.id,
        null,
        `Stock entry #${entry.id} reversed`,
      );
      s.entries = s.entries.filter((e) => e.id !== entry.id);
      return noContent();
    }),
  ),
  http.post(
    `${INV}/stock-entries/:id/attachment`,
    route(["item_stock:add", "item_stock:edit"], ({ params }) => {
      const entry = inventory().entries.find((e) => e.id === idParam(params));
      if (!entry) return notFound("Stock entry");
      Object.assign(entry, { attachment_file_id: newId(), attachment_name: "invoice.pdf" });
      return json(entry);
    }),
  ),
  http.get(
    `${INV}/stock-entries/:id/attachment`,
    route("item_stock:view", () => fileResponse("pdf", "invoice.pdf")),
  ),
  http.delete(
    `${INV}/stock-entries/:id/attachment`,
    route("item_stock:edit", ({ params }) => {
      const entry = inventory().entries.find((e) => e.id === idParam(params));
      if (entry) Object.assign(entry, { attachment_file_id: null, attachment_name: null });
      return noContent();
    }),
  ),
  http.post(
    `${INV}/stock-adjustments`,
    route("item_stock:edit", async ({ request }) => {
      const input = await body<{
        item_id: number;
        store_id: number;
        quantity: number;
        adjustment_date: string;
        reason: string;
      }>(request);
      const s = inventory();
      const available = stockOf(input.item_id, input.store_id);
      if (available + input.quantity < 0)
        return apiError(409, "insufficient_stock", `Not enough stock: ${available} available`, {
          available,
          requested: -input.quantity,
        });
      move(
        s,
        input.item_id,
        input.store_id,
        "adjustment",
        input.quantity,
        input.adjustment_date,
        null,
        null,
        input.reason,
      );
      return json(s.movements[0], 201);
    }),
  ),
  http.get(
    `${INV}/movements`,
    route("item_stock:view", ({ url }) =>
      paginate(inventory().movements, url, {
        searchFields: ["item_name", "note"],
        filter: (row, p) => !p.get("movement_type") || row.movement_type === p.get("movement_type"),
      }),
    ),
  ),
  http.get(
    `${INV}/issues`,
    route("issue_item:view", ({ url }) =>
      paginate(inventory().issues, url, {
        searchFields: ["item_name", "recipient_name"],
        filter: (row, p) =>
          (!p.get("status") || row.status === p.get("status")) &&
          (!p.get("recipient_type") || row.recipient_type === p.get("recipient_type")) &&
          (p.get("overdue") !== "true" || row.overdue),
      }),
    ),
  ),
  http.post(
    `${INV}/issues`,
    route("issue_item:add", async ({ request }) => {
      const input = await body<Record<string, unknown>>(request);
      const s = inventory();
      const item = s.items.find((i) => i.id === Number(input.item_id));
      const store = s.stores.find((st) => st.id === Number(input.store_id));
      if (!item || !store) return apiError(422, "validation_error", "Unknown item or store");
      const quantity = Number(input.quantity);
      const available = stockOf(item.id, store.id);
      if (quantity > available)
        return apiError(
          409,
          "insufficient_stock",
          `Not enough stock: ${available} available, ${quantity} requested`,
          {
            available,
            requested: quantity,
          },
        );
      const kind = input.recipient_type as Issue["recipient_type"];
      const recipientId = Number(input.recipient_id);
      const name =
        kind === "student"
          ? (KIDS.find(([id]) => id === recipientId)?.[1] ?? "Student")
          : kind === "department"
            ? recipientId === 1
              ? "Science"
              : "Administration"
            : (referenceData().staff.find((x) => x.id === recipientId)?.full_name ?? "Staff");
      const issue: Issue = {
        id: newId(),
        item_id: item.id,
        item_name: item.name,
        unit: item.unit,
        category_name: item.category_name,
        store_id: store.id,
        store_name: store.name,
        quantity,
        returned_quantity: 0,
        outstanding: quantity,
        recipient_type: kind,
        recipient_id: recipientId,
        recipient_name: name,
        issued_on: String(input.issued_on),
        expected_return_on: (input.expected_return_on as string | null) ?? null,
        returned_on: null,
        status: "issued",
        overdue: false,
        note: (input.note as string | null) ?? null,
        issued_by: "admin",
        created_at: isoNow(),
      };
      s.issues.unshift(issue);
      move(s, item.id, store.id, "issue", -quantity, issue.issued_on, null, issue.id, null);
      return json(issue, 201);
    }),
  ),
  http.post(
    `${INV}/issues/:id/return`,
    route("issue_item:edit", async ({ request, params }) => {
      const s = inventory();
      const issue = s.issues.find((i) => i.id === idParam(params));
      if (!issue) return notFound("Issue");
      const input = await body<{ quantity?: number; returned_on?: string | null }>(request);
      const quantity = Number(input.quantity ?? issue.outstanding);
      issue.returned_quantity += quantity;
      issue.outstanding = issue.quantity - issue.returned_quantity;
      issue.returned_on = input.returned_on ?? today();
      if (issue.outstanding === 0) issue.status = "returned";
      move(
        s,
        issue.item_id,
        issue.store_id,
        "return",
        quantity,
        issue.returned_on,
        null,
        issue.id,
        null,
      );
      return json(issue);
    }),
  ),
  http.delete(
    `${INV}/issues/:id`,
    route("issue_item:delete", ({ params }) => {
      const s = inventory();
      const issue = s.issues.find((i) => i.id === idParam(params));
      if (!issue) return notFound("Issue");
      Object.assign(issue, { status: "cancelled", outstanding: 0 });
      move(
        s,
        issue.item_id,
        issue.store_id,
        "adjustment",
        issue.quantity,
        today(),
        null,
        issue.id,
        `Issue #${issue.id} cancelled`,
      );
      return noContent();
    }),
  ),
  http.get(
    `${INV}/reports/stock`,
    route("stock_report:view", ({ url }) => {
      if (url.searchParams.get("format") === "csv")
        return fileResponse("csv", "inventory-stock-report.csv");
      const s = inventory();
      const rows = s.items.map((i) => {
        const of = (t: MovementType) =>
          s.movements
            .filter((m) => m.item_id === i.id && m.movement_type === t)
            .reduce((a, m) => a + m.quantity, 0);
        const closing = stockOf(i.id);
        return {
          item_id: i.id,
          item_name: i.name,
          category_name: i.category_name,
          unit: i.unit,
          reorder_level: i.reorder_level,
          opening: 0,
          stock_in: of("in"),
          issued: -of("issue"),
          returned: of("return"),
          adjusted: of("adjustment"),
          closing,
          low_stock: i.reorder_level > 0 && closing <= i.reorder_level,
        };
      });
      return paginate(rows, url, { searchFields: ["item_name"] });
    }),
  ),
  http.get(
    `${INV}/reports/stock-in`,
    route("add_item_report:view", ({ url }) =>
      url.searchParams.get("format") === "csv"
        ? fileResponse("csv", "inventory-stock-in-report.csv")
        : paginate(inventory().entries, url, { searchFields: ["item_name"] }),
    ),
  ),
  http.get(
    `${INV}/reports/issues`,
    route("issue_item_report:view", ({ url }) =>
      url.searchParams.get("format") === "csv"
        ? fileResponse("csv", "inventory-issue-report.csv")
        : paginate(inventory().issues, url, { searchFields: ["item_name", "recipient_name"] }),
    ),
  ),
];

export const libraryInventoryHandlers = [...libraryHandlers, ...inventoryHandlers];
