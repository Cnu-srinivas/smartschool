"use client";

import { ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

import type { PublicCmsBanner } from "../schemas";

const INTERVAL_MS = 6000;

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

/** Accessible home-page slider: pausable, keyboard operable, no autoplay with reduced motion. */
export function BannerCarousel({ banners }: { banners: PublicCmsBanner[] }) {
  const t = useTranslations("cmsSite");
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [hovered, setHovered] = useState(false);
  const count = banners.length;

  useEffect(() => {
    setPlaying(count > 1 && !prefersReducedMotion());
  }, [count]);

  const go = useCallback((next: number) => setIndex(((next % count) + count) % count), [count]);

  useEffect(() => {
    if (!playing || hovered || count < 2) return;
    const id = window.setInterval(() => setIndex((i) => (i + 1) % count), INTERVAL_MS);
    return () => window.clearInterval(id);
  }, [playing, hovered, count]);

  if (count === 0) return null;

  return (
    <section
      aria-roledescription="carousel"
      aria-label={t("highlights")}
      className="relative overflow-hidden bg-muted"
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      onFocusCapture={() => setHovered(true)}
      onBlurCapture={() => setHovered(false)}
      onKeyDown={(e) => {
        if (e.key === "ArrowRight") go(index + (document.dir === "rtl" ? -1 : 1));
        if (e.key === "ArrowLeft") go(index + (document.dir === "rtl" ? 1 : -1));
      }}
    >
      <div className="relative aspect-[16/9] max-h-[70vh] w-full sm:aspect-[21/9]">
        {banners.map((banner, i) => {
          const active = i === index;
          const external = banner.link_url ? /^https?:/i.test(banner.link_url) : false;
          return (
            <div
              key={banner.id}
              role="group"
              aria-roledescription="slide"
              aria-label={t("slide_of", { n: i + 1, count })}
              aria-hidden={!active}
              className={cn(
                "absolute inset-0 transition-opacity duration-700 motion-reduce:transition-none",
                active ? "opacity-100" : "pointer-events-none opacity-0",
              )}
            >
              {/* eslint-disable-next-line @next/next/no-img-element -- API-served public file */}
              <img
                src={banner.image.url}
                alt={banner.image.title ?? banner.title ?? ""}
                className="size-full object-cover"
                loading={i === 0 ? "eager" : "lazy"}
                fetchPriority={i === 0 ? "high" : undefined}
              />
              {banner.title || banner.caption || banner.link_url ? (
                <div className="absolute inset-0 flex items-end bg-gradient-to-t from-black/70 via-black/20 to-transparent">
                  <div className="mx-auto w-full max-w-6xl px-4 pb-12 text-white sm:pb-16">
                    {banner.title ? (
                      <h2 className="max-w-3xl text-2xl font-bold drop-shadow sm:text-4xl">
                        {banner.title}
                      </h2>
                    ) : null}
                    {banner.caption ? (
                      <p className="mt-2 max-w-2xl text-sm drop-shadow sm:text-lg">
                        {banner.caption}
                      </p>
                    ) : null}
                    {banner.link_url ? (
                      <Button
                        asChild
                        className="mt-4 bg-[var(--site-accent)] text-[var(--site-accent-fg)] hover:bg-[var(--site-accent)]/90"
                        tabIndex={active ? 0 : -1}
                      >
                        {external ? (
                          <a
                            href={banner.link_url}
                            rel="noopener noreferrer"
                            tabIndex={active ? 0 : -1}
                          >
                            {banner.link_label ?? t("learn_more")}
                          </a>
                        ) : (
                          <Link href={banner.link_url} tabIndex={active ? 0 : -1}>
                            {banner.link_label ?? t("learn_more")}
                          </Link>
                        )}
                      </Button>
                    ) : null}
                  </div>
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
      {count > 1 ? (
        <>
          <Button
            variant="secondary"
            size="icon"
            className="absolute start-3 top-1/2 -translate-y-1/2 rounded-full opacity-80 hover:opacity-100"
            onClick={() => go(index - 1)}
            aria-label={t("previous_slide")}
          >
            <ChevronLeft className="rtl:rotate-180" aria-hidden />
          </Button>
          <Button
            variant="secondary"
            size="icon"
            className="absolute end-3 top-1/2 -translate-y-1/2 rounded-full opacity-80 hover:opacity-100"
            onClick={() => go(index + 1)}
            aria-label={t("next_slide")}
          >
            <ChevronRight className="rtl:rotate-180" aria-hidden />
          </Button>
          <div className="absolute inset-x-0 bottom-3 flex items-center justify-center gap-2">
            <Button
              variant="secondary"
              size="icon"
              className="size-7 rounded-full opacity-80"
              onClick={() => setPlaying((p) => !p)}
              aria-label={playing ? t("pause_slides") : t("play_slides")}
            >
              {playing ? (
                <Pause className="size-3.5" aria-hidden />
              ) : (
                <Play className="size-3.5" aria-hidden />
              )}
            </Button>
            {banners.map((banner, i) => (
              <button
                key={banner.id}
                type="button"
                onClick={() => go(i)}
                aria-label={t("go_to_slide", { n: i + 1 })}
                aria-current={i === index ? "true" : undefined}
                className={cn(
                  "size-2.5 rounded-full bg-white/60 outline-none focus-visible:ring-2 focus-visible:ring-white",
                  i === index && "w-6 bg-white",
                )}
              />
            ))}
          </div>
        </>
      ) : null}
      <p className="sr-only" aria-live={playing ? "off" : "polite"}>
        {t("slide_of", { n: index + 1, count })}
      </p>
    </section>
  );
}
