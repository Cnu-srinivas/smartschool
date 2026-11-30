/**
 * MSW handlers for System Settings (email/SMS, print header/footer, currencies, file types,
 * languages, backups) and Reports -> User Log. Mirrors apps/backend/app/modules/
 * {system_config,languages,backups,user_logs}. Secrets are never echoed back.
 */
import { http, HttpResponse, type HttpResponseResolver } from "msw";

import type {
  Backup,
  BackupSettings,
  Currency,
  EmailSettings,
  EmailSettingsUpdate,
  Language,
  LanguageCreate,
  LanguageUpdate,
  PrintKind,
  PrintTemplate,
  PrintTemplateUpdate,
  SmsSettings,
  SmsSettingsUpdate,
  TranslationOverride,
  TranslationOverrideUpsert,
  UploadCategory,
  UploadRule,
  UploadRuleUpdate,
  UserLogEntry,
} from "@/features/system-config/schemas";

import { db, toMe, tokens, type MockAccount } from "./db";
import {
  API,
  apiError,
  body,
  fileResponse,
  idParam,
  isoNow,
  json,
  newId,
  noContent,
  notFound,
  paginate,
  route,
  scoped,
} from "./module-kit";

const KINDS: PrintKind[] = [
  "fee_receipt",
  "payslip",
  "marksheet",
  "admit_card",
  "certificate",
  "general",
];
const FORBIDDEN = ["svg", "html", "htm", "js", "php", "exe", "sh", "xml", "css"];
const AVAILABLE: Record<UploadCategory, [string, string][]> = {
  images: [
    ["gif", "image/gif"],
    ["jpeg", "image/jpeg"],
    ["jpg", "image/jpeg"],
    ["png", "image/png"],
    ["webp", "image/webp"],
  ],
  documents: [
    ["csv", "text/csv"],
    ["doc", "application/msword"],
    ["docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
    ["pdf", "application/pdf"],
    ["txt", "text/plain"],
    ["xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
  ],
  attachments: [],
};
AVAILABLE.attachments = [...AVAILABLE.images, ...AVAILABLE.documents].sort();
const CEILING: Record<UploadCategory, number> = {
  images: 5 * 1024 * 1024,
  documents: 10 * 1024 * 1024,
  attachments: 10 * 1024 * 1024,
};

function account(request: Request): MockAccount | null {
  const header = request.headers.get("authorization") ?? "";
  const id = tokens.get(header.startsWith("Bearer ") ? header.slice(7) : "");
  return db.accounts.find((a) => a.id === id && a.is_active) ?? null;
}

function signedIn(
  handler: (account: MockAccount, request: Request) => Response | Promise<Response>,
): HttpResponseResolver {
  return ({ request }) => {
    const current = account(request);
    if (!current) return apiError(401, "unauthorized", "Authentication required");
    return handler(current, request);
  };
}

function superadminOnly(perm: string, fn: Parameters<typeof route>[1]): HttpResponseResolver {
  return route(perm, (args) =>
    toMe(args.account).role?.is_superadmin
      ? fn(args)
      : apiError(403, "permission_denied", "Only a super admin can manage backups"),
  );
}

const state = scoped(() => {
  const now = isoNow();
  const email: EmailSettings = {
    enabled: false,
    host: "localhost",
    port: 1025,
    security: "none",
    username: "",
    from_name: "Smart School",
    from_address: "no-reply@smartschool.local",
    reply_to: null,
    timeout_seconds: 30,
    password_set: false,
    password_source: null,
    secret_storage: "environment",
    effective_source: "environment",
    env: {
      backend: "smtp",
      host: "localhost",
      port: 1025,
      from_address: "no-reply@smartschool.local",
      password_set: false,
    },
    updated_at: null,
  };
  const sms: SmsSettings = {
    enabled: false,
    provider: null,
    options: {},
    secrets: { twilio: { auth_token: { is_set: false, source: null } }, console: {} },
    providers: [
      {
        key: "twilio",
        label: "Twilio",
        fields: [
          {
            name: "account_sid",
            label: "Account SID",
            secret: false,
            required: true,
            env_var: null,
          },
          {
            name: "auth_token",
            label: "Auth token",
            secret: true,
            required: true,
            env_var: "TWILIO_AUTH_TOKEN",
          },
          {
            name: "from_number",
            label: "Sender phone number",
            secret: false,
            required: false,
            env_var: null,
          },
          {
            name: "messaging_service_sid",
            label: "Messaging service SID",
            secret: false,
            required: false,
            env_var: null,
          },
        ],
      },
      { key: "console", label: "Console (log only)", fields: [] },
    ],
    secret_storage: "environment",
    env_provider: "console",
    effective_source: "environment",
    updated_at: null,
  };
  const templates: PrintTemplate[] = KINDS.map((kind) => ({
    kind,
    header_html: "",
    footer_html: "",
    header_image_file_id: null,
    header_image_url: null,
    is_configured: false,
    updated_at: null,
  }));
  const currency = (
    code: string,
    name: string,
    symbol: string,
    rate: string,
    active = false,
    places = 2,
  ): Currency => ({
    id: newId(),
    code,
    name,
    symbol,
    decimal_places: places,
    symbol_position: "before",
    exchange_rate: rate,
    is_active: active,
    is_base: code === "USD",
    updated_at: now,
  });
  const currencies = [
    currency("USD", "US Dollar", "$", "1.000000", true),
    currency("EUR", "Euro", "€", "0.920000", true),
    currency("GBP", "Pound Sterling", "£", "0.790000"),
    currency("INR", "Indian Rupee", "₹", "83.500000", true),
    currency("KWD", "Kuwaiti Dinar", "KD", "0.307000", false, 3),
    currency("JPY", "Japanese Yen", "¥", "150.000000", false, 0),
  ];
  const rules: Partial<Record<UploadCategory, UploadRuleUpdate>> = {};
  const language = (
    code: string,
    name: string,
    native: string,
    rtl: boolean,
    builtin: boolean,
  ): Language => ({
    id: newId(),
    code,
    name,
    native_name: native,
    is_rtl: rtl,
    is_enabled: true,
    is_builtin: builtin,
    is_default: code === "en",
    override_count: 0,
    created_at: now,
    updated_at: now,
  });
  const languages = [
    language("en", "English", "English", false, true),
    language("ar", "Arabic", "العربية", true, true),
  ];
  const overrides: TranslationOverride[] = [];
  const preferences = new Map<number, string>();
  const backups: Backup[] = [
    {
      id: newId(),
      filename: "smartschool-20261001-010500.dump",
      status: "completed",
      trigger: "scheduled",
      size_bytes: 4_812_345,
      sha256: "0".repeat(64),
      error: null,
      started_at: now,
      finished_at: now,
      created_by_id: null,
      created_at: now,
    },
  ];
  const backupSettings: BackupSettings = {
    retention_count: 7,
    schedule_enabled: true,
    schedule_hour: 1,
    pg_dump_available: true,
    updated_at: now,
  };
  const results = ["success", "invalid_credentials", "success", "locked", "success"] as const;
  const userLogs: UserLogEntry[] = results.map((result, index) => ({
    id: newId(),
    user_id: result === "success" ? 1 : null,
    username: result === "success" ? "admin" : "unknown",
    user_type: result === "success" ? "staff" : null,
    role_name: result === "success" ? "Super Admin" : null,
    result,
    ip_address: `203.0.113.${10 + index}`,
    user_agent: "Mozilla/5.0 (mock)",
    created_at: new Date(Date.now() - index * 3_600_000).toISOString(),
  }));
  return {
    email,
    sms,
    templates,
    currencies,
    rules,
    languages,
    overrides,
    preferences,
    backups,
    backupSettings,
    userLogs,
    logRetention: 365,
  };
});

function rule(category: UploadCategory): UploadRule {
  const saved = state().rules[category];
  return {
    category,
    extensions: saved?.extensions ?? AVAILABLE[category].map(([e]) => e),
    max_bytes: saved?.max_bytes ?? CEILING[category],
    available: AVAILABLE[category].map(([extension, content_type]) => ({
      extension,
      content_type,
    })),
    ceiling_bytes: CEILING[category],
    forbidden_extensions: FORBIDDEN,
    is_default: saved === undefined,
    updated_at: saved ? isoNow() : null,
  };
}

function languageRead(language: Language): Language {
  const s = state();
  return {
    ...language,
    override_count: s.overrides.filter((o) => o.language_id === language.id).length,
  };
}

function nest(rows: TranslationOverride[]): Record<string, unknown> {
  const result: Record<string, Record<string, unknown>> = {};
  for (const row of rows) {
    let node: Record<string, unknown> = (result[row.namespace] ??= {});
    const parts = row.key.split(".");
    parts.slice(0, -1).forEach((part) => {
      node = (node[part] ??= {}) as Record<string, unknown>;
    });
    node[parts[parts.length - 1] ?? row.key] = row.value;
  }
  return result;
}

export const systemConfigHandlers = [
  // Email / SMS
  http.get(
    `${API}/email-settings`,
    route("email_setting:view", () => json(state().email)),
  ),
  http.put(
    `${API}/email-settings`,
    route("email_setting:edit", async ({ request }) => {
      const input = await body<EmailSettingsUpdate>(request);
      if (input.password)
        return apiError(
          422,
          "secret_storage_unavailable",
          "This server cannot store secrets: set them in the environment instead",
        );
      const s = state();
      const { password: _ignored, ...rest } = input;
      s.email = {
        ...s.email,
        ...rest,
        effective_source: rest.enabled ? "database" : "environment",
        updated_at: isoNow(),
      };
      return json(s.email);
    }),
  ),
  http.post(
    `${API}/email-settings/test`,
    route("email_setting:edit", async ({ request }) => {
      const { to } = await body<{ to: string }>(request);
      return json({
        ok: true,
        via: state().email.effective_source,
        provider: "smtp",
        detail: `Sent to ${to}.`,
      });
    }),
  ),
  http.get(
    `${API}/sms-settings`,
    route("sms_setting:view", () => json(state().sms)),
  ),
  http.put(
    `${API}/sms-settings`,
    route("sms_setting:edit", async ({ request }) => {
      const input = await body<SmsSettingsUpdate>(request);
      const s = state();
      const provider = s.sms.providers.find((p) => p.key === input.provider);
      if (!provider) return apiError(422, "validation_error", "Unknown SMS provider");
      const secretNames = new Set(provider.fields.filter((f) => f.secret).map((f) => f.name));
      if (Object.entries(input.values).some(([k, v]) => secretNames.has(k) && v)) {
        return apiError(
          422,
          "secret_storage_unavailable",
          "This server cannot store secrets: set them in the environment instead",
        );
      }
      const options = Object.fromEntries(
        Object.entries(input.values).filter(([k]) => !secretNames.has(k)),
      );
      s.sms = {
        ...s.sms,
        enabled: input.enabled,
        provider: input.provider,
        options: { ...s.sms.options, [input.provider]: options },
        effective_source: input.enabled ? "database" : "environment",
        updated_at: isoNow(),
      };
      return json(s.sms);
    }),
  ),
  http.post(
    `${API}/sms-settings/test`,
    route("sms_setting:edit", async ({ request }) => {
      const { to } = await body<{ to: string }>(request);
      return json({
        ok: true,
        via: "environment",
        provider: "console",
        detail: `The console provider is active: the message to ${to} was logged, not delivered.`,
      });
    }),
  ),

  // Print header / footer
  http.get(
    `${API}/print-templates`,
    route("print_header_footer:view", () => json(state().templates)),
  ),
  http.put(
    `${API}/print-templates/:kind`,
    route("print_header_footer:edit", async ({ request, params }) => {
      const template = state().templates.find((t) => t.kind === params.kind);
      if (!template) return notFound("Print template");
      const input = await body<PrintTemplateUpdate>(request);
      const clean = (html: string) =>
        html.replace(/<(script|style|iframe)[\s\S]*?<\/\1>/gi, "").replace(/<img[^>]*>/gi, "");
      Object.assign(template, {
        header_html: clean(input.header_html),
        footer_html: clean(input.footer_html),
        header_image_file_id: input.header_image_file_id,
        header_image_url: input.header_image_file_id ? template.header_image_url : null,
        updated_at: isoNow(),
      });
      template.is_configured = Boolean(
        template.header_html || template.footer_html || template.header_image_file_id,
      );
      return json(template);
    }),
  ),
  http.post(
    `${API}/print-templates/:kind/header-image`,
    route("print_header_footer:edit", ({ params }) => {
      const template = state().templates.find((t) => t.kind === params.kind);
      if (!template) return notFound("Print template");
      const id = newId();
      Object.assign(template, {
        header_image_file_id: id,
        header_image_url:
          "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='600' height='80'><rect width='600' height='80' fill='%23e2e8f0'/></svg>",
        is_configured: true,
      });
      return json(template);
    }),
  ),

  // Currencies
  http.get(
    `${API}/currencies`,
    route("currency:view", ({ url }) =>
      json(
        paginate(state().currencies, url, {
          searchFields: ["code", "name"],
          sortable: ["code", "name", "exchange_rate", "is_active"],
          filter: (row, p) => !p.has("is_active") || String(row.is_active) === p.get("is_active"),
        }),
      ),
    ),
  ),
  http.get(
    `${API}/currencies/active`,
    signedIn(() => {
      const items = state().currencies.filter((c) => c.is_active);
      return json({ base: items.find((c) => c.is_base), items });
    }),
  ),
  http.patch(
    `${API}/currencies/:id`,
    route("currency:edit", async ({ request, params }) => {
      const currency = state().currencies.find((c) => c.id === idParam(params));
      if (!currency) return notFound("Currency");
      const input = await body<Partial<Currency>>(request);
      if (currency.is_base && input.exchange_rate && Number(input.exchange_rate) !== 1) {
        return apiError(422, "base_currency_rate", "The base currency's exchange rate is always 1");
      }
      Object.assign(currency, input, {
        exchange_rate: input.exchange_rate
          ? Number(input.exchange_rate).toFixed(6)
          : currency.exchange_rate,
        updated_at: isoNow(),
      });
      return json(currency);
    }),
  ),

  // File types
  http.get(
    `${API}/upload-rules`,
    route("file:view", () => json((["images", "documents", "attachments"] as const).map(rule))),
  ),
  http.get(
    `${API}/upload-rules/effective`,
    signedIn(() => {
      const r = (c: UploadCategory) => ({
        extensions: rule(c).extensions,
        max_bytes: rule(c).max_bytes,
      });
      return json({
        images: r("images"),
        documents: r("documents"),
        attachments: r("attachments"),
      });
    }),
  ),
  http.put(
    `${API}/upload-rules/:category`,
    route("file:add", async ({ request, params }) => {
      const category = params.category as UploadCategory;
      if (!(category in CEILING)) return notFound("Upload category");
      const input = await body<UploadRuleUpdate>(request);
      if (input.max_bytes > CEILING[category])
        return apiError(422, "max_size_too_large", "Too large");
      state().rules[category] = input;
      return json(rule(category));
    }),
  ),
  http.delete(
    `${API}/upload-rules/:category`,
    route("file:delete", ({ params }) => {
      const category = params.category as UploadCategory;
      delete state().rules[category];
      return json(rule(category));
    }),
  ),

  // Languages (public endpoints first)
  http.get(`${API}/languages/enabled`, () => {
    const s = state();
    const enabled = s.languages.filter((l) => l.is_enabled);
    return HttpResponse.json({
      default: s.languages.find((l) => l.is_default)?.code ?? "en",
      items: enabled.map(({ code, name, native_name, is_rtl, is_default }) => ({
        code,
        name,
        native_name,
        is_rtl,
        is_default,
      })),
    });
  }),
  http.get(
    `${API}/languages/me`,
    signedIn((current) => {
      const s = state();
      const locale = s.preferences.get(current.id) ?? null;
      const me = toMe(current);
      return json({
        locale,
        effective: locale ?? s.languages.find((l) => l.is_default)?.code ?? "en",
        can_change:
          me.user_type !== "staff" ||
          Boolean(me.role?.is_superadmin) ||
          me.permissions.includes("language_switcher:view"),
      });
    }),
  ),
  http.put(
    `${API}/languages/me`,
    signedIn(async (current, request) => {
      const { locale } = await body<{ locale: string | null }>(request);
      const s = state();
      if (locale) s.preferences.set(current.id, locale);
      else s.preferences.delete(current.id);
      return json({ locale, effective: locale ?? "en", can_change: true });
    }),
  ),
  http.put(
    `${API}/languages/default`,
    route("language:edit", async ({ request }) => {
      const { code } = await body<{ code: string }>(request);
      const s = state();
      const target = s.languages.find((l) => l.code === code && l.is_enabled);
      if (!target) return apiError(422, "language_not_enabled", "Choose an enabled language");
      for (const l of s.languages) l.is_default = l.code === code;
      return json(languageRead(target));
    }),
  ),
  http.get(`${API}/languages/:code/messages`, ({ params }) => {
    const s = state();
    const language = s.languages.find((l) => l.code === params.code && l.is_enabled);
    if (!language) return notFound("Language");
    const rows = s.overrides.filter((o) => o.language_id === language.id);
    return HttpResponse.json({
      locale: language.code,
      version: String(rows.length),
      messages: nest(rows),
    });
  }),
  http.get(
    `${API}/languages`,
    route("language:view", ({ url }) =>
      json(
        paginate(state().languages.map(languageRead), url, {
          searchFields: ["code", "name", "native_name"],
          sortable: ["code", "name", "is_enabled"],
        }),
      ),
    ),
  ),
  http.post(
    `${API}/languages`,
    route("language:add", async ({ request }) => {
      const input = await body<LanguageCreate>(request);
      const s = state();
      if (s.languages.some((l) => l.code.toLowerCase() === input.code.toLowerCase())) {
        return apiError(409, "conflict", "A language with this code already exists");
      }
      const created: Language = {
        ...input,
        id: newId(),
        is_builtin: false,
        is_default: false,
        override_count: 0,
        created_at: isoNow(),
        updated_at: isoNow(),
      };
      s.languages.push(created);
      return json(created, 201);
    }),
  ),
  http.patch(
    `${API}/languages/:id`,
    route("language:edit", async ({ request, params }) => {
      const language = state().languages.find((l) => l.id === idParam(params));
      if (!language) return notFound("Language");
      const input = await body<LanguageUpdate>(request);
      if (language.is_default && input.is_enabled === false) {
        return apiError(422, "default_language", "The default language cannot be disabled");
      }
      Object.assign(language, input, { updated_at: isoNow() });
      return json(languageRead(language));
    }),
  ),
  http.delete(
    `${API}/languages/:id`,
    route("language:delete", ({ params }) => {
      const s = state();
      const language = s.languages.find((l) => l.id === idParam(params));
      if (!language) return notFound("Language");
      if (language.is_builtin || language.is_default)
        return apiError(409, "conflict", "This language cannot be deleted");
      if (s.overrides.some((o) => o.language_id === language.id))
        return apiError(409, "conflict", "This language still has translations; remove them first");
      s.languages = s.languages.filter((l) => l.id !== language.id);
      return noContent();
    }),
  ),
  http.get(
    `${API}/languages/:id/overrides`,
    route("language:view", ({ url, params }) =>
      json(
        paginate(
          state().overrides.filter((o) => o.language_id === idParam(params)),
          url,
          {
            searchFields: ["key", "value"],
            sortable: ["namespace", "key", "updated_at"],
            filter: (row, p) => !p.get("namespace") || row.namespace === p.get("namespace"),
          },
        ),
      ),
    ),
  ),
  http.put(
    `${API}/languages/:id/overrides`,
    route("language:edit", async ({ request, params }) => {
      const languageId = idParam(params);
      const input = await body<TranslationOverrideUpsert>(request);
      const s = state();
      const existing = s.overrides.find(
        (o) =>
          o.language_id === languageId && o.namespace === input.namespace && o.key === input.key,
      );
      if (existing) {
        existing.value = input.value;
        existing.updated_at = isoNow();
        return json(existing);
      }
      const created = { id: newId(), language_id: languageId, ...input, updated_at: isoNow() };
      s.overrides.push(created);
      return json(created);
    }),
  ),
  http.delete(
    `${API}/languages/:id/overrides/:overrideId`,
    route("language:edit", ({ params }) => {
      const s = state();
      s.overrides = s.overrides.filter((o) => o.id !== Number(params.overrideId));
      return noContent();
    }),
  ),
  http.delete(
    `${API}/languages/:id/overrides`,
    route("language:delete", ({ params }) => {
      const s = state();
      const before = s.overrides.length;
      s.overrides = s.overrides.filter((o) => o.language_id !== idParam(params));
      return json({ message: `${before - s.overrides.length} translations removed` });
    }),
  ),

  // Backups (super admin only)
  http.get(
    `${API}/backups/settings`,
    superadminOnly("backup:view", () => json(state().backupSettings)),
  ),
  http.put(
    `${API}/backups/settings`,
    superadminOnly("backup:add", async ({ request }) => {
      const s = state();
      s.backupSettings = {
        ...s.backupSettings,
        ...(await body<Partial<BackupSettings>>(request)),
        updated_at: isoNow(),
      };
      return json(s.backupSettings);
    }),
  ),
  http.get(
    `${API}/backups`,
    superadminOnly("backup:view", ({ url }) =>
      json(
        paginate(
          [...state().backups].sort((a, b) => b.created_at.localeCompare(a.created_at)),
          url,
          { sortable: ["created_at", "size_bytes", "status"] },
        ),
      ),
    ),
  ),
  http.post(
    `${API}/backups`,
    superadminOnly("backup:add", () => {
      const now = new Date();
      const stamp = now.toISOString().replace(/[-:]/g, "").replace("T", "-").slice(0, 15);
      const backup: Backup = {
        id: newId(),
        filename: `smartschool-${stamp}.dump`,
        status: "completed",
        trigger: "manual",
        size_bytes: 4_900_000,
        sha256: "1".repeat(64),
        error: null,
        started_at: now.toISOString(),
        finished_at: now.toISOString(),
        created_by_id: 1,
        created_at: now.toISOString(),
      };
      state().backups.push(backup);
      return json(backup, 202);
    }),
  ),
  http.get(
    `${API}/backups/:id/download`,
    superadminOnly("backup:view", ({ params }) => {
      const backup = state().backups.find((b) => b.id === idParam(params));
      return backup
        ? fileResponse("csv", backup.filename, "PGDMP mock archive")
        : notFound("Backup");
    }),
  ),
  http.get(
    `${API}/backups/:id/restore-command`,
    superadminOnly("restore:view", ({ params }) =>
      json({
        command: `uv run python -m app.modules.backups.restore --backup-id ${idParam(params)}`,
        steps: [
          "Stop the API and the worker.",
          "Run the command on the server and type the database name.",
          "Start the API and the worker again.",
        ],
      }),
    ),
  ),
  http.delete(
    `${API}/backups/:id`,
    superadminOnly("backup:delete", ({ params }) => {
      const s = state();
      s.backups = s.backups.filter((b) => b.id !== idParam(params));
      return noContent();
    }),
  ),

  // User log
  http.get(
    `${API}/user-logs`,
    route("user_log:view", ({ url }) =>
      json(
        paginate(state().userLogs, url, {
          searchFields: ["username", "ip_address", "role_name"],
          sortable: ["created_at", "username", "result", "ip_address"],
          filter: (row, p) =>
            (!p.get("result") || row.result === p.get("result")) &&
            (!p.get("user_type") || row.user_type === p.get("user_type")),
        }),
      ),
    ),
  ),
  http.get(
    `${API}/user-logs/export`,
    route("user_log:view", () => fileResponse("csv", "user-log.csv")),
  ),
  http.get(
    `${API}/user-logs/settings`,
    route("user_log:view", () => json({ retention_days: state().logRetention, updated_at: null })),
  ),
  http.put(
    `${API}/user-logs/settings`,
    route("user_log:view", async ({ request }) => {
      const { retention_days } = await body<{ retention_days: number }>(request);
      state().logRetention = retention_days;
      return json({ retention_days, updated_at: isoNow() });
    }),
  ),
  http.post(
    `${API}/user-logs/purge`,
    route("user_log:view", async ({ request }) => {
      const { older_than_days } = await body<{ older_than_days: number }>(request);
      const cutoff = Date.now() - older_than_days * 86_400_000;
      const s = state();
      const before = s.userLogs.length;
      s.userLogs = s.userLogs.filter((e) => Date.parse(e.created_at) >= cutoff);
      return json({ deleted: before - s.userLogs.length, cutoff: new Date(cutoff).toISOString() });
    }),
  ),
];
