import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
} from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  CmsAlbum,
  CmsAlbumListItem,
  CmsBanner,
  CmsContactMessage,
  CmsContactMessageListParams,
  CmsContactStatus,
  CmsContentListParams,
  CmsEvent,
  CmsEventListItem,
  CmsLinkOptions,
  CmsMedia,
  CmsMediaKind,
  CmsMediaListParams,
  CmsMediaUsageList,
  CmsMenu,
  CmsMenuLocation,
  CmsMenuOrderEntry,
  CmsNews,
  CmsNewsListItem,
  CmsPage,
  CmsPageListItem,
  CmsSettings,
} from "./schemas";

/* ------------------------------------ Keys ------------------------------------ */

export const cmsKeys = {
  all: ["cms"] as const,
  settings: () => [...cmsKeys.all, "settings"] as const,
  messages: () => [...cmsKeys.all, "messages"] as const,
  messageList: (params: CmsContactMessageListParams) => [...cmsKeys.messages(), params] as const,
  pages: () => [...cmsKeys.all, "pages"] as const,
  pageList: (params: CmsContentListParams) => [...cmsKeys.pages(), "list", params] as const,
  page: (id: number) => [...cmsKeys.pages(), "detail", id] as const,
  news: () => [...cmsKeys.all, "news"] as const,
  newsList: (params: CmsContentListParams) => [...cmsKeys.news(), "list", params] as const,
  newsItem: (id: number) => [...cmsKeys.news(), "detail", id] as const,
  events: () => [...cmsKeys.all, "events"] as const,
  eventList: (params: CmsContentListParams) => [...cmsKeys.events(), "list", params] as const,
  event: (id: number) => [...cmsKeys.events(), "detail", id] as const,
  albums: () => [...cmsKeys.all, "albums"] as const,
  albumList: (params: CmsContentListParams) => [...cmsKeys.albums(), "list", params] as const,
  album: (id: number) => [...cmsKeys.albums(), "detail", id] as const,
  banners: () => [...cmsKeys.all, "banners"] as const,
  bannerList: (params: ListParams & { is_active?: boolean }) =>
    [...cmsKeys.banners(), params] as const,
  media: () => [...cmsKeys.all, "media"] as const,
  mediaList: (params: CmsMediaListParams) => [...cmsKeys.media(), "list", params] as const,
  mediaItem: (id: number) => [...cmsKeys.media(), "detail", id] as const,
  mediaUsage: (id: number) => [...cmsKeys.media(), "usage", id] as const,
  menus: () => [...cmsKeys.all, "menus"] as const,
  menu: (location: CmsMenuLocation) => [...cmsKeys.menus(), location] as const,
  linkOptions: () => [...cmsKeys.menus(), "link-options"] as const,
};

/* ---------------------------------- Payloads ---------------------------------- */

export interface PageInput {
  title: string;
  slug?: string | null;
  body_html: string;
  seo_title: string | null;
  seo_description: string | null;
  featured_media_id: number | null;
  status: "draft" | "published";
  publish_at: string | null;
}

export interface NewsInput {
  title: string;
  slug?: string | null;
  summary: string | null;
  body_html: string;
  image_media_id: number | null;
  status: "draft" | "published";
  publish_at: string | null;
  expires_at: string | null;
}

export interface EventInput {
  title: string;
  slug?: string | null;
  summary: string | null;
  body_html: string;
  venue: string | null;
  start_date: string;
  end_date: string;
  image_media_id: number | null;
  status: "draft" | "published";
  publish_at: string | null;
}

export interface AlbumInput {
  title: string;
  slug?: string | null;
  description: string | null;
  cover_media_id: number | null;
  status: "draft" | "published";
  publish_at: string | null;
}

export interface BannerInput {
  title: string | null;
  caption: string | null;
  media_id: number;
  link_url: string | null;
  link_label: string | null;
  is_active: boolean;
  starts_on: string | null;
  ends_on: string | null;
}

export interface MenuItemInput {
  label: string;
  link_type: string;
  page_id: number | null;
  url: string | null;
  open_in_new_tab: boolean;
  is_active: boolean;
  parent_id?: number | null;
}

export type SettingsInput = Partial<
  Omit<
    CmsSettings,
    "module_enabled" | "site_live" | "favicon" | "school_name" | "school_logo_url" | "updated_at"
  >
>;

/* ---------------------------------- Fetchers ---------------------------------- */

