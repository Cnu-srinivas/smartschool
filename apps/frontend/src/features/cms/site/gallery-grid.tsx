"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";

import type { PublicCmsAlbum } from "../schemas";

/** Album photos with a keyboard-friendly lightbox. */
export function GalleryGrid({ album }: { album: PublicCmsAlbum }) {
  const t = useTranslations("cmsSite");
  const [open, setOpen] = useState<number | null>(null);
  const images = album.images;
  const current = open === null ? undefined : images[open];
  const alt = (i: number) =>
    images[i]?.caption ?? images[i]?.title ?? t("photo_n", { n: i + 1, title: album.title });
  const step = (delta: number) =>
    setOpen((i) => (i === null ? i : (i + delta + images.length) % images.length));

  return (
    <>
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
        {images.map((image, i) => (
          <li key={`${image.url}-${i}`}>
            <button
              type="button"
              onClick={() => setOpen(i)}
              className="group block w-full overflow-hidden rounded-lg border bg-muted outline-none focus-visible:ring-2 focus-visible:ring-[var(--site-primary)]"
              aria-label={t("open_photo", { name: alt(i) })}
            >
              {/* eslint-disable-next-line @next/next/no-img-element -- API-served public file */}
              <img
                src={image.url}
                alt=""
                loading="lazy"
                className="aspect-square w-full object-cover transition-transform duration-300 group-hover:scale-105"
              />
            </button>
            {image.caption ? (
              <p className="mt-1 line-clamp-2 text-xs text-muted-foreground">{image.caption}</p>
            ) : null}
          </li>
        ))}
      </ul>
      <Dialog open={current !== undefined} onOpenChange={(o) => !o && setOpen(null)}>
        <DialogContent
          className="max-w-5xl gap-2 p-2 sm:max-w-5xl"
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") step(document.dir === "rtl" ? -1 : 1);
            if (e.key === "ArrowLeft") step(document.dir === "rtl" ? 1 : -1);
          }}
        >
          <DialogTitle className="sr-only">{album.title}</DialogTitle>
          <DialogDescription className="sr-only">
            {open === null ? "" : t("photo_position", { n: open + 1, count: images.length })}
          </DialogDescription>
          {current && open !== null ? (
            <figure className="space-y-2">
              <div className="relative flex items-center justify-center bg-black">
                {/* eslint-disable-next-line @next/next/no-img-element -- API-served public file */}
                <img
                  src={current.url}
                  alt={alt(open)}
                  className="max-h-[75vh] w-auto object-contain"
                />
                {images.length > 1 ? (
                  <>
                    <Button
                      variant="secondary"
                      size="icon"
                      className="absolute start-2 top-1/2 -translate-y-1/2 rounded-full opacity-80"
                      onClick={() => step(-1)}
                      aria-label={t("previous_photo")}
                    >
                      <ChevronLeft className="rtl:rotate-180" aria-hidden />
                    </Button>
                    <Button
                      variant="secondary"
                      size="icon"
                      className="absolute end-2 top-1/2 -translate-y-1/2 rounded-full opacity-80"
                      onClick={() => step(1)}
                      aria-label={t("next_photo")}
                    >
                      <ChevronRight className="rtl:rotate-180" aria-hidden />
                    </Button>
                  </>
                ) : null}
              </div>
              <figcaption className="flex justify-between gap-4 px-2 pb-1 text-sm">
                <span>{current.caption ?? current.title ?? ""}</span>
                <span className="shrink-0 text-muted-foreground">
                  {t("photo_position", { n: open + 1, count: images.length })}
                </span>
              </figcaption>
            </figure>
          ) : null}
        </DialogContent>
      </Dialog>
    </>
  );
}
