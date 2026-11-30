"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ExternalLink, Loader2, Save } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useEffect, useMemo } from "react";
import { useForm, type FieldPath } from "react-hook-form";
import { toast } from "sonner";

import { ErrorState } from "@/components/error-state";
import {
  CheckboxField,
  FieldShell,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Form, FormControl, FormField } from "@/components/ui/form";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { usePermission } from "@/lib/permissions";

import { useCmsSettings, useSaveCmsSettings, type SettingsInput } from "../api";
import {
  HOME_SECTIONS,
  SOCIAL_NETWORKS,
  nullIfBlank,
  settingsFormSchema,
  type CmsSettings,
  type SettingsFormValues,
} from "../schemas";
import { ContactMessages } from "./contact-messages";
import { MediaPickerField } from "./media-picker";
import { useCmsMessages } from "./shared";

function toForm(s: CmsSettings): SettingsFormValues {
  return {
    is_enabled: s.is_enabled,
    primary_color: s.primary_color,
    accent_color: s.accent_color,
    favicon_media_id: s.favicon_media_id,
    contact_email: s.contact_email ?? "",
    contact_phone: s.contact_phone ?? "",
    contact_address: s.contact_address ?? "",
    footer_text: s.footer_text ?? "",
    map_embed_url: s.map_embed_url ?? "",
    seo_description: s.seo_description ?? "",
    show_apply_link: s.show_apply_link,
    social_links: Object.fromEntries(
      SOCIAL_NETWORKS.map((n) => [n, s.social_links[n] ?? ""]),
    ) as SettingsFormValues["social_links"],
    home_sections: { ...s.home_sections },
  };
}

export function toSettingsInput(values: SettingsFormValues): SettingsInput {
  return {
    is_enabled: values.is_enabled,
    primary_color: values.primary_color,
    accent_color: values.accent_color,
    favicon_media_id: values.favicon_media_id,
    contact_email: nullIfBlank(values.contact_email),
    contact_phone: nullIfBlank(values.contact_phone),
    contact_address: nullIfBlank(values.contact_address),
    footer_text: nullIfBlank(values.footer_text),
    map_embed_url: nullIfBlank(values.map_embed_url),
    seo_description: nullIfBlank(values.seo_description),
    show_apply_link: values.show_apply_link,
    social_links: Object.fromEntries(
      Object.entries(values.social_links)
        .map(([k, v]) => [k, v.trim()])
        .filter(([, v]) => v !== ""),
    ),
    home_sections: values.home_sections,
  };
}

