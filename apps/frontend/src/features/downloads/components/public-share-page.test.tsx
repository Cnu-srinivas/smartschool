import { screen } from "@testing-library/react";
import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import { PublicSharePage } from "./public-share-page";

const API = env.NEXT_PUBLIC_API_URL;

describe("PublicSharePage", () => {
  it("shows the shared contents", async () => {
    server.use(
      http.get(`${API}/public/downloads/shares/tok`, () =>
        HttpResponse.json({
          id: 1,
          title: "Term material",
          description: "<p>Read this</p>",
          share_date: "2026-10-01",
          valid_until: null,
          expires_at: "2026-11-01T00:00:00Z",
          contents: [
            {
              id: 5,
              title: "Syllabus",
              content_type_name: "Notes",
              description: null,
              kind: "file",
              file_name: "syllabus.pdf",
              mime_type: "application/pdf",
              size_bytes: 2048,
              external_url: null,
            },
          ],
        }),
      ),
    );
    renderWithProviders(<PublicSharePage token="tok" />);
    expect(await screen.findByText("Term material")).toBeInTheDocument();
    expect(screen.getByText("Syllabus")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Download/ })).toBeInTheDocument();
  });

  it("explains an invalid or expired link", async () => {
    server.use(
      http.get(`${API}/public/downloads/shares/gone`, () =>
        HttpResponse.json(
          { error: { code: "not_found", message: "Link expired or invalid", details: null } },
          { status: 404 },
        ),
      ),
    );
    renderWithProviders(<PublicSharePage token="gone" />);
    expect(await screen.findByText("Link not available")).toBeInTheDocument();
  });
});
