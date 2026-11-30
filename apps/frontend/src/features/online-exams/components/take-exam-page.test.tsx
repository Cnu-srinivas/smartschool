import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { describe, expect, it, vi } from "vitest";

import { env } from "@/lib/env";
import { server } from "@/mocks/server";

import { STUDENT, renderPortal } from "@/features/portal/test-utils";

import type { AnswerSave, AttemptPaper } from "../schemas";
import { TakeExamPage } from "./take-exam-page";
import { PortalOnlineExamsPage } from "./portal-online-exams";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => "/portal/online-exams",
}));

const API = env.NEXT_PUBLIC_API_URL;
const BASE = `${API}/portal/students/101/online-exams/1/attempts/77`;

function paper(): AttemptPaper {
  return {
    attempt_id: 77,
    exam_id: 1,
    exam_title: "Maths weekly quiz",
    attempt_no: 1,
    status: "in_progress",
    started_at: new Date().toISOString(),
    deadline_at: new Date(Date.now() + 600_000).toISOString(),
    server_now: new Date().toISOString(),
    remaining_seconds: 600,
    negative_marking: true,
    questions: [
      {
        item_id: 11,
        position: 1,
        question_type: "single_choice",
        question_html: "<p>What is 7 × 8?</p>",
        image_url: null,
        marks: "2.00",
        negative_marks: "0.50",
        word_limit: null,
        options: [
          { id: 1, text: "54" },
          { id: 2, text: "56" },
        ],
        answer: null,
      },
      {
        item_id: 12,
        position: 2,
        question_type: "descriptive",
        question_html: "<p>Explain rounding.</p>",
        image_url: null,
        marks: "4.00",
        negative_marks: "0.00",
        word_limit: 3,
        options: [],
        answer: null,
      },
    ],
  };
}

function mockAttempt() {
  const saves: { item: string; body: AnswerSave }[] = [];
  let submitted = false;
  server.use(
    http.get(BASE, () => HttpResponse.json(paper())),
    http.put(`${BASE}/answers/:itemId`, async ({ request, params }) => {
      const body = (await request.json()) as AnswerSave;
      saves.push({ item: String(params.itemId), body });
      return HttpResponse.json({
        item_id: Number(params.itemId),
        answer: { ...body, attachment: null, saved_at: new Date().toISOString() },
        remaining_seconds: 590,
      });
    }),
    http.post(`${BASE}/submit`, () => {
      submitted = true;
      return HttpResponse.json({
        attempt_id: 77,
        status: "submitted",
        submitted_at: new Date().toISOString(),
        auto_submitted: false,
        answered_count: 1,
        question_count: 2,
      });
    }),
  );
  return { saves, isSubmitted: () => submitted };
}

describe("TakeExamPage", () => {
  it("autosaves answers and submits after confirmation", async () => {
    const user = userEvent.setup();
    const api = mockAttempt();
    renderPortal(<TakeExamPage examId={1} attemptId={77} />, STUDENT);

    expect(
      await screen.findByText("Maths weekly quiz", undefined, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("timer")).toHaveTextContent(/09:5\d|10:00/);
    expect(screen.getByText(/Negative marking/)).toBeInTheDocument();

    await user.click(screen.getByRole("radio", { name: "56" }));
    await waitFor(() => expect(api.saves).toHaveLength(1), { timeout: 3000 });
    expect(api.saves[0]).toEqual({
      item: "11",
      body: { selected_option_ids: [2], answer_text: null, attachment_file_id: null },
    });
    expect(await screen.findByText("1 of 2 answered")).toBeInTheDocument();

    await user.type(screen.getByRole("textbox"), "one two three four");
    expect(await screen.findByText("4 / 3 words")).toBeInTheDocument();

    await user.click(screen.getAllByRole("button", { name: "Submit" })[0] as HTMLElement);
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getByText(/Every question is answered/)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: "Submit" }));
    expect(await screen.findByText("Your answers were submitted")).toBeInTheDocument();
    expect(api.isSubmitted()).toBe(true);
    // The pending descriptive answer was flushed before submitting.
    expect(api.saves.some((s) => s.item === "12")).toBe(true);
  }, 20_000);

  it("tells a parent that only the student can take the exam", async () => {
    mockAttempt();
    renderPortal(<TakeExamPage examId={1} attemptId={77} />);
    expect(
      await screen.findByText(
        "Only the student can take the exam from their own account.",
        undefined,
        { timeout: 5000 },
      ),
    ).toBeInTheDocument();
  });
});

describe("PortalOnlineExamsPage", () => {
  it("lists the student's exams with their state", async () => {
    renderPortal(<PortalOnlineExamsPage />, STUDENT);
    expect(
      await screen.findByRole("link", { name: /Maths weekly quiz/ }, { timeout: 5000 }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Open").length).toBeGreaterThan(0);
  });
});
