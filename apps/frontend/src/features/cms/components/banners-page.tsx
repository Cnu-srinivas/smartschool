"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { ArrowDown, ArrowUp, GalleryHorizontal, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { DateText } from "@/components/date-text";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  DateField,
  EntityFormSheet,
  SwitchField,
  TextField,
  TextareaField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Can, usePermission } from "@/lib/permissions";

import { cmsApi, cmsKeys, useCmsBanners, useCmsMutation, type BannerInput } from "../api";
import { bannerFormSchema, nullIfBlank, type BannerFormValues, type CmsBanner } from "../schemas";
import { moveId } from "../utils";
import { MediaPickerField } from "./media-picker";
import { BannerStateBadge, useCmsMessages } from "./shared";

const EMPTY: BannerFormValues = {
  media_id: null,
  title: "",
  caption: "",
  link_url: "",
  link_label: "",
  is_active: true,
  starts_on: null,
  ends_on: null,
};

function toForm(banner: CmsBanner): BannerFormValues {
  return {
    media_id: banner.media_id,
    title: banner.title ?? "",
    caption: banner.caption ?? "",
    link_url: banner.link_url ?? "",
    link_label: banner.link_label ?? "",
    is_active: banner.is_active,
    starts_on: banner.starts_on,
    ends_on: banner.ends_on,
  };
}

function toInput(values: BannerFormValues): BannerInput {
  return {
    media_id: values.media_id ?? 0,
    title: nullIfBlank(values.title),
    caption: nullIfBlank(values.caption),
    link_url: nullIfBlank(values.link_url),
    link_label: nullIfBlank(values.link_label),
    is_active: values.is_active,
    starts_on: values.starts_on || null,
    ends_on: values.ends_on || null,
  };
}

function BannerFormSheet({
  open,
  onOpenChange,
  banner,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  banner: CmsBanner | null;
}) {
  const t = useTranslations("cms");
  const msg = useCmsMessages();
  const schema = useMemo(() => bannerFormSchema(msg), [msg]);
  const form = useForm<BannerFormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });
  const save = useCmsMutation(
    (body: BannerInput) =>
      banner ? cmsApi.updateBanner(banner.id, body) : cmsApi.createBanner(body),
    [cmsKeys.banners()],
  );

  useEffect(() => {
    if (open) form.reset(banner ? toForm(banner) : EMPTY);
  }, [open, banner, form]);

  return (
    <EntityFormSheet
      open={open}
      onOpenChange={onOpenChange}
      title={banner ? t("edit_banner") : t("new_banner")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(toInput(values), {
          onSuccess: () => {
            toast.success(banner ? t("saved") : t("banner_created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, [
              "media_id",
              "title",
              "caption",
              "link_url",
              "link_label",
              "starts_on",
              "ends_on",
            ]),
        })
      }
    >
      <MediaPickerField
        form={form}
        name="media_id"
        label={t("image")}
        description={t("banner_image_hint")}
        required
        initial={banner?.media ?? null}
      />
      <TextField control={form.control} name="title" label={t("heading")} />
      <TextareaField control={form.control} name="caption" label={t("caption")} />
      <div className="grid gap-4 sm:grid-cols-2">
        <TextField
          control={form.control}
          name="link_url"
          label={t("link")}
          description={t("banner_link_hint")}
          dir="ltr"
        />
        <TextField control={form.control} name="link_label" label={t("link_label")} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <DateField control={form.control} name="starts_on" label={t("shows_from")} />
        <DateField control={form.control} name="ends_on" label={t("shows_until")} />
      </div>
      <SwitchField control={form.control} name="is_active" label={t("active")} />
    </EntityFormSheet>
  );
}

