"use client";

import { ChevronRight, Search } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Sidebar,
  SidebarContent,
  SidebarGroup,
  SidebarHeader,
  SidebarInput,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarMenuSub,
  SidebarMenuSubButton,
  SidebarMenuSubItem,
  SidebarRail,
  useSidebar,
} from "@/components/ui/sidebar";
import { DASHBOARD_ITEM, type NavGroup, type NavItem } from "@/config/navigation";
import { useFeatureFlags, useModuleEnabled } from "@/features/settings/api";
import { findActiveNav, filterNavigation } from "@/lib/navigation";
import { useCan } from "@/lib/permissions";
import { SchoolBrand } from "./school-brand";

function SoonBadge() {
  const t = useTranslations("nav");
  return (
    <Badge
      variant="outline"
      className="ms-auto h-4 px-1 text-[10px] font-normal text-muted-foreground"
    >
      {t("coming_soon_short")}
    </Badge>
  );
}

function NavLinkLabel({ item }: { item: NavItem }) {
  const t = useTranslations("nav.items");
  return (
    <>
      <span className="truncate">{t(item.key)}</span>
      {item.status === "planned" ? <SoonBadge /> : null}
    </>
  );
}

function CollapsedGroup({ group, activeKey }: { group: NavGroup; activeKey: string | undefined }) {
  const t = useTranslations("nav");
  const Icon = group.icon;
  const isActive = group.items.some((item) => item.key === activeKey);
  return (
    <SidebarMenuItem>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <SidebarMenuButton tooltip={t(`groups.${group.key}`)} isActive={isActive}>
            <Icon aria-hidden />
            <span>{t(`groups.${group.key}`)}</span>
          </SidebarMenuButton>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          side="right"
          align="start"
          className="max-h-[70vh] min-w-56 overflow-y-auto"
        >
          <DropdownMenuLabel>{t(`groups.${group.key}`)}</DropdownMenuLabel>
          {group.items.map((item) => (
            <DropdownMenuItem key={item.key} asChild>
              <Link href={item.href} aria-current={item.key === activeKey ? "page" : undefined}>
                <NavLinkLabel item={item} />
              </Link>
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    </SidebarMenuItem>
  );
}

function ExpandedGroup({
  group,
  activeKey,
  forceOpen,
  onNavigate,
}: {
  group: NavGroup;
  activeKey: string | undefined;
  forceOpen: boolean;
  onNavigate: () => void;
}) {
  const t = useTranslations("nav");
  const Icon = group.icon;
  const containsActive = group.items.some((item) => item.key === activeKey);
  const [open, setOpen] = useState(containsActive);

  return (
    <Collapsible
      asChild
      open={forceOpen || open}
      onOpenChange={setOpen}
      className="group/collapsible"
    >
      <SidebarMenuItem>
        <CollapsibleTrigger asChild>
          <SidebarMenuButton isActive={containsActive && !(forceOpen || open)}>
            <Icon aria-hidden />
            <span className="truncate">{t(`groups.${group.key}`)}</span>
            <ChevronRight
              className="ms-auto transition-transform duration-200 group-data-[state=open]/collapsible:rotate-90 rtl:rotate-180 rtl:group-data-[state=open]/collapsible:rotate-90"
              aria-hidden
            />
          </SidebarMenuButton>
        </CollapsibleTrigger>
        <CollapsibleContent>
          <SidebarMenuSub>
            {group.items.map((item) => (
              <SidebarMenuSubItem key={item.key}>
                <SidebarMenuSubButton asChild isActive={item.key === activeKey}>
                  <Link
                    href={item.href}
                    onClick={onNavigate}
                    aria-current={item.key === activeKey ? "page" : undefined}
                  >
                    <NavLinkLabel item={item} />
                  </Link>
                </SidebarMenuSubButton>
              </SidebarMenuSubItem>
            ))}
          </SidebarMenuSub>
        </CollapsibleContent>
      </SidebarMenuItem>
    </Collapsible>
  );
}

export function AppSidebar({ side }: { side: "left" | "right" }) {
  const t = useTranslations("nav");
  const tItems = useTranslations("nav.items");
  const pathname = usePathname();
  const can = useCan();
  const isModuleEnabled = useModuleEnabled();
  const { attendanceMode } = useFeatureFlags();
  const { state, isMobile, setOpenMobile } = useSidebar();
  const [filter, setFilter] = useState("");

  const groups = useMemo(
    () =>
      filterNavigation({
        can,
        isModuleEnabled,
        attendanceMode,
      }),
    [can, isModuleEnabled, attendanceMode],
  );

  const needle = filter.trim().toLowerCase();
  const visibleGroups = useMemo(() => {
    if (!needle) return groups;
    return groups
      .map((group) => ({
        ...group,
        items: group.items.filter(
          (item) =>
            tItems(item.key).toLowerCase().includes(needle) ||
            t(`groups.${group.key}`).toLowerCase().includes(needle),
        ),
      }))
      .filter((group) => group.items.length > 0);
  }, [groups, needle, t, tItems]);

  const activeKey = findActiveNav(pathname, groups).item?.key;
  const collapsed = state === "collapsed" && !isMobile;
  const closeMobile = () => {
    if (isMobile) setOpenMobile(false);
  };
  const DashboardIcon = DASHBOARD_ITEM.icon;

  return (
    <Sidebar collapsible="icon" side={side}>
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" asChild>
              <Link href="/admin" onClick={closeMobile}>
                <SchoolBrand />
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
        {!collapsed ? (
          <div className="relative">
            <Search
              className="pointer-events-none absolute start-2 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden
            />
            <SidebarInput
              type="search"
              value={filter}
              onChange={(event) => setFilter(event.target.value)}
              placeholder={t("filter_menu")}
              aria-label={t("filter_menu")}
              className="ps-8"
            />
          </div>
        ) : null}
      </SidebarHeader>
      <SidebarContent>
        <nav aria-label={t("main_navigation")}>
          <SidebarGroup>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton
                  asChild
                  isActive={pathname === DASHBOARD_ITEM.href}
                  tooltip={tItems("dashboard")}
                >
                  <Link href={DASHBOARD_ITEM.href} onClick={closeMobile}>
                    <DashboardIcon aria-hidden />
                    <span>{tItems("dashboard")}</span>
                  </Link>
                </SidebarMenuButton>
              </SidebarMenuItem>
              {visibleGroups.map((group) =>
                collapsed ? (
                  <CollapsedGroup key={group.key} group={group} activeKey={activeKey} />
                ) : (
                  <ExpandedGroup
                    key={group.key}
                    group={group}
                    activeKey={activeKey}
                    forceOpen={needle.length > 0}
                    onNavigate={closeMobile}
                  />
                ),
              )}
              {needle && visibleGroups.length === 0 ? (
                <p className="px-2 py-4 text-sm text-muted-foreground">{t("no_menu_match")}</p>
              ) : null}
            </SidebarMenu>
          </SidebarGroup>
        </nav>
      </SidebarContent>
      <SidebarRail />
    </Sidebar>
  );
}
