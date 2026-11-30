import { describe, expect, it } from "vitest";

import type { SmsSettings } from "../schemas";
import { formatBytes } from "./backups-page";
import { draftToUpdate, missingFields } from "./sms-settings-page";
import { bytesToKb, parseKb } from "./upload-rules-page";
import { trimRate } from "./currencies-page";

const SMS: SmsSettings = {
  enabled: true,
  provider: "twilio",
  options: { twilio: { account_sid: "AC1" } },
  secrets: { twilio: { auth_token: { is_set: true, source: "database" } } },
  providers: [
    {
      key: "twilio",
      label: "Twilio",
      fields: [
        { name: "account_sid", label: "Account SID", secret: false, required: true, env_var: null },
        {
          name: "auth_token",
          label: "Auth token",
          secret: true,
          required: true,
          env_var: "TWILIO_AUTH_TOKEN",
        },
      ],
    },
  ],
  secret_storage: "database",
  env_provider: "console",
  effective_source: "database",
  updated_at: null,
};

describe("SMS form helpers", () => {
  it("keeps stored secrets unless typed or cleared", () => {
    const draft = {
      enabled: true,
      provider: "twilio",
      values: { "twilio.account_sid": "AC2" },
      clear: {},
    };
    expect(draftToUpdate(SMS, draft)).toEqual({
      enabled: true,
      provider: "twilio",
      values: { account_sid: "AC2" },
    });
    expect(
      draftToUpdate(SMS, { ...draft, values: { ...draft.values, "twilio.auth_token": "tok" } })
        .values,
    ).toEqual({ account_sid: "AC2", auth_token: "tok" });
    expect(draftToUpdate(SMS, { ...draft, clear: { "twilio.auth_token": true } }).values).toEqual({
      account_sid: "AC2",
      auth_token: "",
    });
  });

  it("lists required fields that are still missing", () => {
    const draft = { enabled: true, provider: "twilio", values: {}, clear: {} };
    expect(missingFields(SMS, draft)).toEqual(["Account SID"]);
    expect(missingFields(SMS, { ...draft, clear: { "twilio.auth_token": true } })).toEqual([
      "Account SID",
      "Auth token",
    ]);
    expect(missingFields(SMS, { ...draft, enabled: false })).toEqual([]);
  });
});

describe("small formatters", () => {
  it("parses KB sizes against the ceiling", () => {
    expect(parseKb("512", 1024 * 1024)).toEqual({ bytes: 512 * 1024 });
    expect(parseKb("2048", 1024 * 1024)).toEqual({ error: "size_too_large" });
    expect(parseKb("1.5", 1024 * 1024)).toEqual({ error: "size_invalid" });
    expect(parseKb("0", 1024 * 1024)).toEqual({ error: "size_invalid" });
    expect(bytesToKb(5 * 1024 * 1024)).toBe("5120");
  });

  it("formats sizes and rates", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(4_812_345)).toBe("4.6 MB");
    expect(formatBytes(null)).toBe("");
    expect(trimRate("83.500000")).toBe("83.5");
    expect(trimRate("1.000000")).toBe("1");
    expect(trimRate("100")).toBe("100");
  });
});
