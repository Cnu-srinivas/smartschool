/**
 * MSW handlers for the front office pages (apps/backend/app/modules/front_office): setup
 * lookups, picker options, admission enquiries (+ follow-ups, convert), visitor book, phone
 * call log, postal dispatch/receive and complaints. Shapes follow the backend schemas.
 */
import { http, HttpResponse } from "msw";

import type {
  Complaint,
  Enquiry,
  EnquiryStatus,
  FileMeta,
  FollowUp,
  Lookup,
  LookupKind,
  PhoneCall,
  PostalKind,
  PostalRecord,
  Visitor,
} from "@/features/front-office/schemas";

import {
  API,
  apiError,
  body,
  daysFromToday,
  idParam,
  isoNow,
  json,
  newId,
  noContent,
  notFound,
  paginate,
  pupils,
  referenceData,
  route,
  scoped,
  today,
} from "./module-kit";

const BASE = `${API}/front-office`;
const FRONT_OFFICE_VIEW = [
  "front_office_setup:view",
  "admission_enquiry:view",
  "visitor_book:view",
  "phone_call_log:view",
  "postal_dispatch:view",
  "postal_receive:view",
  "complaint:view",
];
const KINDS: LookupKind[] = ["visitor-purposes", "complaint-types", "sources", "references"];
type Row = Record<string, unknown>;

const state = scoped(() => {
  const lookup = (id: number, name: string): Lookup => ({
    id,
    name,
    description: null,
    is_active: true,
    usage_count: 0,
  });
  const lookups: Record<LookupKind, Lookup[]> = {
    "visitor-purposes": [lookup(9101, "Parent meeting"), lookup(9102, "Vendor")],
    "complaint-types": [lookup(9111, "Transport"), lookup(9112, "Academics")],
    sources: [lookup(9121, "Walk-in"), lookup(9122, "Website"), lookup(9123, "Newspaper")],
    references: [lookup(9131, "Alumni"), lookup(9132, "Staff")],
  };
  const staff = referenceData().staff;
  const enquiry = (
    id: number,
    name: string,
    status: EnquiryStatus,
    next: string | null,
    sourceId: number,
  ): Enquiry => ({
    id,
    name,
    phone: `+1 555 01${id % 100}`,
    email: null,
    address: null,
    description: "Looking for a seat next year",
    note: null,
    enquiry_date: daysFromToday(-5),
    next_follow_up_date: next,
    school_class: { id: 1, name: "Class 1" },
    source: { id: sourceId, name: lookups.sources.find((s) => s.id === sourceId)?.name ?? "" },
    reference: null,
    assigned_staff: staff[0] ? { id: staff[0].id, name: staff[0].full_name } : null,
    no_of_children: 1,
    status,
    is_overdue: status === "active" && next !== null && next < today(),
    follow_up_count: 0,
    last_follow_up_date: null,
    created_by: "admin",
    created_at: isoNow(),
    updated_at: isoNow(),
    admission: null,
    converted_at: null,
  });
  const enquiries: Enquiry[] = [
    enquiry(9201, "Maya Rao", "active", daysFromToday(-1), 9121),
    enquiry(9202, "John Doe", "active", daysFromToday(3), 9122),
    enquiry(9203, "Lina Haddad", "passive", null, 9123),
  ];
  const followUps: FollowUp[] = [];
  const visitors: Visitor[] = [
    {
      id: 9301,
      purpose: { id: 9101, name: "Parent meeting" },
      name: "Mr. Visitor",
      phone: "+1 555 0199",
      email: null,
      id_proof: "Passport X123",
      id_proof_file: null,
      number_of_persons: 1,
      visit_date: today(),
      check_in_time: "09:30:00",
      check_out_time: null,
      meeting_with: "other",
      staff: null,
      student: null,
      note: null,
      created_by: "admin",
      created_at: isoNow(),
      updated_at: isoNow(),
    },
  ];
  const calls: PhoneCall[] = [
    {
      id: 9401,
      call_type: "incoming",
      name: "Caller",
      phone: "555-0101",
      call_date: today(),
      follow_up_date: daysFromToday(2),
      duration_minutes: 4,
      description: "Asked about fees",
      note: null,
      created_by: "admin",
      created_at: isoNow(),
      updated_at: isoNow(),
    },
  ];
  const postal: PostalRecord[] = [
    {
      id: 9501,
      kind: "dispatch",
      reference_no: "D-1",
      to_title: "District office",
      from_title: null,
      address: null,
      note: null,
      postal_date: today(),
      attachment: null,
      created_by: "admin",
      created_at: isoNow(),
      updated_at: isoNow(),
    },
  ];
  const complaints: Complaint[] = [
    {
      id: 9601,
      complaint_type: { id: 9111, name: "Transport" },
      source: null,
      complainant_name: "Parent",
      phone: null,
      email: null,
      complaint_date: today(),
      description: "Bus was late",
      assigned_staff: null,
      action_taken: null,
      note: null,
      status: "open",
      resolved_on: null,
      attachment: null,
      created_by: "admin",
      created_at: isoNow(),
      updated_at: isoNow(),
    },
  ];
  return { lookups, enquiries, followUps, visitors, calls, postal, complaints };
});

