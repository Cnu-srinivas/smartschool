import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { ListParams, Page } from "@/lib/api-types";

import type {
  AudienceInput,
  Content,
  ContentListParams,
  ContentType,
  DownloadFile,
  PortalVideo,
  PublicLink,
  PublicShare,
  RoleOption,
  Share,
  SharedContent,
  SharedItem,
  ShareListParams,
  Video,
  VideoListParams,
} from "./schemas";

const BASE = "/downloads";
const portalBase = (studentId: number) => `/portal/students/${studentId}`;

export const downloadsKeys = {
  all: ["downloads"] as const,
  types: (p: object) => [...downloadsKeys.all, "types", p] as const,
  contents: (p: ContentListParams) => [...downloadsKeys.all, "contents", p] as const,
  shares: (p: ShareListParams) => [...downloadsKeys.all, "shares", p] as const,
  share: (id: number) => [...downloadsKeys.all, "share", id] as const,
  mine: (p: ListParams) => [...downloadsKeys.all, "mine", p] as const,
  roles: () => [...downloadsKeys.all, "roles"] as const,
  videos: (p: VideoListParams) => [...downloadsKeys.all, "videos", p] as const,
  portal: (studentId: number) => [...downloadsKeys.all, "portal", studentId] as const,
  portalShares: (studentId: number, p: ListParams) =>
    [...downloadsKeys.portal(studentId), "shares", p] as const,
  portalVideos: (studentId: number, p: ListParams) =>
    [...downloadsKeys.portal(studentId), "videos", p] as const,
  publicShare: (token: string) => [...downloadsKeys.all, "public", token] as const,
};

export interface ContentTypeBody {
  name: string;
  description: string | null;
  is_active: boolean;
}

export interface ContentBody {
  title: string;
  content_type_id: number;
  description: string | null;
  file_id: number | null;
  external_url: string | null;
}

export interface ShareBody {
  title: string;
  description: string | null;
  share_date: string;
  valid_until: string | null;
  content_ids: number[];
  audiences: AudienceInput[];
}

export interface VideoBody {
  title: string;
  video_url: string;
  description: string | null;
  class_section_ids: number[];
}

export const downloadsApi = {
  types: (p: ListParams & { is_active?: boolean }) =>
    api.get<Page<ContentType>>(`${BASE}/content-types`, { query: { ...p } }),
  createType: (body: ContentTypeBody) => api.post<ContentType>(`${BASE}/content-types`, body),
  updateType: (id: number, body: Partial<ContentTypeBody>) =>
    api.patch<ContentType>(`${BASE}/content-types/${id}`, body),
  deleteType: (id: number) => api.delete(`${BASE}/content-types/${id}`),

  upload: (file: File) => api.upload<DownloadFile>(`${BASE}/uploads`, file),
  contents: (p: ContentListParams) =>
    api.get<Page<Content>>(`${BASE}/contents`, { query: { ...p } }),
  createContent: (body: ContentBody) => api.post<Content>(`${BASE}/contents`, body),
  deleteContent: (id: number) => api.delete(`${BASE}/contents/${id}`),
  downloadContent: (content: Content) =>
    api.download(`${BASE}/contents/${content.id}/download`, content.file?.original_name ?? "file"),

  roles: () => api.get<RoleOption[]>(`${BASE}/audience-options/roles`),
  shares: (p: ShareListParams) => api.get<Page<Share>>(`${BASE}/shares`, { query: { ...p } }),
  share: (id: number) => api.get<Share>(`${BASE}/shares/${id}`),
  createShare: (body: ShareBody) => api.post<Share>(`${BASE}/shares`, body),
  deleteShare: (id: number) => api.delete(`${BASE}/shares/${id}`),
  createPublicLink: (id: number, expiresAt: string) =>
    api.post<PublicLink>(`${BASE}/shares/${id}/public-link`, { expires_at: expiresAt }),
  revokePublicLink: (id: number) => api.delete(`${BASE}/shares/${id}/public-link`),
  downloadShared: (shareId: number, content: Content) =>
    api.download(
      `${BASE}/shares/${shareId}/contents/${content.id}/download`,
      content.file?.original_name ?? "file",
    ),
  sharedWithMe: (p: ListParams) =>
    api.get<Page<SharedItem>>(`${BASE}/shared-with-me`, { query: { ...p } }),
  downloadSharedWithMe: (shareId: number, content: SharedContent) =>
    api.download(
      `${BASE}/shared-with-me/${shareId}/contents/${content.id}/download`,
      content.file_name ?? "file",
    ),

  videos: (p: VideoListParams) => api.get<Page<Video>>(`${BASE}/videos`, { query: { ...p } }),
  createVideo: (body: VideoBody) => api.post<Video>(`${BASE}/videos`, body),
  updateVideo: (id: number, body: Partial<VideoBody>) =>
    api.patch<Video>(`${BASE}/videos/${id}`, body),
  deleteVideo: (id: number) => api.delete(`${BASE}/videos/${id}`),

  portalShares: (studentId: number, p: ListParams) =>
    api.get<Page<SharedItem>>(`${portalBase(studentId)}/downloads`, { query: { ...p } }),
  portalDownload: (studentId: number, shareId: number, content: SharedContent) =>
    api.download(
      `${portalBase(studentId)}/downloads/${shareId}/contents/${content.id}/download`,
      content.file_name ?? "file",
    ),
  portalVideos: (studentId: number, p: ListParams) =>
    api.get<Page<PortalVideo>>(`${portalBase(studentId)}/videos`, { query: { ...p } }),

  publicShare: (token: string) =>
    api.get<PublicShare>(`/public/downloads/shares/${encodeURIComponent(token)}`, {
      anonymous: true,
      skipAuthRefresh: true,
    }),
  publicDownload: (token: string, content: SharedContent) =>
    api.download(
      `/public/downloads/shares/${encodeURIComponent(token)}/contents/${content.id}/download`,
      content.file_name ?? "file",
      { anonymous: true, skipAuthRefresh: true },
    ),
};

