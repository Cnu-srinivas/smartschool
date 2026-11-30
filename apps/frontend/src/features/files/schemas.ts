/* Mirrors apps/backend/app/modules/files/schemas.py */

export type FileKind = "image" | "document" | "any";

/** POST /files (multipart: file, category, kind) and GET /files/{id}. */
export interface FileMeta {
  id: number;
  original_name: string;
  content_type: string;
  extension: string;
  size_bytes: number;
  category: string;
  is_public: boolean;
  uploaded_by_id: number | null;
  created_at: string;
}

/** GET /files/{id}/signed-url — short-lived URL usable in <img>/<a> without a bearer token. */
export interface SignedUrl {
  url: string;
  expires_at: string;
}

export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;
export const IMAGE_ACCEPT = "image/png,image/jpeg,image/gif,image/webp";
