/**
 * MSW handlers for certificates, ID cards, alumni and student CV
 * (apps/backend/app/modules/certificates, alumni, student_cv). Small in-memory data shaped
 * like the backend responses; PDFs/CSVs are tiny placeholder files.
 */
import { delay, http } from "msw";

import type { AlumniEvent, Alumnus } from "@/features/alumni/schemas";
import type {
  CertificateIssue,
  CertificatePlaceholder,
  CertificateTemplate,
  IdCardFields,
  IdCardKind,
  IdCardTemplate,
} from "@/features/certificates/schemas";
import type { CvData, CvSettings } from "@/features/student-cv/schemas";

import { db, tokens, type MockAccount } from "./db";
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
  must,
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

const LATENCY_MS = 0;

/* ------------------------------------ data ------------------------------------ */

const PLACEHOLDERS: CertificatePlaceholder[] = [
  { key: "student.full_name", label: "Student full name", sample: "Ann Marie Lee" },
  { key: "student.admission_no", label: "Admission number", sample: "ADM00042" },
  { key: "student.class_section", label: "Class and section", sample: "Class 5 - A" },
  { key: "student.date_of_birth", label: "Date of birth", sample: "2014-05-02" },
  { key: "student.guardian_name", label: "Guardian's name", sample: "Tom Lee" },
  { key: "academic_year.name", label: "Academic year", sample: "2025-26" },
  { key: "school.name", label: "School name", sample: "Green Valley School" },
  { key: "certificate.serial_no", label: "Serial number", sample: "BON-2026-00001" },
  { key: "certificate.issued_on", label: "Issue date", sample: "2026-06-01" },
  { key: "today", label: "Today's date", sample: "2026-06-01" },
];

const CARD_FIELDS: IdCardFields = {
  student: [
    { key: "admission_no", label: "Admission No", sample: "ADM00042" },
    { key: "roll_no", label: "Roll No", sample: "7" },
    { key: "class_section", label: "Class", sample: "Class 5 - A" },
    { key: "date_of_birth", label: "Date of Birth", sample: "2014-05-02" },
    { key: "blood_group", label: "Blood Group", sample: "O+" },
    { key: "father_name", label: "Father", sample: "Tom Lee" },
    { key: "mother_name", label: "Mother", sample: "Mary Lee" },
    { key: "guardian_name", label: "Guardian", sample: "Tom Lee" },
    { key: "guardian_phone", label: "Phone", sample: "+1 555 0101" },
    { key: "address", label: "Address", sample: "12 Green Street" },
  ],
  staff: [
    { key: "employee_id", label: "Staff ID", sample: "EMP0007" },
    { key: "designation", label: "Designation", sample: "Teacher" },
    { key: "department", label: "Department", sample: "Science" },
    { key: "phone", label: "Phone", sample: "+1 555 0110" },
    { key: "email", label: "Email", sample: "maria@school.example" },
    { key: "date_of_joining", label: "Joined", sample: "2020-06-01" },
    { key: "date_of_birth", label: "Date of Birth", sample: "1988-02-11" },
    { key: "father_name", label: "Father", sample: "John Doe" },
    { key: "address", label: "Address", sample: "4 Hill Road" },
  ],
};

function cardTemplate(kind: IdCardKind, name: string): IdCardTemplate {
  return {
    id: newId(),
    kind,
    name,
    title: kind === "student" ? "Student Identity Card" : "Staff Identity Card",
    layout: "horizontal",
    school_name: null,
    school_address: null,
    header_color: "#1E3A8A",
    text_color: "#111827",
    background_color: "#FFFFFF",
    fields:
      kind === "student"
        ? ["admission_no", "class_section", "father_name", "guardian_phone"]
        : ["employee_id", "designation", "department", "phone"],
    show_photo: true,
    show_logo: true,
    show_barcode: kind === "student",
    valid_until: daysFromToday(300),
    signature_label: "Principal",
    logo_file_id: null,
    signature_file_id: null,
    background_file_id: null,
    logo_url: null,
    signature_url: null,
    background_url: null,
    is_active: true,
    created_at: isoNow(),
    updated_at: isoNow(),
  };
}