function ref(kind: LookupKind, id: unknown) {
  const item = state().lookups[kind].find((l) => l.id === Number(id));
  return item ? { id: item.id, name: item.name } : null;
}
function staffRef(id: unknown) {
  const s = referenceData().staff.find((x) => x.id === Number(id));
  return s ? { id: s.id, name: s.full_name } : null;
}
const nullable = (v: unknown) => (v === "" || v === undefined ? null : v);
const fakeFile = (name: string): FileMeta => ({
  id: newId(),
  original_name: name,
  content_type: "application/octet-stream",
  size_bytes: 1024,
});
async function uploadedName(request: Request) {
  try {
    const form = await request.formData();
    const file = form.get("file");
    return file instanceof File ? file.name : "file";
  } catch {
    return "file";
  }
}
function blob(name: string) {
  return new HttpResponse("mock file", {
    headers: {
      "Content-Type": "application/octet-stream",
      "Content-Disposition": `attachment; filename="${name}"`,
    },
  });
}
const dateFilter =
  (field: string) =>
  (row: object, params: URLSearchParams): boolean => {
    const value = String((row as Row)[field] ?? "");
    const from = params.get("date_from");
    const to = params.get("date_to");
    return (!from || value >= from) && (!to || value <= to);
  };

/* ----------------------------------- setup ------------------------------------ */