function ColorField({
  form,
  name,
  label,
}: {
  form: ReturnType<typeof useForm<SettingsFormValues>>;
  name: "primary_color" | "accent_color";
  label: string;
}) {
  return (
    <FormField
      control={form.control}
      name={name}
      render={({ field }) => (
        <FieldShell label={label}>
          <div className="flex items-center gap-2">
            <input
              type="color"
              aria-label={label}
              value={/^#[0-9a-f]{6}$/i.test(field.value) ? field.value : "#000000"}
              onChange={(e) => field.onChange(e.target.value)}
              className="h-9 w-12 cursor-pointer rounded border bg-transparent p-0.5"
            />
            <FormControl>
              <Input
                {...field}
                dir="ltr"
                className="w-32 font-mono"
                maxLength={7}
                aria-label={label}
              />
            </FormControl>
          </div>
        </FieldShell>
      )}
    />
  );
}

function SettingsForm({ settings }: { settings: CmsSettings }) {
  const t = useTranslations("cms");
  const msg = useCmsMessages();
  const canEdit = usePermission("front_cms_setting", "edit");
  const schema = useMemo(() => settingsFormSchema(msg), [msg]);
  const form = useForm<SettingsFormValues>({
    resolver: zodResolver(schema),
    defaultValues: toForm(settings),
  });
  const save = useSaveCmsSettings();
  const mapUrl = form.watch("map_embed_url");
  const savedMap = settings.map_embed_url;

  useEffect(() => {
    form.reset(toForm(settings));
  }, [settings, form]);

  return (
    <Form {...form}>
      <form
        className="space-y-4"
        onSubmit={form.handleSubmit((values) =>
          save.mutate(toSettingsInput(values), {
            onSuccess: () => toast.success(t("settings_saved")),
            onError: (error) =>
              applyServerErrors(error, form.setError, [
                "primary_color",
                "accent_color",
                "contact_email",
                "map_embed_url",
                "footer_text",
                "seo_description",
                ...SOCIAL_NETWORKS.map((n) => `social_links.${n}` as FieldPath<SettingsFormValues>),
              ]),
          }),
        )}
      >
        <fieldset disabled={!canEdit || save.isPending} className="space-y-4">
          <Tabs defaultValue="site">
            <TabsList>
              <TabsTrigger value="site">{t("settings_tab_site")}</TabsTrigger>
              <TabsTrigger value="contact">{t("settings_tab_contact")}</TabsTrigger>
            </TabsList>
            <TabsContent value="site" className="space-y-4 pt-2">
              <Card>
                <CardHeader>
                  <CardTitle>{t("public_website")}</CardTitle>
                  <CardDescription>{t("public_website_hint")}</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <SwitchField
                    control={form.control}
                    name="is_enabled"
                    label={t("enable_site")}
                    description={t("enable_site_hint")}
                  />
                  <SwitchField
                    control={form.control}
                    name="show_apply_link"
                    label={t("show_apply_link")}
                    description={t("show_apply_link_hint")}
                  />
                  <TextareaField
                    control={form.control}
                    name="seo_description"
                    label={t("site_description")}
                    description={t("site_description_hint")}
                  />
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>{t("branding")}</CardTitle>
                  <CardDescription>
                    {t.rich("branding_hint", {
                      link: (chunks) => (
                        <Link href="/admin/settings" className="underline underline-offset-2">
                          {chunks}
                        </Link>
                      ),
                    })}
                  </CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="flex items-center gap-3">
                    <div className="flex size-12 items-center justify-center overflow-hidden rounded-md border bg-muted">
                      {settings.school_logo_url ? (
                        // eslint-disable-next-line @next/next/no-img-element -- API-served public file
                        <img
                          src={settings.school_logo_url}
                          alt=""
                          className="size-full object-contain"
                        />
                      ) : null}
                    </div>
                    <span className="font-medium">{settings.school_name}</span>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <ColorField form={form} name="primary_color" label={t("primary_color")} />
                    <ColorField form={form} name="accent_color" label={t("accent_color")} />
                  </div>
                  <MediaPickerField
                    form={form}
                    name="favicon_media_id"
                    label={t("favicon")}
                    description={t("favicon_hint")}
                    initial={settings.favicon}
                  />
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>{t("home_sections")}</CardTitle>
                  <CardDescription>{t("home_sections_hint")}</CardDescription>
                </CardHeader>
                <CardContent className="grid gap-3 sm:grid-cols-2">
                  {HOME_SECTIONS.map((section) => (
                    <CheckboxField
                      key={section}
                      control={form.control}
                      name={`home_sections.${section}`}
                      label={t(`home_section.${section}`)}
                    />
                  ))}
                </CardContent>
              </Card>
            </TabsContent>
            <TabsContent value="contact" className="space-y-4 pt-2">
              <Card>
                <CardHeader>
                  <CardTitle>{t("contact_details")}</CardTitle>
                  <CardDescription>{t("contact_details_hint")}</CardDescription>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <TextField
                      control={form.control}
                      name="contact_email"
                      type="email"
                      label={t("contact_email")}
                      description={t("contact_email_hint")}
                      dir="ltr"
                    />
                    <TextField
                      control={form.control}
                      name="contact_phone"
                      label={t("contact_phone")}
                      dir="ltr"
                    />
                  </div>
                  <TextareaField
                    control={form.control}
                    name="contact_address"
                    label={t("contact_address")}
                  />
                  <TextareaField
                    control={form.control}
                    name="map_embed_url"
                    label={t("map_embed_url")}
                    description={t("map_embed_url_hint")}
                  />
                  {savedMap && mapUrl.trim() === savedMap ? (
                    <iframe
                      src={savedMap}
                      title={t("map_preview")}
                      className="h-56 w-full rounded-md border"
                      loading="lazy"
                      referrerPolicy="no-referrer-when-downgrade"
                      sandbox="allow-scripts allow-same-origin allow-popups"
                    />
                  ) : null}
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>{t("social_links")}</CardTitle>
                  <CardDescription>{t("social_links_hint")}</CardDescription>
                </CardHeader>
                <CardContent className="grid gap-4 sm:grid-cols-2">
                  {SOCIAL_NETWORKS.map((network) => (
                    <TextField
                      key={network}
                      control={form.control}
                      name={`social_links.${network}`}
                      label={t(`social.${network}`)}
                      placeholder="https://"
                      dir="ltr"
                    />
                  ))}
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>{t("footer")}</CardTitle>
                </CardHeader>
                <CardContent>
                  <TextareaField
                    control={form.control}
                    name="footer_text"
                    label={t("footer_text")}
                    description={t("footer_text_hint")}
                  />
                </CardContent>
              </Card>
            </TabsContent>
          </Tabs>
        </fieldset>
        {canEdit ? (
          <div className="flex justify-end">
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? (
                <Loader2 className="animate-spin" aria-hidden />
              ) : (
                <Save aria-hidden />
              )}
              {t("save_settings")}
            </Button>
          </div>
        ) : null}
      </form>
    </Form>
  );
}

export function CmsSettingsPage() {
  const t = useTranslations("cms");
  const query = useCmsSettings();
  const settings = query.data;

  return (
    <RequirePermission perm="front_cms_setting:view">
      <PageHeader
        title={t("settings_title")}
        description={t("settings_description")}
        actions={
          settings?.site_live ? (
            <Button asChild variant="outline">
              <a href="/" target="_blank" rel="noopener noreferrer">
                <ExternalLink aria-hidden />
                {t("open_website")}
              </a>
            </Button>
          ) : null
        }
      />
      {settings && !settings.module_enabled ? (
        <Alert className="mb-4">
          <AlertTitle>{t("module_disabled_title")}</AlertTitle>
          <AlertDescription>{t("module_disabled_description")}</AlertDescription>
        </Alert>
      ) : null}
      <Tabs defaultValue="settings">
        <TabsList>
          <TabsTrigger value="settings">{t("settings_tab")}</TabsTrigger>
          <TabsTrigger value="messages">{t("contact_messages")}</TabsTrigger>
        </TabsList>
        <TabsContent value="settings" className="pt-2">
          {query.isPending ? (
            <Skeleton className="h-96 w-full" />
          ) : query.error ? (
            <ErrorState error={query.error} onRetry={() => void query.refetch()} />
          ) : settings ? (
            <SettingsForm settings={settings} />
          ) : null}
        </TabsContent>
        <TabsContent value="messages" className="pt-2">
          <ContactMessages />
        </TabsContent>
      </Tabs>
    </RequirePermission>
  );
}