const state = scoped(() => {
  const bonafide: CertificateTemplate = {
    id: newId(),
    name: "Bonafide certificate",
    page_size: "a4",
    orientation: "landscape",
    header_html: "<h1>{{ school.name }}</h1>",
    body_html:
      "<p>This is to certify that <strong>{{ student.full_name }}</strong> is a bonafide " +
      "student of {{ student.class_section }}.</p>",
    footer_html: "<p>Date: {{ certificate.issued_on }}</p>",
    serial_prefix: "BON",
    show_photo: false,
    show_logo: true,
    signature_label: "Principal",
    background_file_id: null,
    signature_file_id: null,
    background_url: null,
    signature_url: null,
    is_active: true,
    issued_count: 0,
    created_at: isoNow(),
    updated_at: isoNow(),
  };
  const year = currentYear();
  const former = pupils().slice(20, 24);
  const alumni: Alumnus[] = former.map((p, i) => {
    const cs = must(classSection(p.class_section_id));
    return {
      student_id: p.id,
      admission_no: p.admission_no,
      full_name: p.full_name,
      gender: p.gender,
      status: i % 2 === 0 ? "alumni" : "left",
      left_on: daysFromToday(-200),
      pass_out_year_id: year.id,
      pass_out_year: year.name,
      class_id: cs.class_id,
      class_name: cs.class_name,
      section_name: cs.section_name,
      class_section_id: cs.id,
      class_section_label: cs.label,
      student_email: p.email,
      student_phone: p.guardian_phone,
      contact_email: p.email,
      contact_phone: p.guardian_phone,
      profile: null,
    };
  });
  const events: AlumniEvent[] = [
    {
      id: newId(),
      title: "Alumni meet",
      event_date: daysFromToday(30),
      end_date: null,
      venue: "School auditorium",
      description_html: "<p>Join us for the annual alumni meet.</p>",
      pass_out_year_id: null,
      pass_out_year: null,
      class_id: null,
      class_name: null,
      audience: "all",
      is_active: true,
      notified_at: null,
      notification_round: 0,
      photos: [],
      created_at: isoNow(),
      updated_at: isoNow(),
    },
  ];
  return {
    templates: [bonafide],
    issues: [] as CertificateIssue[],
    counters: new Map<string, number>(),
    cards: [cardTemplate("student", "Default student card"), cardTemplate("staff", "Default staff card")],
    alumni,
    events,
    cvs: new Map<number, CvData & { updated_at: string }>(),
    cvSettings: {
      sections: [
        "objective",
        "education",
        "experience",
        "skills",
        "achievements",
        "languages",
        "hobbies",
        "references",
      ],
      show_photo: true,
      show_contact: true,
      show_guardian: false,
      portal_edit: true,
      portal_download: true,
    } as CvSettings,
  };
});

const escapeHtml = (value: string) =>
  value.replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

function renderSample(source: string): string {
  const samples = new Map(PLACEHOLDERS.map((p) => [p.key, p.sample]));
  return source
    .replace(/<script[\s\S]*?<\/script>/gi, "")
    .replace(/\s on\w+="[^"]*"/gi, "")
    .replace(/\{\{\s*([a-z_.]+)[^}]*\}\}/g, (_m, key: string) => escapeHtml(samples.get(key) ?? ""));
}

/* ---------------------------------- certificates ---------------------------------- */

const CERT_VIEW = ["student_certificate:view", "generate_certificate:view"];

