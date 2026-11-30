/**
 * MSW handlers for the communications admin pages (events and templates, composer,
 * scheduled messages, delivery log, login credentials, notice board) and the admin
 * dashboard widgets (apps/backend/app/modules/{communications,dashboard}).
 * In-app notifications (/notifications) are served by ./portal-handlers.ts.
 */
import { http } from "msw";

import type {
  AudiencePreview,
  CredentialUser,
  MessageLog,
  Notice,
  NotificationEvent,
  ScheduledMessage,
  Template,
  TemplateChannel,
} from "@/features/communications/schemas";
import type { DashboardData, DashboardWidget } from "@/features/dashboard/schemas";

import { db, roleOf, toMe } from "./db";
import {
  API,
  body,
  currentYear,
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
  must,
} from "./module-kit";

const BASE = `${API}/communications`;

const EVENTS: [string, string, string[], string[], string[]][] = [
  // key, label, variables, default channels, audiences
  [
    "student_admission",
    "Student admission",
    ["student_name", "admission_no", "class_section", "admission_date", "academic_year"],
    ["email"],
    ["student", "guardian"],
  ],
  [
    "login_credential",
    "Login credentials",
    ["username", "set_password_url", "expires_hours", "login_url"],
    ["email"],
    ["student", "guardian", "staff"],
  ],
  [
    "fee_due_reminder",
    "Fee due reminder",
    ["student_name", "fee_name", "due_date", "amount_due", "currency"],
    ["email", "in_app"],
    ["student", "guardian"],
  ],
  [
    "fee_payment_received",
    "Fee payment received",
    ["student_name", "amount", "currency", "receipt_no", "paid_on"],
    ["email", "in_app"],
    ["student", "guardian"],
  ],
  [
    "exam_result_published",
    "Exam result published",
    ["student_name", "exam_name", "result_url"],
    ["email", "in_app"],
    ["student", "guardian"],
  ],
  [
    "absent_student",
    "Student absent",
    ["student_name", "class_section", "date", "period"],
    ["sms"],
    ["guardian", "student"],
  ],
  [
    "leave_status",
    "Leave status changed",
    ["applicant_name", "status", "from_date", "to_date", "remarks"],
    ["email", "in_app"],
    ["student", "guardian", "staff"],
  ],
  [
    "notice_published",
    "Notice published",
    ["notice_title", "publish_date"],
    ["in_app"],
    ["student", "guardian", "staff"],
  ],
];

const state = scoped(() => {
  const events: NotificationEvent[] = EVENTS.map(
    ([key, label, variables, channels, audiences]) => ({
      key,
      label,
      description: label,
      variables: ["school_name", "recipient_name", ...variables],
      sample: Object.fromEntries(variables.map((v) => [v, `{${v}}`])),
      audiences,
      settings: {
        email_enabled: channels.includes("email"),
        sms_enabled: channels.includes("sms"),
        in_app_enabled: channels.includes("in_app"),
        send_to_student: audiences.includes("student"),
        send_to_guardian: audiences.includes("guardian"),
        send_to_staff: audiences.includes("staff"),
      },
    }),
  );
  const custom: Template[] = [
    {
      id: 2701,
      channel: "email",
      event_key: null,
      event_label: null,
      name: "Holiday announcement",
      subject: "School closed on {{ date }}",
      body: "<p>Dear {{ recipient_name }}, the school is closed.</p>",
      provider_template_id: null,
      is_default: false,
      variables: ["school_name", "recipient_name"],
      updated_at: isoNow(),
    },
  ];
  const logs: MessageLog[] = pupils()
    .slice(0, 6)
    .map((p, i) => ({
      id: 2801 + i,
      channel: i % 2 ? "sms" : "email",
      event_key: i % 3 ? "fee_payment_received" : "absent_student",
      batch_id: `batch-${i}`,
      scheduled_message_id: null,
      recipient_type: "guardian",
      recipient_ref_id: p.guardian_id,
      recipient_user_id: null,
      recipient_name: p.guardian_name,
      to_address: i % 2 ? p.guardian_phone : `${p.last_name.toLowerCase()}@mail.test`,
      subject: i % 2 ? null : "Payment received",
      body: `Message for ${p.full_name}`,
      html_body: null,
      status: i === 4 ? "failed" : "sent",
      provider_message_id: null,
      error: i === 4 ? "Mailbox unavailable" : null,
      attempts: 1,
      sent_at: i === 4 ? null : isoNow(),
      created_by_id: null,
      created_at: isoNow(),
    }));
  const scheduled: ScheduledMessage[] = [];
  const notices: Notice[] = [
    {
      id: 2901,
      title: "Sports day",
      body_html: "<p>The annual sports day is next Friday.</p>",
      audience_all_staff: true,
      audience_role_ids: [],
      audience_students: true,
      audience_parents: true,
      publish_date: today(),
      expiry_date: daysFromToday(14),
      send_notification: false,
      notified_at: null,
      state: "active",
      attachments: [],
      created_by_id: 1,
      created_by_name: "Super Admin",
      read_count: 3,
      is_read: false,
      created_at: isoNow(),
      updated_at: isoNow(),
    },
  ];
  return { events, overrides: new Map<string, Template>(), custom, logs, scheduled, notices };
});

