"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2, Send } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { toast } from "sonner";

import { SwitchField, TextField, TextareaField, applyServerErrors } from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Form,
  FormControl,
  FormField,
  FormItem,
  FormLabel,
  FormMessage,
} from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { usePermission } from "@/lib/permissions";

import { useCompose, useCustomTemplates } from "../api";
import {
  EMPTY_AUDIENCE,
  audienceToApi,
  composeFormSchema,
  isAudienceEmpty,
  smsSegments,
  type Audience,
  type ComposeFormValues,
  type SendChannel,
} from "../schemas";
import { AudienceBuilder } from "./audience-builder";
import { RichTextField } from "./rich-text-editor";

const TEMPLATE_PAGE = { page: 1, size: 100 };

function emptyValues(channel: SendChannel): ComposeFormValues {
  return {
    channels: [channel],
    subject: "",
    email_body: "",
    sms_body: "",
    schedule: false,
    send_at: "",
  };
}

/** Compose an email and/or SMS to an audience, now or at a scheduled time. */
export function ComposePage({ channel }: { channel: SendChannel }) {
  const t = useTranslations("communications");
  const canEmail = usePermission("email", "add");
  const canSms = usePermission("sms", "add");
  const compose = useCompose();
  const [audience, setAudience] = useState<Audience>(EMPTY_AUDIENCE);
  const [audienceError, setAudienceError] = useState(false);
  const form = useForm<ComposeFormValues>({
    resolver: zodResolver(composeFormSchema),
    defaultValues: emptyValues(channel),
  });
  const [channels, smsBody, schedule] = useWatch({
    control: form.control,
    name: ["channels", "sms_body", "schedule"],
  });
  const emailTemplates = useCustomTemplates("email", TEMPLATE_PAGE, channels.includes("email"));
  const smsTemplates = useCustomTemplates("sms", TEMPLATE_PAGE, channels.includes("sms"));
  const allowed = (c: SendChannel) => (c === "email" ? canEmail : canSms);

  const onSubmit = (values: ComposeFormValues) => {
    if (isAudienceEmpty(audience)) {
      setAudienceError(true);
      return;
    }
    const sendAt = values.schedule && values.send_at ? new Date(values.send_at) : null;
    if (sendAt && sendAt.getTime() <= Date.now()) {
      form.setError("send_at", { message: "future_time" });
      return;
    }
    compose.mutate(
      {
        channels: values.channels,
        subject: values.channels.includes("email") ? values.subject : null,
        email_body: values.channels.includes("email") ? values.email_body : null,
        sms_body: values.channels.includes("sms") ? values.sms_body : null,
        audience: audienceToApi(audience),
        send_at: sendAt ? sendAt.toISOString() : null,
      },
      {
        onSuccess: (result) => {
          toast.success(
            result.scheduled_message_id
              ? t("scheduled_ok")
              : t("sent_ok", {
                  recipients: result.recipient_count,
                  queued: result.queued,
                  skipped: result.skipped,
                }),
          );
          form.reset(emptyValues(channel));
          setAudience(EMPTY_AUDIENCE);
        },
        onError: (error) =>
          applyServerErrors(error, form.setError, ["subject", "email_body", "sms_body", "send_at"]),
      },
    );
  };

  return (
    <RequirePermission perm={channel === "email" ? "email:view" : "sms:view"}>
      <PageHeader
        title={channel === "email" ? t("send_email") : t("send_sms")}
        description={t("compose_description")}
      />
      <Form {...form}>
        <form
          onSubmit={form.handleSubmit(onSubmit)}
          noValidate
          className="grid gap-4 lg:grid-cols-5"
        >
          <Card className="lg:col-span-3">
            <CardHeader>
              <CardTitle>{t("message")}</CardTitle>
              <CardDescription>{t("message_hint")}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4">
              <FormField
                control={form.control}
                name="channels"
                render={({ field }) => (
                  <FormItem>
                    <FormLabel>{t("channels")}</FormLabel>
                    <div className="flex gap-4">
                      {(["email", "sms"] as SendChannel[]).map((c) => (
                        <div key={c} className="flex items-center gap-2">
                          <FormControl>
                            <Checkbox
                              id={`channel-${c}`}
                              checked={field.value.includes(c)}
                              disabled={!allowed(c)}
                              onCheckedChange={(on) =>
                                field.onChange(
                                  on === true
                                    ? [...field.value.filter((x) => x !== c), c]
                                    : field.value.filter((x) => x !== c),
                                )
                              }
                            />
                          </FormControl>
                          <Label htmlFor={`channel-${c}`} className="font-normal">
                            {t(`channel_${c}`)}
                          </Label>
                        </div>
                      ))}
                    </div>
                    <FormMessage />
                  </FormItem>
                )}
              />
              {channels.includes("email") ? (
                <>
                  {(emailTemplates.data?.items.length ?? 0) > 0 ? (
                    <Select
                      onValueChange={(id) => {
                        const tpl = emailTemplates.data?.items.find((x) => String(x.id) === id);
                        if (tpl) {
                          form.setValue("subject", tpl.subject ?? "");
                          form.setValue("email_body", tpl.body);
                        }
                      }}
                    >
                      <SelectTrigger
                        aria-label={t("load_email_template")}
                        className="w-full sm:w-72"
                      >
                        <SelectValue placeholder={t("load_email_template")} />
                      </SelectTrigger>
                      <SelectContent>
                        {emailTemplates.data?.items.map((tpl) => (
                          <SelectItem key={tpl.id} value={String(tpl.id)}>
                            {tpl.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  ) : null}
                  <TextField control={form.control} name="subject" label={t("subject")} required />
                  <RichTextField
                    control={form.control}
                    name="email_body"
                    label={t("email_body")}
                    description={t("personalise_hint")}
                    required
                  />
                </>
              ) : null}
              {channels.includes("sms") ? (
                <>
                  {(smsTemplates.data?.items.length ?? 0) > 0 ? (
                    <Select
                      onValueChange={(id) => {
                        const tpl = smsTemplates.data?.items.find((x) => String(x.id) === id);
                        if (tpl) form.setValue("sms_body", tpl.body);
                      }}
                    >
                      <SelectTrigger aria-label={t("load_sms_template")} className="w-full sm:w-72">
                        <SelectValue placeholder={t("load_sms_template")} />
                      </SelectTrigger>
                      <SelectContent>
                        {smsTemplates.data?.items.map((tpl) => (
                          <SelectItem key={tpl.id} value={String(tpl.id)}>
                            {tpl.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  ) : null}
                  <TextareaField
                    control={form.control}
                    name="sms_body"
                    label={t("sms_text")}
                    description={t("sms_counter", {
                      characters: smsBody.length,
                      segments: smsSegments(smsBody),
                    })}
                    rows={4}
                    required
                  />
                </>
              ) : null}
              <SwitchField control={form.control} name="schedule" label={t("schedule_later")} />
              {schedule ? (
                <FormField
                  control={form.control}
                  name="send_at"
                  render={({ field, fieldState }) => (
                    <FormItem>
                      <FormLabel>{t("send_at")}</FormLabel>
                      <FormControl>
                        <Input type="datetime-local" className="w-full sm:w-64" {...field} />
                      </FormControl>
                      {fieldState.error?.message === "future_time" ? (
                        <p className="text-sm text-destructive">{t("future_time")}</p>
                      ) : (
                        <FormMessage />
                      )}
                    </FormItem>
                  )}
                />
              ) : null}
            </CardContent>
          </Card>
          <Card className="lg:col-span-2">
            <CardHeader>
              <CardTitle>{t("audience")}</CardTitle>
              <CardDescription>{t("audience_hint")}</CardDescription>
            </CardHeader>
            <CardContent className="grid gap-4">
              <AudienceBuilder
                value={audience}
                onChange={(next) => {
                  setAudience(next);
                  setAudienceError(false);
                }}
              />
              {audienceError ? (
                <p className="text-sm text-destructive" role="alert">
                  {t("audience_required")}
                </p>
              ) : null}
            </CardContent>
          </Card>
          <div className="flex justify-end lg:col-span-5">
            <Button type="submit" disabled={compose.isPending}>
              {compose.isPending ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <Send aria-hidden className="rtl:rotate-180" />
              )}
              {schedule ? t("schedule_message") : t("send_now")}
            </Button>
          </div>
        </form>
      </Form>
    </RequirePermission>
  );
}