const certificateHandlers = [
  http.get(`${API}/certificates/placeholders`, route(CERT_VIEW, () => json(PLACEHOLDERS))),
  http.post(
    `${API}/certificate-templates/preview`,
    route(CERT_VIEW, async ({ request }) => {
      const input = await body<Record<string, string>>(request);
      const header = renderSample(input.header_html ?? "");
      const content = renderSample(input.body_html ?? "");
      const footer = renderSample(input.footer_html ?? "");
      return json({
        header_html: header,
        body_html: content,
        footer_html: footer,
        document: `<!doctype html><html><body style="font-family:serif;padding:24px">${header}${content}${footer}</body></html>`,
      });
    }),
  ),
  http.get(
    `${API}/certificate-templates/:id/preview.pdf`,
    route(CERT_VIEW, () => fileResponse("pdf", "certificate-preview.pdf")),
  ),
  http.put(
    `${API}/certificate-templates/:id/images/:slot`,
    route("student_certificate:edit", ({ params }) => {
      const tpl = state().templates.find((t) => t.id === idParam(params));
      if (!tpl) return notFound("Template");
      const slot = String(params.slot);
      const fileId = newId();
      if (slot === "background") {
        tpl.background_file_id = fileId;
        tpl.background_url = `${API}/files/signed/${fileId}?expires=0&signature=mock`;
      } else {
        tpl.signature_file_id = fileId;
        tpl.signature_url = `${API}/files/signed/${fileId}?expires=0&signature=mock`;
      }
      return json(tpl);
    }),
  ),
  http.delete(
    `${API}/certificate-templates/:id/images/:slot`,
    route("student_certificate:edit", ({ params }) => {
      const tpl = state().templates.find((t) => t.id === idParam(params));
      if (!tpl) return notFound("Template");
      if (params.slot === "background") {
        tpl.background_file_id = null;
        tpl.background_url = null;
      } else {
        tpl.signature_file_id = null;
        tpl.signature_url = null;
      }
      return json(tpl);
    }),
  ),
  ...crud<CertificateTemplate>("/certificate-templates", () => state().templates, {
    perm: {
      view: CERT_VIEW,
      add: "student_certificate:add",
      edit: "student_certificate:edit",
      delete: "student_certificate:delete",
    },
    searchFields: ["name", "serial_prefix"],
    sortable: ["name", "id"],
    filter: (row, params) =>
      params.get("is_active") === null || String(row.is_active) === params.get("is_active"),
    create: (input) => ({
      ...(input as unknown as CertificateTemplate),
      id: newId(),
      serial_prefix: String(input.serial_prefix ?? "").toUpperCase(),
      background_file_id: null,
      signature_file_id: null,
      background_url: null,
      signature_url: null,
      issued_count: 0,
      created_at: isoNow(),
      updated_at: isoNow(),
    }),
    update: (row, input) => ({ ...row, ...input, updated_at: isoNow() }) as CertificateTemplate,
  }),
  http.get(
    `${API}/certificates/student-options`,
    route(["generate_certificate:view", "generate_id_card:view"], ({ url }) => {
      const cs = url.searchParams.get("class_section_id");
      const rows = pupils()
        .filter((p) => !cs || p.class_section_id === Number(cs))
        .map((p) => ({
          id: p.id,
          admission_no: p.admission_no,
          full_name: p.full_name,
          roll_no: p.roll_no,
          class_section_id: p.class_section_id,
          class_section_label: classSection(p.class_section_id)?.label ?? "",
          enrollment_status: p.is_active ? "active" : "left",
          is_active: p.is_active,
        }));
      return paginate(rows, url, { searchFields: ["full_name", "admission_no"] });
    }),
  ),
  http.post(
    `${API}/certificates/generate`,
    route("generate_certificate:view", async ({ request, account }) => {
      const input = await body<{ template_id: number; student_ids: number[]; issued_on?: string }>(
        request,
      );
      const tpl = state().templates.find((t) => t.id === input.template_id);
      if (!tpl) return notFound("Certificate template");
      if (!tpl.is_active)
        return apiError(422, "template_inactive", "This certificate template is inactive");
      const issuedOn = input.issued_on || today();
      const yearKey = `${tpl.id}:${issuedOn.slice(0, 4)}`;
      for (const sid of input.student_ids ?? []) {
        const pupil = pupils().find((p) => p.id === sid);
        if (!pupil) return apiError(422, "validation_error", "Unknown students", { ids: [sid] });
        const n = (state().counters.get(yearKey) ?? 0) + 1;
        state().counters.set(yearKey, n);
        state().issues.unshift({
          id: newId(),
          template_id: tpl.id,
          template_name: tpl.name,
          student_id: sid,
          student_name: pupil.full_name,
          admission_no: pupil.admission_no,
          class_section: classSection(pupil.class_section_id)?.label ?? null,
          academic_year_id: currentYear().id,
          serial_no: `${tpl.serial_prefix}-${issuedOn.slice(0, 4)}-${String(n).padStart(5, "0")}`,
          verification_code: Math.random().toString(36).slice(2, 10).toUpperCase(),
          issued_on: issuedOn,
          issued_by_id: account.id,
          issued_by_name: account.username,
          status: "issued",
          revoked_at: null,
          revoke_reason: null,
          created_at: isoNow(),
        });
        tpl.issued_count += 1;
      }
      return fileResponse("pdf", "certificates.pdf");
    }),
  ),
  http.get(
    `${API}/certificates/issued`,
    route(CERT_VIEW, ({ url }) =>
      paginate(state().issues, url, {
        searchFields: ["serial_no", "student_name", "admission_no"],
        sortable: ["serial_no", "issued_on", "created_at"],
        filter: (row, params) => {
          const status = params.get("status");
          const tpl = params.get("template_id");
          return (!status || row.status === status) && (!tpl || row.template_id === Number(tpl));
        },
      }),
    ),
  ),
  http.get(
    `${API}/certificates/verify`,
    route(CERT_VIEW, ({ url }) => {
      const serial = (url.searchParams.get("serial_no") ?? "").toUpperCase();
      const issue = state().issues.find((i) => i.serial_no === serial);
      return issue ? json(issue) : notFound("Certificate");
    }),
  ),
  http.get(
    `${API}/certificates/issued/:id/pdf`,
    route(CERT_VIEW, () => fileResponse("pdf", "certificate.pdf")),
  ),
  http.post(
    `${API}/certificates/issued/:id/revoke`,
    route("student_certificate:edit", async ({ request, params }) => {
      const issue = state().issues.find((i) => i.id === idParam(params));
      if (!issue) return notFound("Certificate");
      if (issue.status === "revoked")
        return apiError(409, "already_revoked", "This certificate is already revoked");
      const input = await body<{ reason?: string }>(request);
      Object.assign(issue, {
        status: "revoked",
        revoked_at: isoNow(),
        revoke_reason: input.reason ?? "",
      });
      return json(issue);
    }),
  ),
];

