"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, Loader2, Send } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { TextField, TextareaField, applyServerErrors } from "@/components/form";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Form } from "@/components/ui/form";
import { api, isApiError } from "@/lib/api-client";

import { contactFormSchema, nullIfBlank, type ContactFormValues } from "../schemas";

const EMPTY: ContactFormValues = {
  name: "",
  email: "",
  phone: "",
  subject: "",
  message: "",
  website: "",
};

export function sendContactMessage(values: ContactFormValues) {
  return api.post<{ message: string }>(
    "/public/cms/contact",
    {
      name: values.name.trim(),
      email: values.email.trim(),
      phone: nullIfBlank(values.phone),
      subject: values.subject.trim(),
      message: values.message.trim(),
      website: nullIfBlank(values.website),
    },
    { anonymous: true, skipAuthRefresh: true },
  );
}

/** Public contact form (rate-limited by the API; `website` is a honeypot). */
export function ContactForm() {
  const t = useTranslations("cmsSite");
  const [sent, setSent] = useState(false);
  const form = useForm<ContactFormValues>({
    resolver: zodResolver(contactFormSchema),
    defaultValues: EMPTY,
  });
  const send = useMutation({
    mutationFn: sendContactMessage,
    meta: { silentError: true },
  });

  if (sent) {
    return (
      <Alert role="status">
        <CheckCircle2 aria-hidden />
        <AlertTitle>{t("message_sent_title")}</AlertTitle>
        <AlertDescription>
          <p>{t("message_sent")}</p>
          <Button
            variant="link"
            className="h-auto p-0"
            onClick={() => {
              form.reset(EMPTY);
              setSent(false);
            }}
          >
            {t("send_another")}
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  const error = send.error;
  const errorText = !error
    ? null
    : isApiError(error) && error.status === 429
      ? t("too_many_messages")
      : isApiError(error) && error.status === 422
        ? t("check_fields")
        : t("send_failed");

  return (
    <Form {...form}>
      <form
        noValidate
        className="space-y-4"
        onSubmit={form.handleSubmit((values) =>
          send.mutate(values, {
            onSuccess: () => setSent(true),
            onError: (err) =>
              applyServerErrors(err, form.setError, [
                "name",
                "email",
                "phone",
                "subject",
                "message",
              ]),
          }),
        )}
      >
        {errorText ? (
          <Alert variant="destructive" role="alert">
            <AlertDescription>{errorText}</AlertDescription>
          </Alert>
        ) : null}
        <div className="grid gap-4 sm:grid-cols-2">
          <TextField
            control={form.control}
            name="name"
            label={t("your_name")}
            required
            autoComplete="name"
          />
          <TextField
            control={form.control}
            name="email"
            type="email"
            label={t("your_email")}
            required
            autoComplete="email"
            dir="ltr"
          />
        </div>
        <TextField
          control={form.control}
          name="phone"
          type="tel"
          label={t("your_phone")}
          autoComplete="tel"
          dir="ltr"
        />
        <TextField control={form.control} name="subject" label={t("subject")} required />
        <TextareaField
          control={form.control}
          name="message"
          label={t("message")}
          required
          rows={6}
        />
        {/* Honeypot: invisible to people and assistive tech; bots fill it in. */}
        <div aria-hidden="true" className="absolute -start-[10000px] size-px overflow-hidden">
          <label htmlFor="contact-website">{t("honeypot_label")}</label>
          <input
            id="contact-website"
            type="text"
            tabIndex={-1}
            autoComplete="off"
            {...form.register("website")}
          />
        </div>
        <Button
          type="submit"
          disabled={send.isPending}
          className="bg-[var(--site-primary)] text-[var(--site-primary-fg)] hover:bg-[var(--site-primary)]/90"
        >
          {send.isPending ? <Loader2 className="animate-spin" aria-hidden /> : <Send aria-hidden />}
          {t("send_message")}
        </Button>
      </form>
    </Form>
  );
}