export const cmsApi = {
  settings: () => api.get<CmsSettings>("/cms/settings"),
  updateSettings: (body: SettingsInput) => api.put<CmsSettings>("/cms/settings", body),

  messages: (params: CmsContactMessageListParams) =>
    api.get<Page<CmsContactMessage>>("/cms/contact-messages", { query: { ...params } }),
  updateMessage: (id: number, status: CmsContactStatus) =>
    api.patch<CmsContactMessage>(`/cms/contact-messages/${id}`, { status }),
  deleteMessage: (id: number) => api.delete(`/cms/contact-messages/${id}`),

  pages: (params: CmsContentListParams) =>
    api.get<Page<CmsPageListItem>>("/cms/pages", { query: { ...params } }),
  page: (id: number) => api.get<CmsPage>(`/cms/pages/${id}`),
  createPage: (body: PageInput) => api.post<CmsPage>("/cms/pages", body),
  updatePage: (id: number, body: Partial<PageInput>) =>
    api.patch<CmsPage>(`/cms/pages/${id}`, body),
  deletePage: (id: number) => api.delete(`/cms/pages/${id}`),

  newsList: (params: CmsContentListParams) =>
    api.get<Page<CmsNewsListItem>>("/cms/news", { query: { ...params } }),
  news: (id: number) => api.get<CmsNews>(`/cms/news/${id}`),
  createNews: (body: NewsInput) => api.post<CmsNews>("/cms/news", body),
  updateNews: (id: number, body: Partial<NewsInput>) => api.patch<CmsNews>(`/cms/news/${id}`, body),
  deleteNews: (id: number) => api.delete(`/cms/news/${id}`),

  events: (params: CmsContentListParams) =>
    api.get<Page<CmsEventListItem>>("/cms/events", { query: { ...params } }),
  event: (id: number) => api.get<CmsEvent>(`/cms/events/${id}`),
  createEvent: (body: EventInput) => api.post<CmsEvent>("/cms/events", body),
  updateEvent: (id: number, body: Partial<EventInput>) =>
    api.patch<CmsEvent>(`/cms/events/${id}`, body),
  deleteEvent: (id: number) => api.delete(`/cms/events/${id}`),

  albums: (params: CmsContentListParams) =>
    api.get<Page<CmsAlbumListItem>>("/cms/gallery", { query: { ...params } }),
  album: (id: number) => api.get<CmsAlbum>(`/cms/gallery/${id}`),
  createAlbum: (body: AlbumInput) => api.post<CmsAlbum>("/cms/gallery", body),
  updateAlbum: (id: number, body: Partial<AlbumInput>) =>
    api.patch<CmsAlbum>(`/cms/gallery/${id}`, body),
  deleteAlbum: (id: number) => api.delete(`/cms/gallery/${id}`),
  addAlbumImages: (id: number, mediaIds: number[]) =>
    api.post<CmsAlbum>(`/cms/gallery/${id}/images`, { media_ids: mediaIds }),
  orderAlbumImages: (id: number, ids: number[]) =>
    api.put<CmsAlbum>(`/cms/gallery/${id}/images/order`, { ids }),
  captionAlbumImage: (id: number, imageId: number, caption: string | null) =>
    api.patch<CmsAlbum>(`/cms/gallery/${id}/images/${imageId}`, { caption }),
  removeAlbumImage: (id: number, imageId: number) =>
    api.delete<CmsAlbum>(`/cms/gallery/${id}/images/${imageId}`),

  banners: (params: ListParams & { is_active?: boolean }) =>
    api.get<Page<CmsBanner>>("/cms/banners", { query: { ...params } }),
  createBanner: (body: BannerInput) => api.post<CmsBanner>("/cms/banners", body),
  updateBanner: (id: number, body: Partial<BannerInput>) =>
    api.patch<CmsBanner>(`/cms/banners/${id}`, body),
  deleteBanner: (id: number) => api.delete(`/cms/banners/${id}`),
  orderBanners: (ids: number[]) => api.put<Page<CmsBanner>>("/cms/banners/order", { ids }),

  media: (params: CmsMediaListParams) =>
    api.get<Page<CmsMedia>>("/cms/media", { query: { ...params } }),
  mediaItem: (id: number) => api.get<CmsMedia>(`/cms/media/${id}`),
  uploadMedia: (file: File, kind: CmsMediaKind, title?: string) =>
    api.upload<CmsMedia>("/cms/media", file, {
      fields: title ? { kind, title } : { kind },
    }),
  renameMedia: (id: number, title: string | null) =>
    api.patch<CmsMedia>(`/cms/media/${id}`, { title }),
  mediaUsage: (id: number) => api.get<CmsMediaUsageList>(`/cms/media/${id}/usage`),
  deleteMedia: (id: number) => api.delete(`/cms/media/${id}`),

  menu: (location: CmsMenuLocation) => api.get<CmsMenu>(`/cms/menus/${location}`),
  linkOptions: () => api.get<CmsLinkOptions>("/cms/menus/link-options"),
  createMenuItem: (location: CmsMenuLocation, body: MenuItemInput) =>
    api.post<CmsMenu>(`/cms/menus/${location}/items`, body),
  updateMenuItem: (id: number, body: Partial<MenuItemInput>) =>
    api.patch<CmsMenu>(`/cms/menu-items/${id}`, body),
  deleteMenuItem: (id: number) => api.delete<CmsMenu>(`/cms/menu-items/${id}`),
  orderMenu: (location: CmsMenuLocation, items: CmsMenuOrderEntry[]) =>
    api.put<CmsMenu>(`/cms/menus/${location}/order`, { items }),
};