/* ------------------------------------ ID cards ------------------------------------ */

function cardHandlers(kind: IdCardKind) {
  const resource = kind === "student" ? "student_id_card" : "staff_id_card";
  const generate = kind === "student" ? "generate_id_card" : "generate_staff_id_card";
  const base = `/id-cards/${kind}-templates`;
  const rows = () => state().cards.filter((c) => c.kind === kind);
  return [
    http.get(
      `${API}${base}/:id/preview.pdf`,
      route([`${resource}:view`, `${generate}:view`], () =>
        fileResponse("pdf", `${kind}-id-card-preview.pdf`),
      ),
    ),
    http.put(
      `${API}${base}/:id/images/:slot`,
      route(`${resource}:edit`, ({ params }) => {
        const tpl = rows().find((c) => c.id === idParam(params));
        if (!tpl) return notFound("ID card template");
        const fileId = newId();
        const url = `${API}/files/signed/${fileId}?expires=0&signature=mock`;
        const slot = String(params.slot) as "logo" | "signature" | "background";
        Object.assign(tpl, { [`${slot}_file_id`]: fileId, [`${slot}_url`]: url });
        return json(tpl);
      }),
    ),
    http.delete(
      `${API}${base}/:id/images/:slot`,
      route(`${resource}:edit`, ({ params }) => {
        const tpl = rows().find((c) => c.id === idParam(params));
        if (!tpl) return notFound("ID card template");
        const slot = String(params.slot);
        Object.assign(tpl, { [`${slot}_file_id`]: null, [`${slot}_url`]: null });
        return json(tpl);
      }),
    ),
    http.get(
      `${API}${base}`,
      route([`${resource}:view`, `${generate}:view`], ({ url }) =>
        paginate(rows(), url, {
          searchFields: ["name", "title"],
          filter: (row, params) =>
            params.get("is_active") === null || String(row.is_active) === params.get("is_active"),
        }),
      ),
    ),
    http.get(
      `${API}${base}/:id`,
      route([`${resource}:view`, `${generate}:view`], ({ params }) => {
        const tpl = rows().find((c) => c.id === idParam(params));
        return tpl ? json(tpl) : notFound("ID card template");
      }),
    ),
    http.post(
      `${API}${base}`,
      route(`${resource}:add`, async ({ request }) => {
        const input = await body(request);
        const row = { ...cardTemplate(kind, String(input.name ?? "")), ...input } as IdCardTemplate;
        state().cards.push(row);
        return json(row, 201);
      }),
    ),
    http.patch(
      `${API}${base}/:id`,
      route(`${resource}:edit`, async ({ request, params }) => {
        const tpl = rows().find((c) => c.id === idParam(params));
        if (!tpl) return notFound("ID card template");
        Object.assign(tpl, await body(request), { updated_at: isoNow() });
        return json(tpl);
      }),
    ),
    http.delete(
      `${API}${base}/:id`,
      route(`${resource}:delete`, ({ params }) => {
        const index = state().cards.findIndex((c) => c.id === idParam(params) && c.kind === kind);
        if (index < 0) return notFound("ID card template");
        state().cards.splice(index, 1);
        return noContent();
      }),
    ),
  ];
}