/* ------------------------------------ Hooks ------------------------------------ */

export function useContentTypes(p: ListParams & { is_active?: boolean }) {
  return useQuery({
    queryKey: downloadsKeys.types(p),
    queryFn: () => downloadsApi.types(p),
    placeholderData: keepPreviousData,
  });
}

export function useContents(p: ContentListParams) {
  return useQuery({
    queryKey: downloadsKeys.contents(p),
    queryFn: () => downloadsApi.contents(p),
    placeholderData: keepPreviousData,
  });
}

export function useShares(p: ShareListParams, enabled = true) {
  return useQuery({
    queryKey: downloadsKeys.shares(p),
    queryFn: () => downloadsApi.shares(p),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useShare(id: number | null) {
  return useQuery({
    queryKey: downloadsKeys.share(id ?? 0),
    queryFn: () => downloadsApi.share(id ?? 0),
    enabled: id !== null,
  });
}

export function useSharedWithMe(p: ListParams) {
  return useQuery({
    queryKey: downloadsKeys.mine(p),
    queryFn: () => downloadsApi.sharedWithMe(p),
    placeholderData: keepPreviousData,
  });
}

export function useRoleOptions(enabled: boolean) {
  return useQuery({
    queryKey: downloadsKeys.roles(),
    queryFn: downloadsApi.roles,
    enabled,
    staleTime: 5 * 60_000,
  });
}

export function useVideos(p: VideoListParams) {
  return useQuery({
    queryKey: downloadsKeys.videos(p),
    queryFn: () => downloadsApi.videos(p),
    placeholderData: keepPreviousData,
  });
}

export function useDownloadsMutation<TVars, TResult = unknown>(
  fn: (vars: TVars) => Promise<TResult>,
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: () => qc.invalidateQueries({ queryKey: downloadsKeys.all }),
  });
}

export function usePortalShares(studentId: number, p: ListParams) {
  return useQuery({
    queryKey: downloadsKeys.portalShares(studentId, p),
    queryFn: () => downloadsApi.portalShares(studentId, p),
    placeholderData: keepPreviousData,
  });
}

export function usePortalVideos(studentId: number, p: ListParams) {
  return useQuery({
    queryKey: downloadsKeys.portalVideos(studentId, p),
    queryFn: () => downloadsApi.portalVideos(studentId, p),
    placeholderData: keepPreviousData,
  });
}

export function usePublicShare(token: string) {
  return useQuery({
    queryKey: downloadsKeys.publicShare(token),
    queryFn: () => downloadsApi.publicShare(token),
    retry: false,
  });
}