/* ----------------------------------- Queries ----------------------------------- */

export function useCmsSettings() {
  return useQuery({ queryKey: cmsKeys.settings(), queryFn: cmsApi.settings });
}

export function useContactMessages(params: CmsContactMessageListParams) {
  return useQuery({
    queryKey: cmsKeys.messageList(params),
    queryFn: () => cmsApi.messages(params),
    placeholderData: keepPreviousData,
  });
}

export function useCmsPages(params: CmsContentListParams) {
  return useQuery({
    queryKey: cmsKeys.pageList(params),
    queryFn: () => cmsApi.pages(params),
    placeholderData: keepPreviousData,
  });
}

export function useCmsPage(id: number | null) {
  return useQuery({
    queryKey: cmsKeys.page(id ?? 0),
    queryFn: () => cmsApi.page(id ?? 0),
    enabled: id !== null,
  });
}

export function useCmsNewsList(params: CmsContentListParams) {
  return useQuery({
    queryKey: cmsKeys.newsList(params),
    queryFn: () => cmsApi.newsList(params),
    placeholderData: keepPreviousData,
  });
}

export function useCmsNews(id: number | null) {
  return useQuery({
    queryKey: cmsKeys.newsItem(id ?? 0),
    queryFn: () => cmsApi.news(id ?? 0),
    enabled: id !== null,
  });
}

export function useCmsEvents(params: CmsContentListParams) {
  return useQuery({
    queryKey: cmsKeys.eventList(params),
    queryFn: () => cmsApi.events(params),
    placeholderData: keepPreviousData,
  });
}

export function useCmsEvent(id: number | null) {
  return useQuery({
    queryKey: cmsKeys.event(id ?? 0),
    queryFn: () => cmsApi.event(id ?? 0),
    enabled: id !== null,
  });
}

export function useCmsAlbums(params: CmsContentListParams) {
  return useQuery({
    queryKey: cmsKeys.albumList(params),
    queryFn: () => cmsApi.albums(params),
    placeholderData: keepPreviousData,
  });
}

export function useCmsAlbum(id: number | null) {
  return useQuery({
    queryKey: cmsKeys.album(id ?? 0),
    queryFn: () => cmsApi.album(id ?? 0),
    enabled: id !== null,
  });
}

export function useCmsBanners(params: ListParams & { is_active?: boolean }) {
  return useQuery({
    queryKey: cmsKeys.bannerList(params),
    queryFn: () => cmsApi.banners(params),
    placeholderData: keepPreviousData,
  });
}

export function useCmsMedia(params: CmsMediaListParams, enabled = true) {
  return useQuery({
    queryKey: cmsKeys.mediaList(params),
    queryFn: () => cmsApi.media(params),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useCmsMediaItem(id: number | null) {
  return useQuery({
    queryKey: cmsKeys.mediaItem(id ?? 0),
    queryFn: () => cmsApi.mediaItem(id ?? 0),
    enabled: id !== null && id > 0,
    staleTime: 5 * 60_000,
  });
}

export function useCmsMediaUsage(id: number | null) {
  return useQuery({
    queryKey: cmsKeys.mediaUsage(id ?? 0),
    queryFn: () => cmsApi.mediaUsage(id ?? 0),
    enabled: id !== null,
  });
}

export function useCmsMenu(location: CmsMenuLocation) {
  return useQuery({ queryKey: cmsKeys.menu(location), queryFn: () => cmsApi.menu(location) });
}

export function useCmsLinkOptions(enabled = true) {
  return useQuery({ queryKey: cmsKeys.linkOptions(), queryFn: cmsApi.linkOptions, enabled });
}

/* ---------------------------------- Mutations ---------------------------------- */

/** A mutation that invalidates the given query keys on success. */
export function useCmsMutation<TVars, TResult = unknown>(
  mutationFn: (vars: TVars) => Promise<TResult>,
  invalidate: readonly QueryKey[],
  options: { silentError?: boolean } = {},
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    meta: options.silentError ? { silentError: true } : undefined,
    onSuccess: async () => {
      await Promise.all(invalidate.map((queryKey) => qc.invalidateQueries({ queryKey })));
    },
  });
}

export function useSaveCmsSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: cmsApi.updateSettings,
    onSuccess: (data) => qc.setQueryData(cmsKeys.settings(), data),
  });
}

export function useUploadCmsMedia() {
  return useCmsMutation(
    ({ file, kind, title }: { file: File; kind: CmsMediaKind; title?: string }) =>
      cmsApi.uploadMedia(file, kind, title),
    [cmsKeys.media()],
  );
}

export function useSaveMenu(location: CmsMenuLocation) {
  const qc = useQueryClient();
  return (data: CmsMenu) => qc.setQueryData(cmsKeys.menu(location), data);
}