const idCardHandlers = [
  http.get(
    `${API}/id-cards/fields`,
    route(
      [
        "student_id_card:view",
        "staff_id_card:view",
        "generate_id_card:view",
        "generate_staff_id_card:view",
      ],
      () => json(CARD_FIELDS),
    ),
  ),
  http.get(
    `${API}/id-cards/staff-options`,
    route("generate_staff_id_card:view", ({ url }) =>
      paginate(
        referenceData().staff.map((s) => ({
          ...s,
          department: "Academics",
          designation: "Teacher",
        })),
        url,
        { searchFields: ["full_name", "employee_id"] },
      ),
    ),
  ),
  http.post(
    `${API}/id-cards/students/generate`,
    route("generate_id_card:view", () => fileResponse("pdf", "student-id-cards.pdf")),
  ),
  http.post(
    `${API}/id-cards/staff/generate`,
    route("generate_staff_id_card:view", () => fileResponse("pdf", "staff-id-cards.pdf")),
  ),
  ...cardHandlers("student"),
  ...cardHandlers("staff"),
];

/* ------------------------------------- alumni ------------------------------------- */

function alumniFilter(row: Alumnus, params: URLSearchParams) {
  const year = params.get("pass_out_year_id");
  const klass = params.get("class_id");
  const status = params.get("status");
  return (
    (!year || row.pass_out_year_id === Number(year)) &&
    (!klass || row.class_id === Number(klass)) &&
    (!status || row.status === status)
  );
}

const alumniListOptions = {
  searchFields: ["full_name", "admission_no", "contact_email"] as (keyof Alumnus)[],
  sortable: ["full_name", "admission_no", "pass_out_year"] as (keyof Alumnus)[],
  filter: alumniFilter,
};

function findEvent(params: Record<string, string | readonly string[] | undefined>) {
  return state().events.find((e) => e.id === idParam(params));
}

