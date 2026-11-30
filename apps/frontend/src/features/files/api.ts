import { useMutation, useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api-client";
import type { FileKind, FileMeta, SignedUrl } from "./schemas";

export const fileKeys = {
  all: ["files"] as const,
  detail: (id: number) => [...fileKeys.all, id] as const,
  signedUrl: (id: number) => [...fileKeys.all, id, "signed-url"] as const,
};

export interface UploadOptions {
  /** Storage category, snake_case (e.g. "staff_document"). */
  category?: string;
  kind?: FileKind;
}

export const filesApi = {
  upload: (file: File, { category = "general", kind = "any" }: UploadOptions = {}) =>
    api.upload<FileMeta>("/files", file, { fields: { category, kind } }),
  get: (id: number) => api.get<FileMeta>(`/files/${id}`),
  signedUrl: (id: number) => api.get<SignedUrl>(`/files/${id}/signed-url`),
  remove: (id: number) => api.delete(`/files/${id}`),
};

export function useFile(id: number | null | undefined) {
  return useQuery({
    queryKey: fileKeys.detail(id ?? 0),
    queryFn: () => filesApi.get(id ?? 0),
    enabled: typeof id === "number" && id > 0,
  });
}

/** Signed download URL; refetched before it expires. */
export function useSignedFileUrl(id: number | null | undefined) {
  return useQuery({
    queryKey: fileKeys.signedUrl(id ?? 0),
    queryFn: () => filesApi.signedUrl(id ?? 0),
    enabled: typeof id === "number" && id > 0,
    staleTime: 60_000,
    select: (data) => data.url,
  });
}

export function useUploadFile() {
  return useMutation({
    mutationFn: ({ file, ...options }: { file: File } & UploadOptions) =>
      filesApi.upload(file, options),
  });
}
