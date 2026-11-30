"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  ExternalLink,
  IndentDecrease,
  IndentIncrease,
  ListTree,
  Pencil,
  Plus,
  Trash2,
} from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useMemo, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";

import { ConfirmDialog } from "@/components/confirm-dialog";
import { EmptyState } from "@/components/empty-state";
import { ErrorState } from "@/components/error-state";
import {
  EntityFormDialog,
  SelectField,
  SwitchField,
  TextField,
  applyServerErrors,
} from "@/components/form";
import { PageHeader } from "@/components/page-header";
import { RequirePermission } from "@/components/require-permission";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Can, usePermission } from "@/lib/permissions";
import { cn } from "@/lib/utils";

import { cmsApi, useCmsLinkOptions, useCmsMenu, useSaveMenu, type MenuItemInput } from "../api";
import {
  LINK_TYPES,
  MENU_LOCATIONS,
  menuItemFormSchema,
  type CmsMenu,
  type CmsMenuItem,
  type CmsMenuLocation,
  type MenuItemFormValues,
} from "../schemas";
import { flattenMenu, moveMenuItem, type MenuMove } from "../utils";
import { useCmsMessages } from "./shared";

const EMPTY: MenuItemFormValues = {
  label: "",
  link_type: "page",
  page_id: null,
  url: "",
  open_in_new_tab: false,
  is_active: true,
  parent_id: null,
};

function toForm(item: CmsMenuItem): MenuItemFormValues {
  return {
    label: item.label,
    link_type: item.link_type,
    page_id: item.page_id,
    url: item.url ?? "",
    open_in_new_tab: item.open_in_new_tab,
    is_active: item.is_active,
    parent_id: item.parent_id,
  };
}

function toInput(values: MenuItemFormValues): MenuItemInput {
  return {
    label: values.label.trim(),
    link_type: values.link_type,
    page_id: values.link_type === "page" ? values.page_id : null,
    url: values.link_type === "url" ? values.url.trim() : null,
    open_in_new_tab: values.open_in_new_tab,
    is_active: values.is_active,
  };
}