function eventTemplate(key: string, channel: TemplateChannel): Template {
  const override = state().overrides.get(`${key}:${channel}`);
  if (override) return override;
  const event = must(state().events.find((e) => e.key === key));
  return {
    id: null,
    channel,
    event_key: key,
    event_label: event.label,
    name: event.label,
    subject: channel === "email" ? `${event.label}: {{ student_name }}` : null,
    body:
      channel === "email"
        ? `<p>Dear {{ recipient_name }},</p><p>${event.label}.</p>`
        : `${event.label} - {{ school_name }}`,
    provider_template_id: null,
    is_default: true,
    variables: event.variables,
    updated_at: null,
  };
}

/* --------------------------------- dashboard ---------------------------------- */

function widgets(permissions: string[], superadmin: boolean): DashboardWidget[] {
  const active = pupils().filter((p) => p.is_active);
  const all: DashboardWidget[] = [
    {
      key: "student_count_widget",
      title: "Students",
      kind: "stat",
      size: "sm",
      order: 10,
      error: null,
      data: { value: active.length, format: "number", hint: "admitted_this_month", hint_value: 2 },
    },
    {
      key: "staff_role_count_widget",
      title: "Staff by role",
      kind: "bar",
      size: "md",
      order: 20,
      error: null,
      data: {
        series: db.roles.map((r) => ({
          label: r.name,
          value: db.accounts.filter((a) => a.role_id === r.id).length,
        })),
        format: "number",
      },
    },
    {
      key: "monthly_fees_collection_widget",
      title: "Fees collected this month",
      kind: "stat",
      size: "sm",
      order: 30,
      error: null,
      data: { value: "8450.00", format: "money", hint: "payments", hint_value: 12 },
    },
    {
      key: "fees_awaiting_payment_widget",
      title: "Fees awaiting payment",
      kind: "stat",
      size: "sm",
      order: 32,
      error: null,
      data: { value: "15600.00", format: "money", hint: "students_with_dues", hint_value: 14 },
    },
    {
      key: "monthly_expense_widget",
      title: "Expenses this month",
      kind: "stat",
      size: "sm",
      order: 34,
      error: null,
      data: { value: "3120.00", format: "money", hint: "entries", hint_value: 5 },
    },
    {
      key: "student_present_today_widget",
      title: "Students present today",
      kind: "stat",
      size: "sm",
      order: 36,
      error: null,
      data: {
        value: active.length - 3,
        format: "number",
        hint: "out_of",
        hint_value: active.length,
      },
    },
    {
      key: "staff_present_today_widget",
      title: "Staff present today",
      kind: "stat",
      size: "sm",
      order: 37,
      error: null,
      data: { value: 18, format: "number", hint: "out_of", hint_value: 22 },
    },
    {
      key: "student_approved_leave_widget",
      title: "Students on approved leave today",
      kind: "stat",
      size: "sm",
      order: 38,
      error: null,
      data: { value: 1, format: "number", hint: "upcoming", hint_value: 2 },
    },
    {
      key: "staff_approved_leave_widget",
      title: "Staff on approved leave today",
      kind: "stat",
      size: "sm",
      order: 39,
      error: null,
      data: { value: 1, format: "number", hint: "upcoming", hint_value: 0 },
    },
    {
      key: "student_head_count_widget",
      title: "Students by class",
      kind: "bar",
      size: "md",
      order: 40,
      error: null,
      data: {
        series: referenceData()
          .classSections.slice(0, 5)
          .map((cs) => ({
            label: cs.class_name,
            value: active.filter((p) => p.class_section_id === cs.id).length,
          })),
        format: "number",
      },
    },
    {
      key: "today_attendance_widget",
      title: "Attendance today",
      kind: "donut",
      size: "md",
      order: 50,
      error: null,
      data: {
        series: [
          { label: "Present", value: active.length - 3 },
          { label: "Absent", value: 3 },
        ],
        value: active.length,
        format: "number",
      },
    },
    {
      key: "fees_overview_widget",
      title: "Fees overview",
      kind: "donut",
      size: "md",
      order: 60,
      error: null,
      data: {
        series: [
          { label: "paid", value: 16800 },
          { label: "due", value: 15600 },
          { label: "discount", value: 900 },
        ],
        value: "33300.00",
        format: "money",
      },
    },
    {
      key: "fees_collection_expense_yearly_chart",
      title: "Fees collection and expenses this academic year",
      kind: "bar",
      size: "lg",
      order: 82,
      error: null,
      data: {
        keys: ["fees", "expense"],
        format: "money",
        totals: { fees: "16800.00", expense: "7400.00" },
        series: ["04", "05", "06", "07", "08", "09"].map((m, i) => ({
          label: `${currentYear().start_date.slice(0, 4)}-${m}`,
          value: 2000 + i * 300,
          values: { fees: 2000 + i * 300, expense: 1000 + i * 100 },
        })),
      },
    },
  ];
  return all.filter((w) => superadmin || permissions.includes(`${w.key}:view`));
}