const setupHandlers = KINDS.flatMap((kind) => [
  http.get(
    `${BASE}/setup/${kind}`,
    route(FRONT_OFFICE_VIEW, ({ url }) =>
      paginate(state().lookups[kind], url, {
        searchFields: ["name"],
        filter: (row, p) =>
          p.get("is_active") === null || String(row.is_active) === p.get("is_active"),
      }),
    ),
  ),
  http.post(
    `${BASE}/setup/${kind}`,
    route("front_office_setup:add", async ({ request }) => {
      const input = await body<Row>(request);
      const list = state().lookups[kind];
      if (list.some((l) => l.name.toLowerCase() === String(input.name).toLowerCase()))
        return apiError(409, "duplicate_name", "This name already exists");
      const row: Lookup = {
        id: newId(),
        name: String(input.name),
        description: (input.description as string | null) ?? null,
        is_active: input.is_active !== false,
        usage_count: 0,
      };
      list.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${BASE}/setup/${kind}/:id`,
    route("front_office_setup:edit", async ({ request, params }) => {
      const row = state().lookups[kind].find((l) => l.id === idParam(params));
      if (!row) return notFound();
      Object.assign(row, await body(request));
      return json(row);
    }),
  ),
  http.delete(
    `${BASE}/setup/${kind}/:id`,
    route("front_office_setup:delete", ({ params }) => {
      const list = state().lookups[kind];
      const index = list.findIndex((l) => l.id === idParam(params));
      if (index < 0) return notFound();
      if ((list[index]?.usage_count ?? 0) > 0)
        return apiError(409, "in_use", "This value is in use; deactivate it instead");
      list.splice(index, 1);
      return noContent();
    }),
  ),
]);

const optionHandlers = [
  http.get(
    `${BASE}/options/staff`,
    route(FRONT_OFFICE_VIEW, ({ url }) =>
      paginate(
        referenceData().staff.map((s) => ({
          id: s.id,
          employee_id: s.employee_id,
          full_name: s.full_name,
        })),
        url,
        { searchFields: ["full_name", "employee_id"] },
      ),
    ),
  ),
  http.get(
    `${BASE}/options/classes`,
    route(FRONT_OFFICE_VIEW, ({ url }) => {
      const seen = new Map<number, string>();
      for (const cs of referenceData().classSections) seen.set(cs.class_id, cs.class_name);
      return paginate(
        [...seen].map(([id, name]) => ({ id, name })),
        url,
        { searchFields: ["name"] },
      );
    }),
  ),
  http.get(
    `${BASE}/options/class-sections`,
    route(FRONT_OFFICE_VIEW, ({ url }) =>
      paginate(
        referenceData().classSections.map((cs) => ({
          id: cs.id,
          class_id: cs.class_id,
          label: cs.label,
        })),
        url,
        {
          searchFields: ["label"],
          filter: (row, p) => !p.get("class_id") || row.class_id === Number(p.get("class_id")),
        },
      ),
    ),
  ),
  http.get(
    `${BASE}/options/students`,
    route(FRONT_OFFICE_VIEW, ({ url }) =>
      paginate(
        pupils().map((p) => ({
          id: p.id,
          full_name: p.full_name,
          admission_no: p.admission_no,
          class_section_label:
            referenceData().classSections.find((cs) => cs.id === p.class_section_id)?.label ?? null,
          class_section_id: p.class_section_id,
        })),
        url,
        {
          searchFields: ["full_name", "admission_no"],
          filter: (row, p) =>
            !p.get("class_section_id") ||
            row.class_section_id === Number(p.get("class_section_id")),
        },
      ),
    ),
  ),
];

/* ---------------------------------- enquiries ---------------------------------- */

function applyEnquiry(row: Enquiry, input: Row): Enquiry {
  const next: Enquiry = { ...row, updated_at: isoNow() };
  for (const key of [
    "name",
    "phone",
    "email",
    "address",
    "description",
    "note",
    "enquiry_date",
    "next_follow_up_date",
    "no_of_children",
    "status",
  ] as const) {
    if (key in input) (next as unknown as Row)[key] = nullable(input[key]);
  }
  if ("class_id" in input)
    next.school_class = input.class_id
      ? { id: Number(input.class_id), name: `Class ${String(input.class_id)}` }
      : null;
  if ("source_id" in input) next.source = ref("sources", input.source_id);
  if ("reference_id" in input) next.reference = ref("references", input.reference_id);
  if ("assigned_staff_id" in input) next.assigned_staff = staffRef(input.assigned_staff_id);
  next.is_overdue =
    (next.status === "active" || next.status === "passive") &&
    next.next_follow_up_date !== null &&
    next.next_follow_up_date < today();
  return next;
}

const enquiryHandlers = [
  http.get(
    `${BASE}/enquiries/stats`,
    route("admission_enquiry:view", () => {
      const rows = state().enquiries;
      const by = (s: EnquiryStatus) => rows.filter((r) => r.status === s).length;
      return json({
        date_from: today(),
        date_to: today(),
        total: rows.length,
        by_status: {
          active: by("active"),
          passive: by("passive"),
          won: by("won"),
          lost: by("lost"),
          dead: by("dead"),
        },
        follow_ups_due: rows.filter((r) => r.is_overdue).length,
      });
    }),
  ),
  http.get(
    `${BASE}/enquiries`,
    route("admission_enquiry:view", ({ url }) =>
      paginate(state().enquiries, url, {
        searchFields: ["name", "phone", "email"],
        filter: (row, p) =>
          (!p.get("status") || row.status === p.get("status")) &&
          (!p.get("source_id") || row.source?.id === Number(p.get("source_id"))) &&
          (p.get("follow_up_due") !== "true" || row.is_overdue) &&
          dateFilter("enquiry_date")(row, p),
      }),
    ),
  ),
  http.get(
    `${BASE}/enquiries/:id`,
    route("admission_enquiry:view", ({ params }) => {
      const row = state().enquiries.find((e) => e.id === idParam(params));
      return row ? json(row) : notFound("Enquiry");
    }),
  ),
  http.post(
    `${BASE}/enquiries`,
    route("admission_enquiry:add", async ({ request }) => {
      const base = state().enquiries[0];
      if (!base) return notFound();
      const row = applyEnquiry(
        {
          ...base,
          id: newId(),
          status: "active",
          follow_up_count: 0,
          admission: null,
          converted_at: null,
          created_at: isoNow(),
        },
        await body(request),
      );
      state().enquiries.unshift(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${BASE}/enquiries/:id`,
    route("admission_enquiry:edit", async ({ request, params }) => {
      const list = state().enquiries;
      const index = list.findIndex((e) => e.id === idParam(params));
      const row = list[index];
      if (!row) return notFound("Enquiry");
      list[index] = applyEnquiry(row, await body(request));
      return json(list[index]);
    }),
  ),
  http.delete(
    `${BASE}/enquiries/:id`,
    route("admission_enquiry:delete", ({ params }) => {
      const list = state().enquiries;
      const index = list.findIndex((e) => e.id === idParam(params));
      if (index < 0) return notFound("Enquiry");
      if (list[index]?.admission)
        return apiError(409, "enquiry_converted", "A converted enquiry is kept");
      list.splice(index, 1);
      return noContent();
    }),
  ),
  http.post(
    `${BASE}/enquiries/:id/convert`,
    route("admission_enquiry:edit", ({ params }) => {
      const row = state().enquiries.find((e) => e.id === idParam(params));
      if (!row) return notFound("Enquiry");
      if (row.admission) return apiError(409, "already_converted", "Already converted");
      row.admission = {
        id: newId(),
        reference_no: "MOCK7K2QPA",
        status: "submitted",
        student_id: null,
      };
      row.status = "won";
      row.converted_at = isoNow();
      row.next_follow_up_date = null;
      row.is_overdue = false;
      return json(row);
    }),
  ),
  http.get(
    `${BASE}/enquiries/:id/follow-ups`,
    route("admission_enquiry_follow_up:view", ({ params, url }) =>
      paginate(
        state()
          .followUps.filter((f) => f.enquiry_id === idParam(params))
          .sort((a, b) => b.follow_up_date.localeCompare(a.follow_up_date)),
        url,
      ),
    ),
  ),
  http.post(
    `${BASE}/enquiries/:id/follow-ups`,
    route("admission_enquiry_follow_up:add", async ({ request, params }) => {
      const row = state().enquiries.find((e) => e.id === idParam(params));
      if (!row) return notFound("Enquiry");
      const input = await body<Row>(request);
      state().followUps.push({
        id: newId(),
        enquiry_id: row.id,
        follow_up_date: String(input.follow_up_date),
        next_follow_up_date: (input.next_follow_up_date as string | null) ?? null,
        response: String(input.response),
        note: (input.note as string | null) ?? null,
        created_by: "admin",
        created_at: isoNow(),
      });
      row.follow_up_count += 1;
      row.last_follow_up_date = String(input.follow_up_date);
      row.next_follow_up_date = (input.next_follow_up_date as string | null) ?? null;
      if (input.status) row.status = input.status as EnquiryStatus;
      row.is_overdue = false;
      return json(row, 201);
    }),
  ),
  http.delete(
    `${BASE}/enquiries/:id/follow-ups/:fid`,
    route("admission_enquiry_follow_up:delete", ({ params }) => {
      const list = state().followUps;
      const index = list.findIndex((f) => f.id === idParam(params, "fid"));
      if (index < 0) return notFound("Follow-up");
      list.splice(index, 1);
      return noContent();
    }),
  ),
];

/* ---------------------------------- visitors ----------------------------------- */

function applyVisitor(row: Visitor, input: Row): Visitor {
  const next: Visitor = { ...row, updated_at: isoNow() };
  for (const key of [
    "name",
    "phone",
    "email",
    "id_proof",
    "number_of_persons",
    "visit_date",
    "check_in_time",
    "check_out_time",
    "meeting_with",
    "note",
  ] as const) {
    if (key in input) (next as unknown as Row)[key] = nullable(input[key]);
  }
  if ("purpose_id" in input) next.purpose = ref("visitor-purposes", input.purpose_id);
  if ("staff_id" in input) next.staff = staffRef(input.staff_id);
  if ("student_id" in input) {
    const p = pupils().find((x) => x.id === Number(input.student_id));
    next.student = p
      ? {
          id: p.id,
          full_name: p.full_name,
          admission_no: p.admission_no,
          class_section_label: null,
        }
      : null;
  }
  return next;
}

const visitorHandlers = [
  http.get(
    `${BASE}/visitors`,
    route("visitor_book:view", ({ url }) =>
      paginate(state().visitors, url, {
        searchFields: ["name", "phone", "id_proof"],
        filter: (row, p) =>
          (!p.get("meeting_with") || row.meeting_with === p.get("meeting_with")) &&
          (p.get("checked_out") === null ||
            (p.get("checked_out") === "true") === (row.check_out_time !== null)) &&
          dateFilter("visit_date")(row, p),
      }),
    ),
  ),
  http.post(
    `${BASE}/visitors`,
    route("visitor_book:add", async ({ request }) => {
      const base = state().visitors[0];
      if (!base) return notFound();
      const row = applyVisitor(
        { ...base, id: newId(), id_proof_file: null, created_at: isoNow() },
        await body(request),
      );
      state().visitors.unshift(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${BASE}/visitors/:id`,
    route("visitor_book:edit", async ({ request, params }) => {
      const list = state().visitors;
      const index = list.findIndex((v) => v.id === idParam(params));
      const row = list[index];
      if (!row) return notFound("Visitor");
      list[index] = applyVisitor(row, await body(request));
      return json(list[index]);
    }),
  ),
  http.post(
    `${BASE}/visitors/:id/check-out`,
    route("visitor_book:edit", ({ params }) => {
      const row = state().visitors.find((v) => v.id === idParam(params));
      if (!row) return notFound("Visitor");
      if (row.check_out_time) return apiError(409, "already_checked_out", "Already checked out");
      row.check_out_time = new Date().toTimeString().slice(0, 5) + ":00";
      return json(row);
    }),
  ),
  http.delete(
    `${BASE}/visitors/:id`,
    route("visitor_book:delete", ({ params }) => {
      const list = state().visitors;
      const index = list.findIndex((v) => v.id === idParam(params));
      if (index < 0) return notFound("Visitor");
      list.splice(index, 1);
      return noContent();
    }),
  ),
  http.post(
    `${BASE}/visitors/:id/id-proof`,
    route("visitor_book:edit", async ({ request, params }) => {
      const row = state().visitors.find((v) => v.id === idParam(params));
      if (!row) return notFound("Visitor");
      row.id_proof_file = fakeFile(await uploadedName(request));
      return json(row);
    }),
  ),
  http.get(
    `${BASE}/visitors/:id/id-proof`,
    route("visitor_book:view", ({ params }) => {
      const row = state().visitors.find((v) => v.id === idParam(params));
      return row?.id_proof_file ? blob(row.id_proof_file.original_name) : notFound("File");
    }),
  ),
  http.delete(
    `${BASE}/visitors/:id/id-proof`,
    route("visitor_book:edit", ({ params }) => {
      const row = state().visitors.find((v) => v.id === idParam(params));
      if (!row) return notFound("Visitor");
      row.id_proof_file = null;
      return json(row);
    }),
  ),
];

/* -------------------------------- phone calls ---------------------------------- */

const callHandlers = [
  http.get(
    `${BASE}/phone-calls`,
    route("phone_call_log:view", ({ url }) =>
      paginate(state().calls, url, {
        searchFields: ["name", "phone", "description"],
        filter: (row, p) =>
          (!p.get("call_type") || row.call_type === p.get("call_type")) &&
          (p.get("follow_up_due") !== "true" ||
            (row.follow_up_date !== null && row.follow_up_date <= today())) &&
          dateFilter("call_date")(row, p),
      }),
    ),
  ),
  http.post(
    `${BASE}/phone-calls`,
    route("phone_call_log:add", async ({ request }) => {
      const input = await body<Row>(request);
      const row = {
        ...(input as unknown as PhoneCall),
        id: newId(),
        created_by: "admin",
        created_at: isoNow(),
        updated_at: isoNow(),
      };
      state().calls.unshift(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${BASE}/phone-calls/:id`,
    route("phone_call_log:edit", async ({ request, params }) => {
      const row = state().calls.find((c) => c.id === idParam(params));
      if (!row) return notFound("Call");
      Object.assign(row, await body(request), { updated_at: isoNow() });
      return json(row);
    }),
  ),
  http.delete(
    `${BASE}/phone-calls/:id`,
    route("phone_call_log:delete", ({ params }) => {
      const list = state().calls;
      const index = list.findIndex((c) => c.id === idParam(params));
      if (index < 0) return notFound("Call");
      list.splice(index, 1);
      return noContent();
    }),
  ),
];

/* ----------------------------------- postal ------------------------------------ */

function postalHandlers(kind: PostalKind) {
  const perm = kind === "dispatch" ? "postal_dispatch" : "postal_receive";
  const path = `${BASE}/postal/${kind}`;
  const find = (id: number) => state().postal.find((p) => p.id === id && p.kind === kind);
  return [
    http.get(
      path,
      route(`${perm}:view`, ({ url }) =>
        paginate(
          state().postal.filter((p) => p.kind === kind),
          url,
          {
            searchFields: ["reference_no", "to_title", "from_title"],
            filter: dateFilter("postal_date"),
          },
        ),
      ),
    ),
    http.post(
      path,
      route(`${perm}:add`, async ({ request }) => {
        const input = await body<Row>(request);
        const party = kind === "dispatch" ? "to_title" : "from_title";
        if (!input[party])
          return apiError(422, "validation_error", "Validation failed", [
            { loc: ["body", party], msg: "This field is required", type: "value" },
          ]);
        const row: PostalRecord = {
          id: newId(),
          kind,
          reference_no: (input.reference_no as string | null) ?? null,
          to_title: (input.to_title as string | null) ?? null,
          from_title: (input.from_title as string | null) ?? null,
          address: (input.address as string | null) ?? null,
          note: (input.note as string | null) ?? null,
          postal_date: String(input.postal_date),
          attachment: null,
          created_by: "admin",
          created_at: isoNow(),
          updated_at: isoNow(),
        };
        state().postal.unshift(row);
        return json(row, 201);
      }),
    ),
    http.patch(
      `${path}/:id`,
      route(`${perm}:edit`, async ({ request, params }) => {
        const row = find(idParam(params));
        if (!row) return notFound("Record");
        Object.assign(row, await body(request), { updated_at: isoNow() });
        return json(row);
      }),
    ),
    http.delete(
      `${path}/:id`,
      route(`${perm}:delete`, ({ params }) => {
        const list = state().postal;
        const index = list.findIndex((p) => p.id === idParam(params) && p.kind === kind);
        if (index < 0) return notFound("Record");
        list.splice(index, 1);
        return noContent();
      }),
    ),
    http.post(
      `${path}/:id/attachment`,
      route(`${perm}:edit`, async ({ request, params }) => {
        const row = find(idParam(params));
        if (!row) return notFound("Record");
        row.attachment = fakeFile(await uploadedName(request));
        return json(row);
      }),
    ),
    http.get(
      `${path}/:id/attachment`,
      route(`${perm}:view`, ({ params }) => {
        const row = find(idParam(params));
        return row?.attachment ? blob(row.attachment.original_name) : notFound("File");
      }),
    ),
    http.delete(
      `${path}/:id/attachment`,
      route(`${perm}:edit`, ({ params }) => {
        const row = find(idParam(params));
        if (!row) return notFound("Record");
        row.attachment = null;
        return json(row);
      }),
    ),
  ];
}

/* --------------------------------- complaints ---------------------------------- */

function applyComplaint(row: Complaint, input: Row): Complaint {
  const next: Complaint = { ...row, updated_at: isoNow() };
  for (const key of [
    "complainant_name",
    "phone",
    "email",
    "complaint_date",
    "description",
    "action_taken",
    "note",
    "status",
    "resolved_on",
  ] as const) {
    if (key in input) (next as unknown as Row)[key] = nullable(input[key]);
  }
  if ("complaint_type_id" in input)
    next.complaint_type = ref("complaint-types", input.complaint_type_id);
  if ("source_id" in input) next.source = ref("sources", input.source_id);
  if ("assigned_staff_id" in input) next.assigned_staff = staffRef(input.assigned_staff_id);
  const closed = next.status === "resolved" || next.status === "closed";
  next.resolved_on = closed ? (next.resolved_on ?? today()) : null;
  return next;
}

const complaintHandlers = [
  http.get(
    `${BASE}/complaints`,
    route("complaint:view", ({ url }) =>
      paginate(state().complaints, url, {
        searchFields: ["complainant_name", "phone", "description"],
        filter: (row, p) =>
          (!p.get("status") || row.status === p.get("status")) &&
          (!p.get("complaint_type_id") ||
            row.complaint_type?.id === Number(p.get("complaint_type_id"))) &&
          dateFilter("complaint_date")(row, p),
      }),
    ),
  ),
  http.post(
    `${BASE}/complaints`,
    route("complaint:add", async ({ request }) => {
      const base = state().complaints[0];
      if (!base) return notFound();
      const row = applyComplaint(
        { ...base, id: newId(), attachment: null, created_at: isoNow() },
        await body(request),
      );
      state().complaints.unshift(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${BASE}/complaints/:id`,
    route("complaint:edit", async ({ request, params }) => {
      const list = state().complaints;
      const index = list.findIndex((c) => c.id === idParam(params));
      const row = list[index];
      if (!row) return notFound("Complaint");
      list[index] = applyComplaint(row, await body(request));
      return json(list[index]);
    }),
  ),
  http.delete(
    `${BASE}/complaints/:id`,
    route("complaint:delete", ({ params }) => {
      const list = state().complaints;
      const index = list.findIndex((c) => c.id === idParam(params));
      if (index < 0) return notFound("Complaint");
      list.splice(index, 1);
      return noContent();
    }),
  ),
  http.post(
    `${BASE}/complaints/:id/attachment`,
    route("complaint:edit", async ({ request, params }) => {
      const row = state().complaints.find((c) => c.id === idParam(params));
      if (!row) return notFound("Complaint");
      row.attachment = fakeFile(await uploadedName(request));
      return json(row);
    }),
  ),
  http.get(
    `${BASE}/complaints/:id/attachment`,
    route("complaint:view", ({ params }) => {
      const row = state().complaints.find((c) => c.id === idParam(params));
      return row?.attachment ? blob(row.attachment.original_name) : notFound("File");
    }),
  ),
  http.delete(
    `${BASE}/complaints/:id/attachment`,
    route("complaint:edit", ({ params }) => {
      const row = state().complaints.find((c) => c.id === idParam(params));
      if (!row) return notFound("Complaint");
      row.attachment = null;
      return json(row);
    }),
  ),
];

export const frontOfficeHandlers = [
  ...setupHandlers,
  ...optionHandlers,
  ...enquiryHandlers,
  ...visitorHandlers,
  ...callHandlers,
  ...postalHandlers("dispatch"),
  ...postalHandlers("receive"),
  ...complaintHandlers,
];
