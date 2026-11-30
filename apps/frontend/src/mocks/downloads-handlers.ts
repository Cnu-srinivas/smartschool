/**
 * MSW handlers for the download center (apps/backend/app/modules/downloads): content types,
 * contents, shares (+ public link), videos and the portal views.
 */
import { http } from "msw";

import type { Content, ContentType, Share, Video } from "@/features/downloads/schemas";

import { portalRoute } from "./homework-handlers";
import {
  API,
  apiError,
  body,
  crud,
  idParam,
  isoNow,
  json,
  newId,
  noContent,
  notFound,
  paginate,
  route,
  scoped,
  today,
} from "./module-kit";

const state = scoped(() => {
  const types: ContentType[] = [
    {
      id: 9001,
      name: "Study material",
      description: null,
      is_active: true,
      contents_count: 1,
      created_at: isoNow(),
      updated_at: isoNow(),
    },
  ];
  const contents: Content[] = [
    {
      id: 9101,
      title: "Term syllabus",
      content_type: { id: 9001, name: "Study material" },
      description: null,
      kind: "file",
      file: {
        file_id: 9201,
        original_name: "syllabus.pdf",
        content_type: "application/pdf",
        size_bytes: 20480,
      },
      external_url: null,
      uploaded_by_name: "Admin",
      shares_count: 0,
      created_at: isoNow(),
    },
  ];
  const shares: Share[] = [];
  const videos: Video[] = [];
  return { types, contents, shares, videos };
});

export const downloadsHandlers = [
  ...crud("/downloads/content-types", () => state().types, {
    perm: {
      view: ["content_type:view", "content:view", "content:add"],
      add: "content_type:add",
      edit: "content_type:edit",
      delete: "content_type:delete",
    },
    searchFields: ["name"],
    create: (input) => ({
      id: newId(),
      name: String(input.name),
      description: (input.description as string | null) ?? null,
      is_active: Boolean(input.is_active ?? true),
      contents_count: 0,
      created_at: isoNow(),
      updated_at: isoNow(),
    }),
  }),
  http.post(
    `${API}/downloads/uploads`,
    route("content:add", () =>
      json(
        {
          file_id: newId(),
          original_name: "upload.pdf",
          content_type: "application/pdf",
          size_bytes: 1024,
        },
        201,
      ),
    ),
  ),
  http.get(
    `${API}/downloads/contents`,
    route(["content:view", "content:add"], ({ url }) =>
      paginate(state().contents, url, { searchFields: ["title"] }),
    ),
  ),
  http.post(
    `${API}/downloads/contents`,
    route("content:add", async ({ request }) => {
      const input = await body<{
        title: string;
        content_type_id: number;
        file_id: number | null;
        external_url: string | null;
      }>(request);
      const type = state().types.find((t) => t.id === input.content_type_id);
      if (!type) return apiError(422, "validation_error", "Unknown content type");
      const row: Content = {
        id: newId(),
        title: input.title,
        content_type: { id: type.id, name: type.name },
        description: null,
        kind: input.file_id ? "file" : "link",
        file: input.file_id
          ? {
              file_id: input.file_id,
              original_name: "upload.pdf",
              content_type: "application/pdf",
              size_bytes: 1024,
            }
          : null,
        external_url: input.external_url,
        uploaded_by_name: "Admin",
        shares_count: 0,
        created_at: isoNow(),
      };
      state().contents.unshift(row);
      return json(row, 201);
    }),
  ),
  http.delete(
    `${API}/downloads/contents/:id`,
    route("content:delete", ({ params }) => {
      const s = state();
      const id = idParam(params);
      if (s.shares.some((sh) => sh.contents.some((c) => c.id === id)))
        return apiError(409, "in_use", "This content is part of a share; delete the share first");
      s.contents = s.contents.filter((c) => c.id !== id);
      return noContent();
    }),
  ),
  http.get(
    `${API}/downloads/audience-options/roles`,
    route("content:add", () => json([{ id: 2, name: "Teacher" }])),
  ),
  http.get(
    `${API}/downloads/shared-with-me`,
    route(null, ({ url }) => paginate([], url)),
  ),
  http.get(
    `${API}/downloads/shares`,
    route("content_share:view", ({ url }) =>
      paginate(state().shares, url, { searchFields: ["title"] }),
    ),
  ),
  http.post(
    `${API}/downloads/shares`,
    route("content:add", async ({ request }) => {
      const input = await body<{
        title: string;
        description: string | null;
        share_date: string;
        valid_until: string | null;
        content_ids: number[];
        audiences: Share["audiences"];
      }>(request);
      const share: Share = {
        id: newId(),
        title: input.title,
        description: input.description,
        share_date: input.share_date,
        valid_until: input.valid_until,
        state: input.share_date > today() ? "upcoming" : "active",
        contents: state().contents.filter((c) => input.content_ids.includes(c.id)),
        audiences: input.audiences.map((a) => ({ ...a, label: a.kind })),
        public_link_active: false,
        public_expires_at: null,
        created_by_name: "Admin",
        created_at: isoNow(),
      };
      state().shares.unshift(share);
      return json(share, 201);
    }),
  ),
  http.get(
    `${API}/downloads/shares/:id`,
    route(["content_share:view", "content:add"], ({ params }) => {
      const share = state().shares.find((s) => s.id === idParam(params));
      return share ? json(share) : notFound("Share");
    }),
  ),
  http.post(
    `${API}/downloads/shares/:id/public-link`,
    route("content:add", async ({ request, params }) => {
      const share = state().shares.find((s) => s.id === idParam(params));
      if (!share) return notFound("Share");
      const input = await body<{ expires_at: string }>(request);
      Object.assign(share, { public_link_active: true, public_expires_at: input.expires_at });
      const token = `mock-${share.id}-${newId()}`;
      return json(
        { url: `http://localhost:3000/share/${token}`, token, expires_at: input.expires_at },
        201,
      );
    }),
  ),
  http.delete(
    `${API}/downloads/shares/:id`,
    route("content_share:delete", ({ params }) => {
      state().shares = state().shares.filter((s) => s.id !== idParam(params));
      return noContent();
    }),
  ),
  ...crud("/downloads/videos", () => state().videos, {
    perm: {
      view: "video_tutorial:view",
      add: "video_tutorial:add",
      edit: "video_tutorial:edit",
      delete: "video_tutorial:delete",
    },
    searchFields: ["title"],
    create: (input) => ({
      id: newId(),
      title: String(input.title),
      provider: "youtube" as const,
      video_id: "dQw4w9WgXcQ",
      video_url: String(input.video_url),
      embed_url: "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
      thumbnail_url: "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
      description: (input.description as string | null) ?? null,
      class_sections: [],
      created_by_name: "Admin",
      created_at: isoNow(),
      updated_at: isoNow(),
    }),
  }),
  http.get(
    `${API}/portal/students/:sid/downloads`,
    portalRoute(({ url }) => paginate([], url)),
  ),
  http.get(
    `${API}/portal/students/:sid/videos`,
    portalRoute(({ url }) => paginate([], url)),
  ),
];