const alumniHandlers = [
  http.get(
    `${API}/alumni/filters`,
    route(["alumni:view", "alumni_report:view", "alumni_event:view"], () => {
      const years = new Map(state().alumni.map((a) => [a.pass_out_year_id, a.pass_out_year]));
      const classes = new Map(state().alumni.map((a) => [a.class_id, a.class_name]));
      return json({
        pass_out_years: [...years].map(([id, name]) => ({ id, name })),
        classes: [...classes].map(([id, name]) => ({ id, name })),
      });
    }),
  ),
  http.get(
    `${API}/alumni/report/export`,
    route("alumni_report:view", () =>
      fileResponse(
        "csv",
        "alumni-report.csv",
        "Admission No,Name,Status\n" +
          state()
            .alumni.map((a) => `${a.admission_no},${a.full_name},${a.status}`)
            .join("\n"),
      ),
    ),
  ),
  http.get(
    `${API}/alumni/report`,
    route("alumni_report:view", ({ url }) => paginate(state().alumni, url, alumniListOptions)),
  ),
  http.get(
    `${API}/alumni/events`,
    route("alumni_event:view", ({ url }) =>
      paginate(state().events, url, {
        searchFields: ["title", "venue"],
        sortable: ["event_date", "title", "created_at"],
        filter: (row, params) => {
          const when = params.get("when");
          if (when === "upcoming") return row.event_date >= today();
          if (when === "past") return row.event_date < today();
          return true;
        },
      }),
    ),
  ),
  http.post(
    `${API}/alumni/events`,
    route("alumni_event:add", async ({ request }) => {
      const input = await body<Partial<AlumniEvent>>(request);
      const event: AlumniEvent = {
        id: newId(),
        title: input.title ?? "",
        event_date: input.event_date ?? today(),
        end_date: input.end_date ?? null,
        venue: input.venue ?? null,
        description_html: input.description_html ?? "",
        pass_out_year_id: input.pass_out_year_id ?? null,
        pass_out_year: null,
        class_id: input.class_id ?? null,
        class_name: null,
        audience: input.pass_out_year_id || input.class_id ? "filtered" : "all",
        is_active: input.is_active ?? true,
        notified_at: null,
        notification_round: 0,
        photos: [],
        created_at: isoNow(),
        updated_at: isoNow(),
      };
      state().events.unshift(event);
      return json(event, 201);
    }),
  ),
  http.get(
    `${API}/alumni/events/:id`,
    route("alumni_event:view", ({ params }) => {
      const event = findEvent(params);
      return event ? json(event) : notFound("Alumni event");
    }),
  ),
  http.patch(
    `${API}/alumni/events/:id`,
    route("alumni_event:edit", async ({ request, params }) => {
      const event = findEvent(params);
      if (!event) return notFound("Alumni event");
      Object.assign(event, await body(request), { updated_at: isoNow() });
      event.audience = event.pass_out_year_id || event.class_id ? "filtered" : "all";
      return json(event);
    }),
  ),
  http.delete(
    `${API}/alumni/events/:id`,
    route("alumni_event:delete", ({ params }) => {
      const list = state().events;
      const index = list.findIndex((e) => e.id === idParam(params));
      if (index < 0) return notFound("Alumni event");
      list.splice(index, 1);
      return noContent();
    }),
  ),
  http.post(
    `${API}/alumni/events/:id/photos`,
    route("alumni_event:edit", async ({ request, params }) => {
      const event = findEvent(params);
      if (!event) return notFound("Alumni event");
      const form = await request.formData();
      const fileId = newId();
      event.photos.push({
        id: newId(),
        file_id: fileId,
        caption: (form.get("caption") as string | null) ?? null,
        url: `${API}/files/signed/${fileId}?expires=0&signature=mock`,
      });
      return json(event, 201);
    }),
  ),
  http.delete(
    `${API}/alumni/events/:id/photos/:photoId`,
    route("alumni_event:edit", ({ params }) => {
      const event = findEvent(params);
      if (!event) return notFound("Alumni event");
      event.photos = event.photos.filter((p) => p.id !== Number(params.photoId));
      return json(event);
    }),
  ),
  http.post(
    `${API}/alumni/events/:id/notify`,
    route("alumni_event:edit", async ({ request, params }) => {
      const event = findEvent(params);
      if (!event) return notFound("Alumni event");
      if (!event.is_active) return apiError(422, "event_inactive", "This event is inactive");
      const input = await body<{ channels: string[]; resend?: boolean }>(request);
      const first = event.notification_round === 0 || input.resend === true;
      if (first) event.notification_round += 1;
      event.notified_at = isoNow();
      const recipients = state().alumni.length;
      return json({
        recipients,
        queued: first ? recipients * input.channels.length : 0,
        skipped: 0,
        failed: 0,
        duplicates: first ? 0 : recipients * input.channels.length,
        channels: input.channels,
      });
    }),
  ),
  http.get(
    `${API}/alumni`,
    route("alumni:view", ({ url }) => paginate(state().alumni, url, alumniListOptions)),
  ),
  http.get(
    `${API}/alumni/:id`,
    route(["alumni:view", "alumni_report:view"], ({ params }) => {
      const row = state().alumni.find((a) => a.student_id === idParam(params));
      return row ? json(row) : notFound("Alumnus");
    }),
  ),
  http.put(
    `${API}/alumni/:id/profile`,
    route(["alumni:add", "alumni:edit"], async ({ request, params }) => {
      const row = state().alumni.find((a) => a.student_id === idParam(params));
      if (!row) return notFound("Alumnus");
      const input = await body<Record<string, string | null>>(request);
      row.profile = {
        current_email: null,
        current_phone: null,
        occupation: null,
        organisation: null,
        address: null,
        notes: null,
        photo_file_id: null,
        photo_url: null,
        ...row.profile,
        ...input,
        updated_at: isoNow(),
      };
      row.contact_email = row.profile.current_email ?? row.student_email;
      row.contact_phone = row.profile.current_phone ?? row.student_phone;
      return json(row);
    }),
  ),
  http.delete(
    `${API}/alumni/:id/profile`,
    route("alumni:delete", ({ params }) => {
      const row = state().alumni.find((a) => a.student_id === idParam(params));
      if (!row?.profile) return notFound("Alumni profile");
      row.profile = null;
      row.contact_email = row.student_email;
      row.contact_phone = row.student_phone;
      return noContent();
    }),
  ),
  http.post(
    `${API}/alumni/:id/photo`,
    route("alumni:edit", ({ params }) => {
      const row = state().alumni.find((a) => a.student_id === idParam(params));
      if (!row) return notFound("Alumnus");
      const fileId = newId();
      row.profile = {
        current_email: null,
        current_phone: null,
        occupation: null,
        organisation: null,
        address: null,
        notes: null,
        ...row.profile,
        photo_file_id: fileId,
        photo_url: `${API}/files/signed/${fileId}?expires=0&signature=mock`,
        updated_at: isoNow(),
      };
      return json(row);
    }),
  ),
  http.delete(
    `${API}/alumni/:id/photo`,
    route("alumni:edit", ({ params }) => {
      const row = state().alumni.find((a) => a.student_id === idParam(params));
      if (!row) return notFound("Alumnus");
      if (row.profile) row.profile = { ...row.profile, photo_file_id: null, photo_url: null };
      return json(row);
    }),
  ),
];

