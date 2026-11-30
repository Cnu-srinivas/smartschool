import { Globe, Mail, MapPin, MessageCircle, Phone } from "lucide-react";
import Link from "next/link";
import { getTranslations } from "next-intl/server";

import { SOCIAL_NETWORKS, type PublicCmsMenuItem, type PublicCmsSite } from "../schemas";

function FooterLink({ item }: { item: PublicCmsMenuItem }) {
  const newTab = item.open_in_new_tab ? { target: "_blank", rel: "noopener noreferrer" } : {};
  const className = "text-sm opacity-80 hover:underline hover:opacity-100";
  return item.external ? (
    <a href={item.href} className={className} {...newTab}>
      {item.label}
    </a>
  ) : (
    <Link href={item.href} className={className} {...newTab}>
      {item.label}
    </Link>
  );
}

export async function SiteFooter({ site }: { site: PublicCmsSite }) {
  const t = await getTranslations("cmsSite");
  const year = new Date().getFullYear();
  const socials = SOCIAL_NETWORKS.filter((network) => site.social_links[network]);
  const links = site.menus.footer.flatMap((item) => [item, ...item.children]);

  return (
    <footer className="mt-16 border-t bg-muted/50">
      <div className="mx-auto grid max-w-6xl gap-8 px-4 py-10 sm:grid-cols-2 lg:grid-cols-3">
        <section aria-labelledby="footer-contact" className="space-y-3">
          <h2 id="footer-contact" className="font-semibold">
            {site.school_name}
          </h2>
          <ul className="space-y-2 text-sm">
            {site.contact_address ? (
              <li className="flex gap-2">
                <MapPin className="mt-0.5 size-4 shrink-0" aria-hidden />
                <span className="whitespace-pre-line">{site.contact_address}</span>
              </li>
            ) : null}
            {site.contact_phone ? (
              <li className="flex gap-2">
                <Phone className="mt-0.5 size-4 shrink-0" aria-hidden />
                <a href={`tel:${site.contact_phone.replace(/[^\d+]/g, "")}`} dir="ltr">
                  {site.contact_phone}
                </a>
              </li>
            ) : null}
            {site.contact_email ? (
              <li className="flex gap-2">
                <Mail className="mt-0.5 size-4 shrink-0" aria-hidden />
                <a href={`mailto:${site.contact_email}`} dir="ltr" className="break-all">
                  {site.contact_email}
                </a>
              </li>
            ) : null}
          </ul>
        </section>
        {links.length > 0 ? (
          <nav aria-labelledby="footer-links" className="space-y-3">
            <h2 id="footer-links" className="font-semibold">
              {t("quick_links")}
            </h2>
            <ul className="grid grid-cols-2 gap-2">
              {links.map((item) => (
                <li key={`${item.label}-${item.href}`}>
                  <FooterLink item={item} />
                </li>
              ))}
            </ul>
          </nav>
        ) : null}
        {socials.length > 0 ? (
          <section aria-labelledby="footer-social" className="space-y-3">
            <h2 id="footer-social" className="font-semibold">
              {t("follow_us")}
            </h2>
            <ul className="flex flex-wrap gap-2">
              {socials.map((network) => (
                <li key={network}>
                  <a
                    href={site.social_links[network]}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 rounded-full border bg-background px-3 py-1 text-sm hover:bg-muted"
                  >
                    {network === "whatsapp" ? (
                      <MessageCircle className="size-4" aria-hidden />
                    ) : (
                      <Globe className="size-4" aria-hidden />
                    )}
                    {t(`social.${network}`)}
                  </a>
                </li>
              ))}
            </ul>
          </section>
        ) : null}
      </div>
      <div className="border-t">
        <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-4 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
          <p className="whitespace-pre-line">
            {site.footer_text ?? t("copyright", { year, name: site.school_name })}
          </p>
          <p className="flex gap-3">
            <Link href="/contact" className="hover:underline">
              {t("contact")}
            </Link>
            <Link href="/login" className="hover:underline">
              {t("login")}
            </Link>
          </p>
        </div>
      </div>
    </footer>
  );
}