function MenuItemDialog({
  location,
  menu,
  item,
  open,
  onOpenChange,
}: {
  location: CmsMenuLocation;
  menu: CmsMenu | undefined;
  item: CmsMenuItem | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const t = useTranslations("cms");
  const msg = useCmsMessages();
  const schema = useMemo(() => menuItemFormSchema(msg), [msg]);
  const form = useForm<MenuItemFormValues>({ resolver: zodResolver(schema), defaultValues: EMPTY });
  const options = useCmsLinkOptions(open);
  const setMenu = useSaveMenu(location);
  const save = useMutation({
    mutationFn: (values: MenuItemFormValues) =>
      item
        ? cmsApi.updateMenuItem(item.id, toInput(values))
        : cmsApi.createMenuItem(location, {
            ...toInput(values),
            parent_id: values.parent_id || null,
          }),
    onSuccess: setMenu,
  });
  const linkType = form.watch("link_type");

  useEffect(() => {
    if (open) form.reset(item ? toForm(item) : EMPTY);
  }, [open, item, form]);

  const parents = (menu?.items ?? []).filter((i) => i.id !== item?.id);

  return (
    <EntityFormDialog
      open={open}
      onOpenChange={onOpenChange}
      title={item ? t("edit_menu_item") : t("new_menu_item")}
      form={form}
      pending={save.isPending}
      onSubmit={(values) =>
        save.mutate(values, {
          onSuccess: () => {
            toast.success(item ? t("saved") : t("menu_item_created"));
            onOpenChange(false);
          },
          onError: (error) =>
            applyServerErrors(error, form.setError, ["label", "page_id", "url", "parent_id"]),
        })
      }
    >
      <TextField control={form.control} name="label" label={t("label")} required />
      <SelectField
        control={form.control}
        name="link_type"
        label={t("link_to")}
        options={LINK_TYPES.map((type) => ({ value: type, label: t(`link_type.${type}`) }))}
      />
      {linkType === "page" ? (
        <SelectField
          control={form.control}
          name="page_id"
          label={t("page")}
          numeric
          required
          placeholder={options.isPending ? t("loading") : t("choose_page")}
          options={(options.data?.pages ?? []).map((p) => ({
            value: String(p.id),
            label: p.state === "published" ? p.title : `${p.title} (${t(`state.${p.state}`)})`,
          }))}
        />
      ) : null}
      {linkType === "url" ? (
        <TextField
          control={form.control}
          name="url"
          label={t("url")}
          description={t("url_hint")}
          placeholder="https://"
          dir="ltr"
          required
        />
      ) : null}
      {!item ? (
        <SelectField
          control={form.control}
          name="parent_id"
          label={t("parent_item")}
          numeric
          placeholder={t("top_level")}
          options={[
            { value: "0", label: t("top_level") },
            ...parents.map((p) => ({ value: String(p.id), label: p.label })),
          ]}
        />
      ) : null}
      <SwitchField control={form.control} name="open_in_new_tab" label={t("open_in_new_tab")} />
      <SwitchField control={form.control} name="is_active" label={t("shown_on_site")} />
    </EntityFormDialog>
  );
}

function linkDescription(t: ReturnType<typeof useTranslations<"cms">>, item: CmsMenuItem) {
  if (item.link_type === "page") return item.page_title ?? t("missing_page");
  if (item.link_type === "url") return item.url ?? "";
  return t(`link_type.${item.link_type}`);
}

function MenuRow({
  item,
  depth,
  first,
  last,
  canIndent,
  canEdit,
  canDelete,
  busy,
  onMove,
  onEdit,
  onDelete,
}: {
  item: CmsMenuItem;
  depth: 0 | 1;
  first: boolean;
  last: boolean;
  canIndent: boolean;
  canEdit: boolean;
  canDelete: boolean;
  busy: boolean;
  onMove: (move: MenuMove) => void;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const t = useTranslations("cms");
  const name = item.label;
  return (
    <div
      className={cn(
        "flex flex-col gap-2 rounded-md border bg-card p-2 sm:flex-row sm:items-center",
        depth === 1 && "ms-8",
      )}
    >
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">{item.label}</span>
          {!item.is_active ? <StatusBadge status="inactive" label={t("hidden")} /> : null}
          {item.is_active && item.href === null ? (
            <span className="inline-flex items-center gap-1 text-xs text-amber-700 dark:text-amber-400">
              <AlertTriangle className="size-3.5" aria-hidden />
              {t("target_unpublished")}
            </span>
          ) : null}
          {item.open_in_new_tab ? (
            <ExternalLink
              className="size-3.5 text-muted-foreground"
              aria-label={t("open_in_new_tab")}
            />
          ) : null}
        </div>
        <p className="truncate text-xs text-muted-foreground" dir="auto">
          {linkDescription(t, item)}
        </p>
      </div>
      {canEdit || canDelete ? (
        <div className="flex shrink-0 flex-wrap gap-1">
          {canEdit ? (
            <>
              <Button
                variant="ghost"
                size="icon"
                className="size-8"
                disabled={busy || first}
                onClick={() => onMove("up")}
                aria-label={t("move_up", { name })}
              >
                <ArrowUp aria-hidden />
              </Button>
              <Button
                variant="ghost"
                size="icon"
                className="size-8"
                disabled={busy || last}
                onClick={() => onMove("down")}
                aria-label={t("move_down", { name })}
              >
                <ArrowDown aria-hidden />
              </Button>
              {depth === 0 ? (
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-8"
                  disabled={busy || !canIndent}
                  onClick={() => onMove("indent")}
                  aria-label={t("indent", { name })}
                >
                  <IndentIncrease className="rtl:-scale-x-100" aria-hidden />
                </Button>
              ) : (
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-8"
                  disabled={busy}
                  onClick={() => onMove("outdent")}
                  aria-label={t("outdent", { name })}
                >
                  <IndentDecrease className="rtl:-scale-x-100" aria-hidden />
                </Button>
              )}
              <Button
                variant="ghost"
                size="icon"
                className="size-8"
                onClick={onEdit}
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
              className="size-8 text-destructive"
              onClick={onDelete}
              aria-label={t("delete_named", { name })}
            >
              <Trash2 aria-hidden />
            </Button>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function MenuEditor({ location }: { location: CmsMenuLocation }) {
  const t = useTranslations("cms");
  const query = useCmsMenu(location);
  const canEdit = usePermission("cms_menu", "edit");
  const canDelete = usePermission("cms_menu", "delete");
  const setMenu = useSaveMenu(location);
  const [editing, setEditing] = useState<CmsMenuItem | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [deleting, setDeleting] = useState<CmsMenuItem | null>(null);
  const order = useMutation({
    mutationFn: (items: CmsMenuItem[]) => cmsApi.orderMenu(location, flattenMenu(items)),
    onSuccess: setMenu,
  });
  const remove = useMutation({
    mutationFn: (id: number) => cmsApi.deleteMenuItem(id),
    onSuccess: setMenu,
  });
  const menu = query.data;
  const items = menu?.items ?? [];

  const move = (id: number, direction: MenuMove) => {
    const next = moveMenuItem(items, id, direction);
    if (next) order.mutate(next, { onSuccess: () => toast.success(t("order_saved")) });
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">{t(`menu_hint.${location}`)}</p>
        <Can perm="cms_menu:add">
          <Button
            onClick={() => {
              setEditing(null);
              setDialogOpen(true);
            }}
          >
            <Plus aria-hidden />
            {t("new_menu_item")}
          </Button>
        </Can>
      </div>
      {query.isPending ? (
        <Skeleton className="h-40 w-full" />
      ) : query.error ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : items.length === 0 ? (
        <EmptyState
          icon={ListTree}
          title={t("no_menu_items")}
          description={t("no_menu_items_hint")}
        />
      ) : (
        <ol className="space-y-2" aria-label={t(`menu_location.${location}`)}>
          {items.map((item, index) => (
            <li key={item.id} className="space-y-2">
              <MenuRow
                item={item}
                depth={0}
                first={index === 0}
                last={index === items.length - 1}
                canIndent={index > 0 && item.children.length === 0}
                canEdit={canEdit}
                canDelete={canDelete}
                busy={order.isPending}
                onMove={(m) => move(item.id, m)}
                onEdit={() => {
                  setEditing(item);
                  setDialogOpen(true);
                }}
                onDelete={() => setDeleting(item)}
              />
              {item.children.length > 0 ? (
                <ol className="space-y-2" aria-label={t("submenu_of", { name: item.label })}>
                  {item.children.map((child, childIndex) => (
                    <li key={child.id}>
                      <MenuRow
                        item={child}
                        depth={1}
                        first={childIndex === 0}
                        last={childIndex === item.children.length - 1}
                        canIndent={false}
                        canEdit={canEdit}
                        canDelete={canDelete}
                        busy={order.isPending}
                        onMove={(m) => move(child.id, m)}
                        onEdit={() => {
                          setEditing(child);
                          setDialogOpen(true);
                        }}
                        onDelete={() => setDeleting(child)}
                      />
                    </li>
                  ))}
                </ol>
              ) : null}
            </li>
          ))}
        </ol>
      )}
      <MenuItemDialog
        location={location}
        menu={menu}
        item={editing}
        open={dialogOpen}
        onOpenChange={setDialogOpen}
      />
      <ConfirmDialog
        open={deleting !== null}
        onOpenChange={(open) => !open && setDeleting(null)}
        title={t("delete_title", { title: deleting?.label ?? "" })}
        description={
          deleting && deleting.children.length > 0
            ? t("delete_menu_item_children")
            : t("delete_menu_item_description")
        }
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
            onError: () => setDeleting(null),
          })
        }
      />
    </div>
  );
}

export function MenusPage() {
  const t = useTranslations("cms");
  return (
    <RequirePermission perm="cms_menu:view">
      <PageHeader title={t("menus")} description={t("menus_description")} />
      <Tabs defaultValue="header">
        <TabsList>
          {MENU_LOCATIONS.map((location) => (
            <TabsTrigger key={location} value={location}>
              {t(`menu_location.${location}`)}
            </TabsTrigger>
          ))}
        </TabsList>
        {MENU_LOCATIONS.map((location) => (
          <TabsContent key={location} value={location} className="pt-2">
            <MenuEditor location={location} />
          </TabsContent>
        ))}
      </Tabs>
    </RequirePermission>
  );
}
