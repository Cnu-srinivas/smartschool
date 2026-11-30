import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { Mail, MapPin, Phone } from "lucide-react";

import { fetchPage, fetchSite } from "@/features/cms/public-api";
import { ContactForm } from "@/features/cms/site/contact-form";
import { contentMetadata } from "@/features/cms/site/metadata";
import { Container, PageHero, RichContent } from "@/features/cms/site/content";

export const revalidate = 60;

export async function generateMetadata(): Promise<Metadata> {
  const [t, page] = await Promise.all([getTranslations("cmsSite"), fetchPage("contact")]);
  return contentMetadata({
    title: page?.seo_title ?? page?.title ?? t("contact"),
    description: page?.seo_description,
    path: "/contact",
  });
}

export default async function ContactPage() {
  const [t, site, page] = await Promise.all([
    getTranslations("cmsSite"),
    fetchSite(),
    fetchPage("contact"),
  ]);
  const title = page?.title ?? t("contact");
  return (
    <>
      <PageHero title={title} />
      <Container className="grid gap-10 py-10 lg:grid-cols-5">
        <div className="space-y-6 lg:col-span-2">
          {page ? <RichContent html={page.body_html} /> : null}
          <ul className="space-y-3 text-sm">
            {site?.contact_address ? (
              <li className="flex gap-3">
                <MapPin className="mt-0.5 size-5 shrink-0 text-[var(--site-primary)]" aria-hidden />
                <span className="whitespace-pre-line">{site.contact_address}</span>
              </li>
            ) : null}
            {site?.contact_phone ? (
              <li className="flex gap-3">
                <Phone className="mt-0.5 size-5 shrink-0 text-[var(--site-primary)]" aria-hidden />
                <a href={`tel:${site.contact_phone.replace(/[^\d+]/g, "")}`} dir="ltr">
                  {site.contact_phone}
                </a>
              </li>
            ) : null}
            {site?.contact_email ? (
              <li className="flex gap-3">
                <Mail className="mt-0.5 size-5 shrink-0 text-[var(--site-primary)]" aria-hidden />
                <a href={`mailto:${site.contact_email}`} dir="ltr" className="break-all">
                  {site.contact_email}
                </a>
              </li>
            ) : null}
          </ul>
          {site?.map_embed_url ? (
            <iframe
              src={site.map_embed_url}
              title={t("map_title", { name: site.school_name })}
              className="aspect-[4/3] w-full rounded-xl border"
              loading="lazy"
              referrerPolicy="no-referrer-when-downgrade"
              sandbox="allow-scripts allow-same-origin allow-popups"
            />
          ) : null}
        </div>
        <section aria-labelledby="contact-form-title" className="lg:col-span-3">
          <div className="rounded-xl border bg-card p-6 shadow-sm">
            <h2 id="contact-form-title" className="mb-4 text-xl font-semibold">
              {t("send_us_a_message")}
            </h2>
            <ContactForm />
          </div>
        </section>
      </Container>
    </>
  );
}