export function BannersPage() {
  const t = useTranslations("cms");
  const query = useCmsBanners({ page: 1, size: 200 });
  // The catalog has no cms_banner:edit: changing banners needs cms_banner:add.
  const canChange = usePermission("cms_banner", "add");
  const canDelete = usePermission("cms_banner", "delete");
  const [editing, setEditing] = useState<CmsBanner | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [deleting, setDeleting] = useState<CmsBanner | null>(null);
  const remove = useCmsMutation((id: number) => cmsApi.deleteBanner(id), [cmsKeys.banners()]);
  const order = useCmsMutation((ids: number[]) => cmsApi.orderBanners(ids), [cmsKeys.banners()]);
  const banners = query.data?.items ?? [];

  const move = (banner: CmsBanner, delta: -1 | 1) => {
    const next = moveId(
      banners.map((b) => b.id),
      banner.id,
      delta,
    );
    if (next) order.mutate(next, { onSuccess: () => toast.success(t("order_saved")) });
  };

  return (
    <RequirePermission perm="cms_banner:view">
      <PageHeader
        title={t("banners")}
        description={t("banners_description")}
        actions={
          <Can perm="cms_banner:add">
            <Button
              onClick={() => {
                setEditing(null);
                setFormOpen(true);
              }}
            >
              <Plus aria-hidden />
              {t("new_banner")}
            </Button>
          </Can>
        }
      />
      {query.isPending ? (
        <div className="grid gap-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-24 w-full" />
          ))}
        </div>
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : banners.length === 0 ? (
        <EmptyState
          icon={GalleryHorizontal}
          title={t("no_banners")}
          description={t("no_banners_hint")}
        />
      ) : (
        <ol className="grid gap-3" aria-label={t("banners")}>
          {banners.map((banner, index) => {
            const name = banner.title ?? t("banner_n", { n: index + 1 });
            return (
              <li
                key={banner.id}
                className="flex flex-col gap-3 rounded-lg border p-3 sm:flex-row sm:items-center"
              >
                <div className="aspect-[16/7] w-full shrink-0 overflow-hidden rounded bg-muted sm:w-48">
                  {/* eslint-disable-next-line @next/next/no-img-element -- API-served public file */}
                  <img
                    src={banner.media.url}
                    alt={banner.media.title ?? ""}
                    className="size-full object-cover"
                    loading="lazy"
                  />
                </div>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{name}</span>
                    <BannerStateBadge state={banner.state} />
                  </div>
                  {banner.caption ? (
                    <p className="line-clamp-2 text-sm text-muted-foreground">{banner.caption}</p>
                  ) : null}
                  <p className="text-xs text-muted-foreground">
                    {banner.starts_on || banner.ends_on ? (
                      <>
                        {banner.starts_on ? <DateText value={banner.starts_on} /> : "…"}
                        {" – "}
                        {banner.ends_on ? <DateText value={banner.ends_on} /> : "…"}
                      </>
                    ) : (
                      t("always_shown")
                    )}
                    {banner.link_url ? (
                      <span dir="ltr" className="ms-2 inline-block max-w-64 truncate align-bottom">
                        → {banner.link_url}
                      </span>
                    ) : null}
                  </p>
                </div>
                <div className="flex shrink-0 gap-1">
                  {canChange ? (
                    <>
                      <Button
                        variant="ghost"
                        size="icon"
                        disabled={index === 0 || order.isPending}
                        onClick={() => move(banner, -1)}
                        aria-label={t("move_up", { name })}
                      >
                        <ArrowUp aria-hidden />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        disabled={index === banners.length - 1 || order.isPending}
                        onClick={() => move(banner, 1)}
                        aria-label={t("move_down", { name })}
                      >
                        <ArrowDown aria-hidden />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        onClick={() => {
                          setEditing(banner);
                          setFormOpen(true);
                        }}
                        aria-label={t("edit_named", { name })}
                      >
                        <Pencil aria-hidden />
                      </Button>
                    </>
                  ) : null}
                  {canDelete ? (
                    <Button
                      variant="ghost"
                      size="icon"
                      className="text-destructive"
                      onClick={() => setDeleting(banner)}
                      aria-label={t("delete_named", { name })}
                    >
                      <Trash2 aria-hidden />
                    </Button>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ol>
      )}
      <BannerFormSheet open={formOpen} onOpenChange={setFormOpen} banner={editing} />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_banner_title")}
        description={t("delete_banner_description")}
        confirmLabel={t("delete")}
        destructive
        pending={remove.isPending}
        onConfirm={() =>
          deleting &&
          remove.mutate(deleting.id, {
            onSuccess: () => {
              toast.success(t("deleted"));
              setDeleting(null);
            },
          })
        }
      />
    </RequirePermission>
  );
}
