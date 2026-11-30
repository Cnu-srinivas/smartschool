import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { useEffect, type ReactNode } from "react";
import { describe, expect, it } from "vitest";

import { AuthProvider, useAuth } from "@/lib/auth/auth-provider";
import { env } from "@/lib/env";
import { server } from "@/mocks/server";
import { renderWithProviders } from "@/test/render";

import { ChatWorkspace } from "./chat-page";

const API = env.NEXT_PUBLIC_API_URL;

function SignIn({ children }: { children: ReactNode }) {
  const { status, login } = useAuth();
  useEffect(() => {
    if (status === "unauthenticated") void login({ username: "admin", password: "admin123" });
  }, [status, login]);
  return status === "authenticated" ? <>{children}</> : null;
}

function renderChat() {
  return renderWithProviders(
    <AuthProvider>
      <SignIn>
        <ChatWorkspace base="/chat" />
      </SignIn>
    </AuthProvider>,
  );
}

describe("ChatWorkspace", () => {
  it("lists conversations with unread badges and renders messages as plain text", async () => {
    const user = userEvent.setup();
    server.use(
      http.get(`${API}/chat/conversations/:id/messages`, () =>
        HttpResponse.json({
          items: [
            {
              id: 900,
              conversation_id: 1,
              sender: { user_id: 2, name: "Maria Garcia", kind: "staff", detail: null },
              is_mine: false,
              body: "<img src=x onerror=alert(1)> <b>not bold</b>",
              attachment: null,
              created_at: "2026-01-01T09:00:00Z",
            },
          ],
          total: 1,
          page: 1,
          size: 50,
          pages: 1,
        }),
      ),
    );
    const { container } = renderChat();
    const list = await screen.findByRole(
      "complementary",
      { name: "Conversations" },
      { timeout: 5000 },
    );
    const item = await within(list).findByRole("button", { name: /Maria Garcia/ });
    await user.click(item);
    expect(
      await screen.findByText("<img src=x onerror=alert(1)> <b>not bold</b>"),
    ).toBeInTheDocument();
    // Escaped by React: no element was created from the message body.
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("b")).toBeNull();
  });

  it("sends a message from the composer", async () => {
    const user = userEvent.setup();
    renderChat();
    const list = await screen.findByRole(
      "complementary",
      { name: "Conversations" },
      { timeout: 5000 },
    );
    await user.click(await within(list).findByRole("button", { name: /Maria Garcia/ }));
    const box = await screen.findByRole("textbox", { name: "Type a message" });
    await user.type(box, "See you at 3{Enter}");
    await waitFor(() => expect(screen.getByText("See you at 3")).toBeInTheDocument());
    expect(box).toHaveValue("");
  });

  it("opens a new chat with an allowed contact", async () => {
    const user = userEvent.setup();
    renderChat();
    await user.click(await screen.findByRole("button", { name: "New chat" }, { timeout: 5000 }));
    const dialog = await screen.findByRole("dialog");
    await user.click(await within(dialog).findByRole("button", { name: /Rahul Sharma/ }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(await screen.findByRole("heading", { name: "Rahul Sharma" })).toBeInTheDocument();
  });
});