/* ----------------------------------- student CV ----------------------------------- */

const EMPTY_CV: CvData = {
  objective: null,
  education: [],
  experience: [],
  skills: [],
  achievements: [],
  languages: [],
  hobbies: [],
  references: [],
};

function cvRead(studentId: number) {
  const pupil = pupils().find((p) => p.id === studentId);
  if (!pupil) return null;
  const cv = state().cvs.get(studentId);
  return {
    ...EMPTY_CV,
    ...cv,
    student: {
      id: pupil.id,
      admission_no: pupil.admission_no,
      full_name: pupil.full_name,
      class_section_label: classSection(pupil.class_section_id)?.label ?? null,
      roll_no: pupil.roll_no,
      photo_url: null,
    },
    exists: cv !== undefined,
    updated_at: cv?.updated_at ?? null,
  };
}

function currentAccount(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

/** Portal guard: a student/parent who owns `:sid`. */
function portalCv(
  handler: (ctx: { request: Request; sid: number; user: MockAccount }) => Response | Promise<Response>,
) {
  return async ({
    request,
    params,
  }: {
    request: Request;
    params: Record<string, string | readonly string[] | undefined>;
  }) => {
    await delay(LATENCY_MS);
    const user = currentAccount(request);
    if (!user) return apiError(401, "unauthorized", "Authentication required");
    if (user.user_type === "staff")
      return apiError(403, "permission_denied", "Student or parent account required");
    const sid = Number(params.sid);
    const owned =
      user.user_type === "student"
        ? [user.student_id]
        : user.children.map((c) => c.student_id);
    if (!owned.includes(sid)) return apiError(404, "not_found", "Student not found");
    return handler({ request, sid, user });
  };
}

const CV_VIEW = ["cv_build:view", "cv_download:view"];

const cvHandlers = [
  http.get(
    `${API}/student-cv/settings`,
    route(["cv_setting:view", ...CV_VIEW], () => json(state().cvSettings)),
  ),
  http.put(
    `${API}/student-cv/settings`,
    route("cv_setting:edit", async ({ request }) => {
      Object.assign(state().cvSettings, await body(request));
      return json(state().cvSettings);
    }),
  ),
  http.get(
    `${API}/student-cv/students`,
    route(CV_VIEW, ({ url }) => {
      const cs = url.searchParams.get("class_section_id");
      const hasCv = url.searchParams.get("has_cv");
      const rows = pupils()
        .filter((p) => !cs || p.class_section_id === Number(cs))
        .map((p) => ({
          student_id: p.id,
          admission_no: p.admission_no,
          full_name: p.full_name,
          class_section_id: p.class_section_id,
          class_section_label: classSection(p.class_section_id)?.label ?? "",
          roll_no: p.roll_no,
          has_cv: state().cvs.has(p.id),
          cv_updated_at: state().cvs.get(p.id)?.updated_at ?? null,
        }))
        .filter((r) => hasCv === null || String(r.has_cv) === hasCv);
      return paginate(rows, url, {
        searchFields: ["full_name", "admission_no"],
        sortable: ["admission_no", "roll_no", "cv_updated_at"],
      });
    }),
  ),
  http.post(
    `${API}/student-cv/download`,
    route("cv_download:view", () => fileResponse("pdf", "student-cvs.pdf")),
  ),
  http.get(
    `${API}/student-cv/students/:id/pdf`,
    route("cv_download:view", () => fileResponse("pdf", "cv.pdf")),
  ),
  http.get(
    `${API}/student-cv/students/:id`,
    route(CV_VIEW, ({ params }) => {
      const read = cvRead(idParam(params));
      return read ? json(read) : notFound("Student");
    }),
  ),
  http.put(
    `${API}/student-cv/students/:id`,
    route("cv_build:add", async ({ request, params }) => {
      const id = idParam(params);
      if (!pupils().some((p) => p.id === id)) return notFound("Student");
      state().cvs.set(id, { ...EMPTY_CV, ...(await body<CvData>(request)), updated_at: isoNow() });
      return json(cvRead(id));
    }),
  ),
  http.delete(
    `${API}/student-cv/students/:id`,
    route("cv_build:delete", ({ params }) => {
      if (!state().cvs.delete(idParam(params))) return notFound("CV");
      return noContent();
    }),
  ),
  http.get(
    `${API}/portal/students/:sid/cv/pdf`,
    portalCv(() =>
      state().cvSettings.portal_download
        ? fileResponse("pdf", "cv.pdf")
        : apiError(403, "cv_download_disabled", "CV download is disabled"),
    ),
  ),
  http.get(
    `${API}/portal/students/:sid/cv`,
    portalCv(({ sid, user }) => {
      const settings = state().cvSettings;
      if (!settings.portal_edit && !settings.portal_download)
        return apiError(403, "feature_disabled", "The CV is not available in the portal");
      const read = cvRead(sid) ?? { ...EMPTY_CV, exists: false, updated_at: null };
      return json({
        cv: read,
        sections: settings.sections,
        can_edit: settings.portal_edit && user.user_type === "student",
        can_download: settings.portal_download,
      });
    }),
  ),
  http.put(
    `${API}/portal/students/:sid/cv`,
    portalCv(async ({ request, sid, user }) => {
      const settings = state().cvSettings;
      if (!settings.portal_edit || user.user_type !== "student")
        return apiError(403, "cv_edit_disabled", "You cannot edit this CV");
      state().cvs.set(sid, { ...EMPTY_CV, ...(await body<CvData>(request)), updated_at: isoNow() });
      return json({
        cv: cvRead(sid),
        sections: settings.sections,
        can_edit: true,
        can_download: settings.portal_download,
      });
    }),
  ),
];

export const certificatesHandlers = [
  ...certificateHandlers,
  ...idCardHandlers,
  ...alumniHandlers,
  ...cvHandlers,
];