export const communicationsHandlers = [
  http.get(
    `${API}/dashboard/widgets`,
    route(null, ({ account }) => {
      const me = toMe(account);
      const data: DashboardData = {
        academic_year_id: currentYear().id,
        today: today(),
        widgets: widgets(me.permissions, Boolean(me.role?.is_superadmin)),
      };
      return json(data);
    }),
  ),
  http.get(
    `${BASE}/events`,
    route(["notification_setting:view", "email_template:view", "sms_template:view"], () =>
      json(state().events),
    ),
  ),
  http.put(
    `${BASE}/events/:key/settings`,
    route("notification_setting:edit", async ({ request, params }) => {
      const event = state().events.find((e) => e.key === params.key);
      if (!event) return notFound("Event");
      event.settings = { ...event.settings, ...(await body(request)) };
      return json(event);
    }),
  ),
  http.get(
    `${BASE}/templates/events`,
    route(["email_template:view", "sms_template:view"], ({ url }) => {
      const channel = (url.searchParams.get("channel") ?? "email") as TemplateChannel;
      return json(state().events.map((e) => eventTemplate(e.key, channel)));
    }),
  ),
  http.put(
    `${BASE}/templates/events/:key/:channel`,
    route(["email_template:edit", "sms_template:edit"], async ({ request, params }) => {
      const channel = params.channel as TemplateChannel;
      const input = await body<{ subject?: string | null; body: string }>(request);
      const row: Template = {
        ...eventTemplate(String(params.key), channel),
        id: newId(),
        subject: input.subject ?? null,
        body: input.body,
        is_default: false,
        updated_at: isoNow(),
      };
      state().overrides.set(`${String(params.key)}:${channel}`, row);
      return json(row);
    }),
  ),
  http.delete(
    `${BASE}/templates/events/:key/:channel`,
    route(["email_template:edit", "sms_template:edit"], ({ params }) => {
      state().overrides.delete(`${String(params.key)}:${String(params.channel)}`);
      return json(eventTemplate(String(params.key), params.channel as TemplateChannel));
    }),
  ),
  http.post(
    `${BASE}/templates/preview`,
    route(["email_template:view", "sms_template:view"], async ({ request }) => {
      const input = await body<{ channel: TemplateChannel; subject?: string | null; body: string }>(
        request,
      );
      const text = input.body.replace(/<[^>]+>/g, " ").replace(/\{\{\s*(\w+)\s*\}\}/g, "[$1]");
      return json({
        subject: input.subject ?? null,
        html: input.channel === "email" ? input.body : null,
        text,
        characters: text.length,
        sms_segments: input.channel === "sms" ? Math.max(1, Math.ceil(text.length / 160)) : null,
      });
    }),
  ),
  http.get(
    `${BASE}/templates`,
    route(["email_template:view", "sms_template:view", "email:add", "sms:add"], ({ url }) =>
      paginate(state().custom, url, {
        searchFields: ["name"],
        filter: (row, q) => !q.get("channel") || row.channel === q.get("channel"),
      }),
    ),
  ),
  http.post(
    `${BASE}/templates`,
    route(["email_template:add", "sms_template:add"], async ({ request }) => {
      const input = await body<{
        channel: TemplateChannel;
        name: string;
        subject?: string | null;
        body: string;
      }>(request);
      const row: Template = {
        id: newId(),
        channel: input.channel,
        event_key: null,
        event_label: null,
        name: input.name,
        subject: input.subject ?? null,
        body: input.body,
        provider_template_id: null,
        is_default: false,
        variables: ["school_name", "recipient_name"],
        updated_at: isoNow(),
      };
      state().custom.push(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${BASE}/templates/:id`,
    route(["email_template:edit", "sms_template:edit"], async ({ request, params }) => {
      const row = state().custom.find((t) => t.id === idParam(params));
      if (!row) return notFound("Template");
      Object.assign(row, await body(request), { updated_at: isoNow() });
      return json(row);
    }),
  ),
  http.delete(
    `${BASE}/templates/:id`,
    route(["email_template:delete", "sms_template:delete"], ({ params }) => {
      const s = state();
      s.custom = s.custom.filter((t) => t.id !== idParam(params));
      return noContent();
    }),
  ),
  http.get(
    `${BASE}/audience/class-sections`,
    route(["email:view", "sms:view", "email:add", "sms:add"], () =>
      json(
        referenceData().classSections.map((cs) => ({
          id: cs.id,
          label: cs.label,
          class_id: cs.class_id,
          class_name: cs.class_name,
          section_name: cs.section_name,
        })),
      ),
    ),
  ),
  http.get(
    `${BASE}/audience/roles`,
    route(null, () => json(db.roles.map((r) => ({ id: r.id, name: r.name })))),
  ),
  http.get(
    `${BASE}/audience/search`,
    route(["email:view", "sms:view", "email:add", "sms:add"], ({ url }) => {
      const q = (url.searchParams.get("q") ?? "").toLowerCase();
      return json(
        pupils()
          .filter((p) => p.full_name.toLowerCase().includes(q))
          .slice(0, 10)
          .map((p) => ({
            type: "student",
            id: p.id,
            name: p.full_name,
            description: p.admission_no,
            email: p.email,
            phone: null,
          })),
      );
    }),
  ),
  http.post(
    `${BASE}/audience/preview`,
    route(["email:view", "sms:view", "email:add", "sms:add"], () => {
      const sample = pupils().slice(0, 5);
      const preview: AudiencePreview = {
        total: pupils().length,
        with_email: pupils().filter((p) => p.email).length,
        with_phone: pupils().length,
        sample: sample.map((p) => ({
          type: "guardian",
          ref_id: p.guardian_id,
          name: p.guardian_name,
          email: null,
          phone: p.guardian_phone,
        })),
      };
      return json(preview);
    }),
  ),
  http.post(
    `${BASE}/messages`,
    route(["email:add", "sms:add"], async ({ request, account }) => {
      const input = await body<{
        channels: ("email" | "sms")[];
        subject?: string | null;
        email_body?: string | null;
        sms_body?: string | null;
        send_at?: string | null;
        audience?: ScheduledMessage["audience"];
      }>(request);
      const batch = `batch-${newId()}`;
      if (input.send_at && input.send_at > isoNow()) {
        const row: ScheduledMessage = {
          id: newId(),
          channels: input.channels,
          subject: input.subject ?? null,
          email_body: input.email_body ?? null,
          sms_body: input.sms_body ?? null,
          audience: input.audience ?? ({} as ScheduledMessage["audience"]),
          send_at: input.send_at,
          status: "scheduled",
          batch_id: batch,
          recipient_count: pupils().length,
          processed_at: null,
          error: null,
          created_by_id: account.id,
          created_at: isoNow(),
        };
        state().scheduled.unshift(row);
        return json(
          {
            batch_id: batch,
            scheduled_message_id: row.id,
            recipient_count: row.recipient_count,
            queued: 0,
            skipped: 0,
            failed: 0,
          },
          201,
        );
      }
      return json(
        {
          batch_id: batch,
          scheduled_message_id: null,
          recipient_count: pupils().length,
          queued: pupils().length,
          skipped: 0,
          failed: 0,
        },
        201,
      );
    }),
  ),
  http.get(
    `${BASE}/scheduled`,
    route("schedule_email_sms_log:view", ({ url }) =>
      paginate(state().scheduled, url, {
        filter: (row, q) => !q.get("status") || row.status === q.get("status"),
      }),
    ),
  ),
  http.post(
    `${BASE}/scheduled/:id/cancel`,
    route("schedule_email_sms_log:edit", ({ params }) => {
      const row = state().scheduled.find((m) => m.id === idParam(params));
      if (!row) return notFound("Scheduled message");
      row.status = "cancelled";
      return json(row);
    }),
  ),
  http.get(
    `${BASE}/logs`,
    route("email_sms_log:view", ({ url }) =>
      paginate(state().logs, url, {
        searchFields: ["recipient_name", "to_address", "subject"],
        filter: (row, q) =>
          (!q.get("channel") || row.channel === q.get("channel")) &&
          (!q.get("status") || row.status === q.get("status")),
      }),
    ),
  ),
  http.get(
    `${BASE}/logs/:id`,
    route("email_sms_log:view", ({ params }) => {
      const row = state().logs.find((l) => l.id === idParam(params));
      return row ? json(row) : notFound("Message");
    }),
  ),
  http.post(
    `${BASE}/logs/resend`,
    route(["email:add", "sms:add"], async ({ request }) => {
      const { log_ids = [] } = await body<{ log_ids?: number[] }>(request);
      let requeued = 0;
      for (const log of state().logs.filter(
        (l) => log_ids.includes(l.id) && l.status === "failed",
      )) {
        Object.assign(log, {
          status: "sent",
          error: null,
          sent_at: isoNow(),
          attempts: log.attempts + 1,
        });
        requeued += 1;
      }
      return json({ requeued, ignored: log_ids.length - requeued });
    }),
  ),
  http.get(
    `${BASE}/login-credentials/users`,
    route("login_credentials_send:view", ({ url }) =>
      paginate(
        db.accounts
          .filter((a) => a.is_active)
          .map((a): CredentialUser => ({
            user_id: a.id,
            username: a.username,
            full_name: a.full_name,
            user_type: a.user_type,
            email: a.email,
            phone: null,
            last_login_at: a.last_login_at,
          })),
        url,
        {
          searchFields: ["username", "full_name", "email"],
          filter: (row, q) => !q.get("user_type") || row.user_type === q.get("user_type"),
        },
      ),
    ),
  ),
  http.post(
    `${BASE}/login-credentials`,
    route("login_credentials_send:add", async ({ request }) => {
      const { user_ids = [] } = await body<{ user_ids?: number[] }>(request);
      return json({ users: user_ids.length, queued: user_ids.length, skipped: 0, failed: 0 });
    }),
  ),
  http.get(
    `${API}/notices/feed`,
    route(null, ({ url, account }) => {
      const role = roleOf(account);
      return paginate(
        state().notices.filter(
          (n) =>
            n.state === "active" &&
            (n.audience_all_staff || (role && n.audience_role_ids.includes(role.id))),
        ),
        url,
      );
    }),
  ),
  http.post(
    `${API}/notices/feed/:id/read`,
    route(null, ({ params }) => {
      const row = state().notices.find((n) => n.id === idParam(params));
      if (!row) return notFound("Notice");
      row.is_read = true;
      return json(row);
    }),
  ),
  http.get(
    `${API}/notices`,
    route("notice_board:view", ({ url }) =>
      paginate(state().notices, url, {
        searchFields: ["title"],
        filter: (row, q) => !q.get("state") || row.state === q.get("state"),
      }),
    ),
  ),
  http.post(
    `${API}/notices`,
    route("notice_board:add", async ({ request, account }) => {
      const input = await body<Partial<Notice>>(request);
      const row: Notice = {
        id: newId(),
        title: input.title ?? "",
        body_html: input.body_html ?? "",
        audience_all_staff: Boolean(input.audience_all_staff),
        audience_role_ids: input.audience_role_ids ?? [],
        audience_students: Boolean(input.audience_students),
        audience_parents: Boolean(input.audience_parents),
        publish_date: input.publish_date ?? today(),
        expiry_date: input.expiry_date ?? null,
        send_notification: Boolean(input.send_notification),
        notified_at: null,
        state: (input.publish_date ?? today()) > today() ? "upcoming" : "active",
        attachments: [],
        created_by_id: account.id,
        created_by_name: account.full_name,
        read_count: 0,
        is_read: null,
        created_at: isoNow(),
        updated_at: isoNow(),
      };
      state().notices.unshift(row);
      return json(row, 201);
    }),
  ),
  http.patch(
    `${API}/notices/:id`,
    route("notice_board:edit", async ({ request, params }) => {
      const row = state().notices.find((n) => n.id === idParam(params));
      if (!row) return notFound("Notice");
      Object.assign(row, await body(request), { updated_at: isoNow() });
      return json(row);
    }),
  ),
  http.delete(
    `${API}/notices/:id`,
    route("notice_board:delete", ({ params }) => {
      const s = state();
      s.notices = s.notices.filter((n) => n.id !== idParam(params));
      return noContent();
    }),
  ),
];
